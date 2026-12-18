"""Guarded Sync Labs lip-sync adapter for approved Purffle character audio.

Only submits after explicit per-call approval and a caller-provided price quote/cap.
The API receives HTTPS video/audio URLs; this module does not upload, retry, download,
replace approved source audio, or publish. Query an existing generation ID after submit.
"""
from __future__ import annotations

import os
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

import requests

from .cloud_video import CloudVideoError

SYNC_API_BASE = "https://api.sync.so"
SYNC_MODELS = {"lipsync-2", "lipsync-2-pro", "lipsync-1.9.0-beta", "react-1", "sync-3"}


def _url(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise CloudVideoError(f"{label} debe ser una URL HTTPS.")
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise CloudVideoError(f"{label} debe ser una URL HTTPS pública sin credenciales.")
    return value


def _cost_guard(*, approve_this_call: bool, estimated_cost_usd: str | float | int | None,
                max_cost_usd: str | float | int | None, free_trial: bool, duration_seconds: float) -> Decimal:
    if approve_this_call is not True:
        raise CloudVideoError("Sincronización de labios bloqueada: falta aprobación explícita para esta llamada.")
    if free_trial:
        if estimated_cost_usd is None:
            estimated_cost_usd = 0
        if max_cost_usd is None:
            max_cost_usd = 0
        if duration_seconds > 15:
            raise CloudVideoError("La prueba gratuita de Sync Labs está limitada a 15 segundos por generación.")
    if estimated_cost_usd is None or max_cost_usd is None:
        raise CloudVideoError("Falta cotización previa y límite máximo de gasto; no se envió ninguna solicitud.")
    try:
        estimate, cap = Decimal(str(estimated_cost_usd)), Decimal(str(max_cost_usd))
    except (InvalidOperation, ValueError) as exc:
        raise CloudVideoError("La cotización y el límite deben ser importes decimales válidos.") from exc
    if not estimate.is_finite() or not cap.is_finite() or estimate < 0 or cap < 0 or estimate > cap:
        raise CloudVideoError("La cotización supera el límite aprobado o contiene un importe inválido.")
    if free_trial and (estimate != 0 or cap != 0):
        raise CloudVideoError("La prueba gratuita solo permite coste cero; no se autoriza facturación.")
    return estimate


class SyncLabsClient:
    """API client for audio-driven lip movement; leaves source audio untouched."""

    def __init__(self, *, api_key: str | None = None, session=None, timeout: int = 45):
        self.api_key = (api_key or os.getenv("SYNC_API_KEY", "")).strip()
        if not self.api_key:
            raise CloudVideoError("Falta SYNC_API_KEY; guárdala en el gestor de secretos, nunca en Git.")
        self.session = session or requests.Session()
        self.timeout = timeout

    def _request(self, method: str, path: str, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        headers["x-api-key"] = self.api_key
        headers["Content-Type"] = "application/json"
        try:
            response = self.session.request(
                method, f"{SYNC_API_BASE}{path}", headers=headers, timeout=self.timeout, **kwargs
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            raise CloudVideoError(f"Error de conexión con Sync Labs ({type(exc).__name__}); consulta el ID antes de repetir.") from exc
        except ValueError as exc:
            raise CloudVideoError("Sync Labs devolvió una respuesta JSON no válida.") from exc

    def submit_lipsync(
        self, *, video_url: str, audio_url: str, duration_seconds: float,
        approve_this_call: bool = False, estimated_cost_usd: str | float | int | None = None,
        max_cost_usd: str | float | int | None = None, free_trial: bool = False,
        model: str = "lipsync-2", output_file_name: str = "purffle-lipsync",
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Create a lip-sync job for one speaker/shot, preserving the supplied audio track."""
        if not isinstance(duration_seconds, (int, float)) or isinstance(duration_seconds, bool) or not 0 < duration_seconds <= 1800:
            raise CloudVideoError("La duración debe estar entre 0 y 1800 segundos.")
        if type(free_trial) is not bool:
            raise CloudVideoError("free_trial debe ser booleano.")
        estimate = _cost_guard(
            approve_this_call=approve_this_call, estimated_cost_usd=estimated_cost_usd,
            max_cost_usd=max_cost_usd, free_trial=free_trial, duration_seconds=duration_seconds,
        )
        if model not in SYNC_MODELS:
            raise CloudVideoError("Modelo Sync Labs no admitido.")
        if not isinstance(output_file_name, str) or not output_file_name.strip() or len(output_file_name) > 80:
            raise CloudVideoError("output_file_name no válido.")
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 128:
            raise CloudVideoError("Se requiere una clave de idempotencia estable para evitar duplicados.")
        body = {
            "model": model,
            "input": [{"type": "video", "url": _url(video_url, "Vídeo")},
                      {"type": "audio", "url": _url(audio_url, "Audio")}],
            "outputFileName": output_file_name.strip(),
        }
        try:
            response = self.session.request(
                "POST", f"{SYNC_API_BASE}/v2/generate",
                headers={"x-api-key": self.api_key, "Content-Type": "application/json",
                         "Idempotency-Key": idempotency_key},
                json=body, timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise CloudVideoError(
                f"Sync Labs no confirmó la solicitud ({type(exc).__name__}); conserva la misma clave de idempotencia y consulta el resultado antes de reintentar."
            ) from exc
        except ValueError as exc:
            raise CloudVideoError("Sync Labs devolvió una respuesta JSON no válida.") from exc
        if not isinstance(payload, dict) or not payload.get("id"):
            raise CloudVideoError("Sync Labs no devolvió ID; no se debe enviar una segunda generación a ciegas.")
        return {
            "provider": "sync-labs", "generation_id": str(payload["id"]),
            "status": payload.get("status", "PENDING"),
            "model": payload.get("model", model),
            "estimated_cost_usd": str(estimate), "publication": False,
        }

    def get_generation(self, generation_id: str) -> dict[str, Any]:
        """Read an existing job status without creating another generation."""
        if not isinstance(generation_id, str) or not generation_id.strip() or len(generation_id) > 128:
            raise CloudVideoError("generation_id no válido.")
        payload = self._request("GET", f"/v2/generate/{generation_id}")
        if not isinstance(payload, dict) or payload.get("id") != generation_id:
            raise CloudVideoError("Sync Labs no devolvió la generación solicitada.")
        return {
            "provider": "sync-labs", "generation_id": generation_id,
            "status": payload.get("status"), "output_url": payload.get("outputUrl"),
            "error": str(payload.get("error") or "")[:500], "publication": False,
        }
