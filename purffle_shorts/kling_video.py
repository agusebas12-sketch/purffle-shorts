"""Guarded Kling 4.0 Omni API adapter for episodic video production.

The adapter only submits a task after an explicit per-call approval and a caller-
provided cost quote/cap. It never uploads private assets, retries task creation,
downloads output, or publishes. Poll the returned task ID instead of resubmitting.
"""
from __future__ import annotations

import os
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

import requests

from .cloud_video import CloudVideoError

KLING_API_BASE = "https://api-singapore.klingai.com"
KLING_OMNI_ENDPOINT = "/omni-video/kling-4.0"
MAX_KLING_CLIP_SECONDS = 30
ALLOWED_ASPECT_RATIOS = {"9:16", "16:9", "1:1", "4:3", "3:4", "21:9"}


def plan_episode_clip_durations(target_seconds: int) -> list[int]:
    """Split a 45s or 60s chapter into Kling 4.0 clips without exceeding 30s."""
    if type(target_seconds) is not int or target_seconds not in {45, 60}:
        raise CloudVideoError("La duración del capítulo debe ser exactamente 45 o 60 segundos.")
    return [30, target_seconds - 30]


def _cost_guard(*, approve_this_call: bool, estimated_cost_usd: str | float | int | None,
                max_cost_usd: str | float | int | None) -> Decimal:
    if approve_this_call is not True:
        raise CloudVideoError("Generación Kling bloqueada: falta aprobación explícita para esta llamada.")
    if estimated_cost_usd is None or max_cost_usd is None:
        raise CloudVideoError("Falta una cotización previa y un límite máximo de gasto; no se envió ninguna solicitud.")
    try:
        estimate, cap = Decimal(str(estimated_cost_usd)), Decimal(str(max_cost_usd))
    except (InvalidOperation, ValueError) as exc:
        raise CloudVideoError("La cotización y el límite de gasto deben ser importes decimales válidos.") from exc
    if not estimate.is_finite() or not cap.is_finite() or estimate < 0 or cap < 0 or estimate > cap:
        raise CloudVideoError("La cotización supera el límite aprobado o contiene un importe inválido.")
    return estimate


def _https_url(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise CloudVideoError(f"{label} debe ser una URL HTTPS.")
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise CloudVideoError(f"{label} debe ser una URL HTTPS pública sin credenciales.")
    return value


class KlingVideoClient:
    """Small synchronous client for Kling 4.0 Omni; no automatic paid fallback."""

    def __init__(self, *, api_key: str | None = None, session=None, timeout: int = 45):
        self.api_key = (api_key or os.getenv("KLING_API_KEY", "")).strip()
        if not self.api_key:
            raise CloudVideoError("Falta KLING_API_KEY; guárdala en el gestor de secretos, nunca en Git.")
        self.session = session or requests.Session()
        self.timeout = timeout

    def _request(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {self.api_key}"
        headers["Content-Type"] = "application/json"
        try:
            response = self.session.request(
                method, f"{KLING_API_BASE}{path}", headers=headers, timeout=self.timeout, **kwargs
            )
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise CloudVideoError(f"Error de conexión con Kling ({type(exc).__name__}); consulta la tarea antes de repetir.") from exc
        except ValueError as exc:
            raise CloudVideoError("Kling devolvió una respuesta JSON no válida.") from exc
        if not isinstance(payload, dict) or payload.get("code") not in (0, "0", None):
            message = payload.get("message", "respuesta no válida") if isinstance(payload, dict) else "respuesta no válida"
            raise CloudVideoError(f"Kling rechazó la operación: {str(message)[:500]}")
        return payload

    def submit_omni_clip(
        self, *, prompt: str, duration_seconds: int, approve_this_call: bool = False,
        estimated_cost_usd: str | float | int | None = None,
        max_cost_usd: str | float | int | None = None,
        aspect_ratio: str = "9:16", resolution: str = "720p",
        references: list[dict[str, Any]] | None = None,
        native_audio: bool = False, multi_shot: bool = True,
    ) -> dict[str, Any]:
        """Submit one <=30s shot/clip. 45/60s episodes must be orchestrated as multiple clips."""
        estimate = _cost_guard(
            approve_this_call=approve_this_call,
            estimated_cost_usd=estimated_cost_usd,
            max_cost_usd=max_cost_usd,
        )
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 26000:
            raise CloudVideoError("El prompt debe contener entre 1 y 26000 caracteres.")
        if type(duration_seconds) is not int or not 3 <= duration_seconds <= MAX_KLING_CLIP_SECONDS:
            raise CloudVideoError("Kling 4.0 genera clips de 3 a 30 segundos; divide el episodio en clips.")
        if aspect_ratio not in ALLOWED_ASPECT_RATIOS:
            raise CloudVideoError("Relación de aspecto no admitida.")
        if resolution not in {"720p", "1080p", "4k"}:
            raise CloudVideoError("Resolución Kling no admitida.")
        if type(native_audio) is not bool or type(multi_shot) is not bool:
            raise CloudVideoError("native_audio y multi_shot deben ser booleanos.")
        contents: list[dict[str, Any]] = [{"type": "prompt", "text": prompt.strip()}]
        refs = references or []
        if not isinstance(refs, list) or len(refs) > 14:
            raise CloudVideoError("Se admiten hasta 14 referencias además del prompt.")
        for item in refs:
            if not isinstance(item, dict):
                raise CloudVideoError("Cada referencia debe ser un objeto.")
            kind = item.get("type")
            if kind == "voice":
                voice_id = item.get("voice_id")
                ref_id = item.get("id")
                if not isinstance(voice_id, str) or not voice_id.strip() or not isinstance(ref_id, str) or not ref_id.strip():
                    raise CloudVideoError("Las referencias de voz requieren voice_id e id del proveedor.")
                contents.append({"type": "voice", "voice_id": voice_id, "id": ref_id})
            elif kind in {"refer_image", "first_frame", "last_frame", "middle_frame"}:
                url = _https_url(item.get("url"), "Referencia visual")
                ref_id = item.get("id")
                if not isinstance(ref_id, str) or not ref_id.strip():
                    raise CloudVideoError("Las referencias visuales requieren un id.")
                contents.append({"type": kind, "url": url, "id": ref_id})
            else:
                raise CloudVideoError("Tipo de referencia no permitido; usa voz o imagen con esquema documentado.")
        if sum(1 for item in contents if item["type"] == "voice") > 3:
            raise CloudVideoError("Kling admite como máximo 3 perfiles de voz por tarea.")
        body = {
            "contents": contents,
            "settings": {
                "duration": duration_seconds,
                "aspect_ratio": aspect_ratio,
                "resolution": resolution,
                "audio": "native" if native_audio else "off",
                "multi_shot": multi_shot,
            },
        }
        payload = self._request("POST", KLING_OMNI_ENDPOINT, json=body)
        data = payload.get("data")
        if not isinstance(data, dict) or not data.get("task_id", data.get("id")):
            raise CloudVideoError("Kling no devolvió un identificador de tarea; comprueba el panel antes de repetir.")
        return {
            "provider": "kling",
            "task_id": str(data.get("task_id", data.get("id"))),
            "status": data.get("status", "submitted"),
            "estimated_cost_usd": str(estimate),
            "publication": False,
        }

    def get_task(self, task_id: str) -> dict[str, Any]:
        """Read one existing task; never creates or retries a generation."""
        if not isinstance(task_id, str) or not task_id.strip() or len(task_id) > 128:
            raise CloudVideoError("task_id no válido.")
        payload = self._request("GET", "/tasks", params={"task_ids": task_id})
        data = payload.get("data")
        if isinstance(data, list):
            task = next((item for item in data if isinstance(item, dict) and str(item.get("id")) == task_id), None)
        elif isinstance(data, dict):
            task = data
        else:
            task = None
        if task is None:
            raise CloudVideoError("Kling no encontró la tarea solicitada.")
        result = task.get("task_result") or {}
        videos = result.get("videos") if isinstance(result, dict) else None
        video_url = videos[0].get("url") if isinstance(videos, list) and videos and isinstance(videos[0], dict) else None
        return {
            "provider": "kling",
            "task_id": task_id,
            "status": task.get("status"),
            "video_url": video_url,
            "error": str(task.get("message") or "")[:500],
            "publication": False,
        }
