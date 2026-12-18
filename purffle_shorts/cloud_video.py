"""Guarded adapter for explicitly selected hosted Gradio video-generation Spaces.

No provider is selected automatically and this module never publishes. Quota
accounting is a local conservative reservation, not provider-reported usage.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from collections.abc import Iterator


class CloudVideoError(ValueError):
    """Invalid request, quota guard, or provider result."""


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    """Cross-process exclusive lock; fail closed if the platform lock is unavailable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            if handle.read(1) == b"":
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _safe_destination(root: Path, relative: str) -> Path:
    base = root.expanduser().resolve()
    rel = Path(relative)
    if rel.is_absolute() or not relative or rel.suffix.lower() != ".mp4":
        raise CloudVideoError("La salida debe ser una ruta relativa MP4 dentro del directorio de producción.")
    candidate = base / rel
    # Reject symlinks in every existing component instead of following them.
    current = base
    for part in rel.parts:
        if part in {"", ".", ".."}:
            raise CloudVideoError("Ruta de salida no segura.")
        current = current / part
        if current.is_symlink():
            raise CloudVideoError("No se permiten enlaces simbólicos en la ruta de salida.")
    target = candidate
    if target.exists():
        raise CloudVideoError(f"Se protege el archivo existente contra sobrescritura: {target}")
    if base not in target.parent.resolve().parents and target.parent.resolve() != base:
        raise CloudVideoError("La salida debe permanecer dentro del directorio de producción.")
    return target


def _validate_ledger(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != {"schema_version", "days"}:
        raise CloudVideoError("Registro de cuota no válido; se detiene para evitar consumo no controlado.")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1 or not isinstance(data["days"], dict):
        raise CloudVideoError("Registro de cuota no válido; se detiene para evitar consumo no controlado.")
    for day, seconds in data["days"].items():
        try:
            if not isinstance(day, str) or datetime.strptime(day, "%Y-%m-%d").date().isoformat() != day:
                raise ValueError
        except ValueError as exc:
            raise CloudVideoError("El registro contiene una fecha inválida.") from exc
        if type(seconds) is not int or seconds < 0:
            raise CloudVideoError("El registro contiene un consumo inválido.")
    return data


def _read_ledger(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "days": {}}
    try:
        return _validate_ledger(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        raise CloudVideoError(f"No se puede leer el registro de cuota: {exc}") from exc


def _save_ledger(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as tmp:
            temporary_name = tmp.name
            tmp.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(temporary_name, path)
        temporary_name = None
        if os.name != "nt":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except OSError as exc:
        raise CloudVideoError(f"No se pudo guardar el registro de cuota: {exc}") from exc
    finally:
        if temporary_name:
            Path(temporary_name).unlink(missing_ok=True)


def _video_path(result: Any) -> Path:
    """Extract only a local Gradio file; never fetch arbitrary URLs."""
    pending = list(result) if isinstance(result, (tuple, list)) else [result]
    while pending:
        item = pending.pop(0)
        if isinstance(item, (tuple, list)):
            pending[0:0] = list(item)
            continue
        if isinstance(item, dict):
            for key in ("video", "file", "path", "name"):
                if item.get(key) is not None:
                    pending.insert(0, item[key])
            continue
        # gradio_client FileData and NamedFile expose a local path attribute.
        candidate = getattr(item, "path", None)
        if candidate is None and isinstance(item, (str, os.PathLike)):
            candidate = item
        if isinstance(candidate, (str, os.PathLike)):
            path = Path(candidate).expanduser()
            if path.is_file() and path.suffix.lower() == ".mp4":
                return path.resolve()
    raise CloudVideoError("El Space no devolvió un MP4 local reconocible; no se descargan URLs arbitrarias.")


def _copy_exclusive(source: Path, destination: Path) -> None:
    """Copy to a unique sibling then hard-link into place without overwriting."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=destination.parent, prefix=destination.name + ".", suffix=".tmp", delete=False) as tmp:
            temporary_name = tmp.name
            with source.open("rb") as src:
                shutil.copyfileobj(src, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.link(temporary_name, destination)  # atomic and fails if destination exists
    except FileExistsError as exc:
        raise CloudVideoError("El archivo de destino apareció durante la generación; no se sobrescribió.") from exc
    except OSError as exc:
        raise CloudVideoError(f"No se pudo copiar el vídeo de forma segura: {exc}") from exc
    finally:
        if temporary_name:
            Path(temporary_name).unlink(missing_ok=True)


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
    """Run one explicitly approved Gradio job and reserve its estimated quota."""
    if not approve_this_call:
        raise CloudVideoError("Generación remota bloqueada: falta approve_this_call=True.")
    if (not isinstance(space_id, str) or len(space_id.split("/")) != 2
            or any(not part or part.strip() != part or any(c.isspace() for c in part) for part in space_id.split("/"))
            or not isinstance(api_name, str) or not api_name.strip() or api_name.strip() != api_name):
        raise CloudVideoError("Indica un Space ID owner/name y api_name válidos.")
    if (type(daily_gpu_budget_seconds) is not int or type(estimated_gpu_seconds) is not int
            or daily_gpu_budget_seconds <= 0 or estimated_gpu_seconds <= 0):
        raise CloudVideoError("El presupuesto y la reserva estimada deben ser enteros positivos.")
    if not isinstance(inputs, list):
        raise CloudVideoError("inputs debe ser una lista de argumentos del endpoint.")
    root = Path(output_root)
    destination = _safe_destination(root, output_relative)
    ledger = Path(ledger_path).expanduser().resolve()
    if client_factory is None:
        try:
            from gradio_client import Client
        except ImportError as exc:
            raise CloudVideoError("Falta la dependencia opcional gradio_client.") from exc
        client_factory = Client
    try:
        client = client_factory(space_id)
    except Exception as exc:
        raise CloudVideoError(f"No se pudo inicializar el cliente Gradio: {exc}") from exc

    today = datetime.now(timezone.utc).date().isoformat()
    lock_path = ledger.with_name(ledger.name + ".lock")
    with _file_lock(lock_path):
        data = _read_ledger(ledger)
        used = data["days"].get(today, 0)
        if used + estimated_gpu_seconds > daily_gpu_budget_seconds:
            raise CloudVideoError(
                f"Cuota diaria insuficiente: {used}s usados + {estimated_gpu_seconds}s reservados "
                f"> {daily_gpu_budget_seconds}s permitidos."
            )
        data["days"][today] = used + estimated_gpu_seconds
        _save_ledger(ledger, data)

    created_destination = False
    try:
        result = client.predict(*inputs, api_name=api_name)
        source = _video_path(result)
        _copy_exclusive(source, destination)
        created_destination = True
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=format_name,duration:stream=codec_type,codec_name,width,height",
             "-of", "json", str(destination)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        metadata = json.loads(probe.stdout)
        streams = metadata.get("streams", [])
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        format_name = (metadata.get("format") or {}).get("format_name", "")
        duration = float((metadata.get("format") or {}).get("duration", "nan"))
        if ("mp4" not in format_name.split(",") or not video_stream
                or type(video_stream.get("width")) is not int or type(video_stream.get("height")) is not int
                or video_stream["width"] <= 0 or video_stream["height"] <= 0
                or not math.isfinite(duration) or duration <= 0):
            raise CloudVideoError("El archivo devuelto no es un MP4 con una pista de vídeo y metadatos válidos.")
        return {
            "path": str(destination), "duration_seconds": duration,
            "width": video_stream["width"], "height": video_stream["height"],
            "codec": video_stream.get("codec_name", ""), "space_id": space_id,
            "api_name": api_name, "reserved_gpu_seconds": estimated_gpu_seconds,
            "ledger_date": today, "publication": False,
        }
    except CloudVideoError:
        if created_destination:
            destination.unlink(missing_ok=True)
        raise
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError, TypeError) as exc:
        if created_destination:
            destination.unlink(missing_ok=True)
        raise CloudVideoError(f"Falló la validación o el guardado del vídeo: {exc}") from exc
    except Exception as exc:
        if created_destination:
            destination.unlink(missing_ok=True)
        raise CloudVideoError(f"Falló la generación en el proveedor Gradio: {exc}") from exc
