"""Guarded adapter for user-selected hosted Gradio video-generation Spaces.

This adapter does not assume a provider is free or production-ready. It requires
an explicit endpoint and per-call budget approval, records a local usage ledger,
and never uploads or publishes. The caller must supply the exact input arguments
documented by the selected Space.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from datetime import date
from pathlib import Path
from typing import Any


class CloudVideoError(ValueError):
    """Invalid cloud-video request, quota guard, or provider result."""


def _safe_destination(root: Path, relative: str) -> Path:
    base = root.expanduser().resolve()
    target = (base / relative).resolve()
    if target == base or base not in target.parents or target.suffix.lower() != ".mp4":
        raise CloudVideoError("La salida debe ser un MP4 dentro del directorio de producción.")
    if target.exists():
        raise CloudVideoError(f"Se protege el archivo existente contra sobrescritura: {target}")
    return target


def _read_ledger(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "days": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CloudVideoError(f"No se puede leer el registro de cuota: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("days"), dict):
        raise CloudVideoError("Registro de cuota no válido; se detiene para evitar consumo no controlado.")
    return data


def _save_ledger(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _video_path(result: Any) -> Path:
    """Extract a returned local file path without guessing URLs or downloading arbitrary content."""
    candidates: list[Any] = [result]
    if isinstance(result, (tuple, list)):
        candidates = list(result)
    if isinstance(result, dict):
        candidates = [result.get("video"), result.get("file"), result.get("path")]
    for item in candidates:
        if isinstance(item, dict):
            item = item.get("path")
        if isinstance(item, str) and item.strip():
            path = Path(item).expanduser()
            if path.is_file() and path.suffix.lower() in {".mp4", ".webm", ".mov"}:
                return path.resolve()
    raise CloudVideoError("El Space no devolvió un archivo de vídeo local reconocible; no se inventa una descarga.")


def render_gradio_space(
    *,
    space_id: str,
    api_name: str,
    inputs: list[Any],
    output_root: str | Path,
    output_relative: str,
    ledger_path: str | Path,
    daily_gpu_budget_seconds: int,
    estimated_gpu_seconds: int,
    approve_this_call: bool = False,
    client_factory=None,
    ffprobe: str = "ffprobe",
) -> dict[str, Any]:
    """Run one explicitly approved Gradio Space job and account its estimated GPU budget.

    The estimate is a conservative caller-supplied reservation, not a provider quote.
    This function refuses to run unless the caller explicitly approves the call.
    """
    if not approve_this_call:
        raise CloudVideoError("Generación remota bloqueada: falta approve_this_call=True.")
    if not isinstance(space_id, str) or "/" not in space_id or not api_name:
        raise CloudVideoError("Indica el Space ID y api_name exactos publicados por el proveedor.")
    if daily_gpu_budget_seconds <= 0 or estimated_gpu_seconds <= 0:
        raise CloudVideoError("El presupuesto y la reserva estimada deben ser positivos.")
    root = Path(output_root)
    destination = _safe_destination(root, output_relative)
    ledger = Path(ledger_path).expanduser().resolve()
    data = _read_ledger(ledger)
    today = date.today().isoformat()
    used = data["days"].get(today, 0)
    if isinstance(used, bool) or not isinstance(used, int) or used < 0:
        raise CloudVideoError("El consumo registrado no es válido; se detiene.")
    if used + estimated_gpu_seconds > daily_gpu_budget_seconds:
        raise CloudVideoError(
            f"Cuota diaria insuficiente: {used}s usados + {estimated_gpu_seconds}s reservados "
            f"> {daily_gpu_budget_seconds}s permitidos."
        )
    if client_factory is None:
        try:
            from gradio_client import Client
        except ImportError as exc:
            raise CloudVideoError(
                "Falta la dependencia opcional gradio_client. Instálala solo si has elegido un Space concreto."
            ) from exc
        client_factory = Client

    # Reserve before network access. Failed requests remain charged conservatively:
    # provider-side GPU work may have started even if the client lost the response.
    data["days"][today] = used + estimated_gpu_seconds
    _save_ledger(ledger, data)
    try:
        client = client_factory(space_id)
        result = client.predict(*inputs, api_name=api_name)
        source = _video_path(result)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_name,width,height",
             "-of", "json", str(destination)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        metadata = json.loads(probe.stdout)
        streams = metadata.get("streams", [])
        video_stream = next((s for s in streams if "width" in s and "height" in s), None)
        duration = float((metadata.get("format") or {}).get("duration", 0))
        if not video_stream or duration <= 0:
            raise CloudVideoError("El archivo devuelto no contiene un vídeo válido.")
        return {
            "path": str(destination),
            "duration_seconds": duration,
            "width": int(video_stream["width"]),
            "height": int(video_stream["height"]),
            "codec": video_stream.get("codec_name", ""),
            "space_id": space_id,
            "api_name": api_name,
            "reserved_gpu_seconds": estimated_gpu_seconds,
            "ledger_date": today,
            "publication": False,
        }
    except Exception:
        destination.unlink(missing_ok=True)
        raise
