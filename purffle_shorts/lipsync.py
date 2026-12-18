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
        self, *, video_url: str, duration_seconds: float, audio_url: str | None = None,
        approve_this_call: bool = False, estimated_cost_usd: str | float | int | None = None,
        max_cost_usd: str | float | int | None = None, free_trial: bool = False,
        model: str = "sync-3", output_file_name: str = "purffle-lipsync",
        idempotency_key: str, speaker_segments: list[dict[str, Any]] | None = None,
        full_audio_url: str | None = None,
    ) -> dict[str, Any]:
        """Create a lip-sync job; optional per-speaker segments retain the full approved mix."""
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
        clean_video_url = _url(video_url, "Vídeo")
        if speaker_segments is None:
            if audio_url is None:
                raise CloudVideoError("Falta audio_url para la sincronización de un único hablante.")
            body = {
                "model": model,
                "input": [{"type": "video", "url": clean_video_url},
                          {"type": "audio", "url": _url(audio_url, "Audio")}],
                "outputFileName": output_file_name.strip(),
            }
        else:
            if not isinstance(speaker_segments, list) or not speaker_segments or len(speaker_segments) > 100:
                raise CloudVideoError("speaker_segments debe contener entre 1 y 100 turnos de diálogo.")
            if full_audio_url is None:
                raise CloudVideoError("Falta full_audio_url para conservar la mezcla Qwen3 original.")
            inputs = [
                {"type": "video", "url": clean_video_url},
                {"type": "audio", "url": _url(full_audio_url, "Mezcla Qwen3"), "refId": "fullmix"},
            ]
            segments = []
            previous_end = 0.0
            for index, row in enumerate(speaker_segments, start=1):
                if not isinstance(row, dict):
                    raise CloudVideoError("Cada turno de diálogo debe ser un objeto.")
                start, end = row.get("start_time"), row.get("end_time")
                if (not isinstance(start, (int, float)) or isinstance(start, bool)
                        or not isinstance(end, (int, float)) or isinstance(end, bool)
                        or not 0 <= start < end <= duration_seconds or start < previous_end):
                    raise CloudVideoError("Los turnos deben ser cronológicos, no solaparse y quedar dentro del vídeo.")
                speaker_id = row.get("speaker_id")
                if not isinstance(speaker_id, str) or not speaker_id.strip():
                    raise CloudVideoError("Cada turno necesita speaker_id para conservar la identidad del personaje.")
                ref_id = f"dialogue_{index:03d}"
                inputs.append({
                    "type": "audio", "url": _url(row.get("audio_url"), "Audio de diálogo"),
                    "refId": ref_id,
                })
                active_speaker: dict[str, Any] = {"auto_detect": True}
                face_point = row.get("face_point")
                if face_point is not None:
                    if (not isinstance(face_point, dict)
                            or type(face_point.get("frame_number")) is not int
                            or face_point["frame_number"] < 0
                            or not isinstance(face_point.get("coordinates"), list)
                            or len(face_point["coordinates"]) != 2
                            or any(type(value) is not int or value < 0 for value in face_point["coordinates"])):
                        raise CloudVideoError("face_point requiere frame_number y coordenadas [x, y] en píxeles.")
                    active_speaker = {
                        "frame_number": face_point["frame_number"],
                        "coordinates": face_point["coordinates"],
                    }
                segments.append({
                    "startTime": float(start), "endTime": float(end),
                    "audioInput": {"refId": ref_id},
                    "optionsOverride": {"active_speaker_detection": active_speaker},
                })
                previous_end = float(end)
            body = {
                "model": model,
                "input": inputs,
                "segments": segments,
                "outputAudio": {"refId": "fullmix"},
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
