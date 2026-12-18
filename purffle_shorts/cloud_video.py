"""Guarded adapter for explicitly selected hosted Gradio video-generation Spaces.

Only repository-reviewed, explicitly allowlisted free Spaces may be invoked.
No provider is selected automatically and this module never publishes.
"""
from __future__ import annotations

import json
import inspect
import math
import os
import queue
import threading
import shutil
import subprocess
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class CloudVideoError(ValueError):
    """Invalid request, quota guard, or provider result."""


# Deliberately empty: no real Space has passed a live API, pricing, and quota
# verification yet. Add an exact owner/name only after that verification.
VERIFIED_FREE_SPACES: frozenset[str] = frozenset()
DEFAULT_MAX_OUTPUT_BYTES = 250 * 1024 * 1024
DEFAULT_PROVIDER_TIMEOUT_SECONDS = 900
DEFAULT_CLIENT_CONNECT_TIMEOUT_SECONDS = 30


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
    current = base
    for part in rel.parts:
        if part in {"", ".", ".."}:
            raise CloudVideoError("Ruta de salida no segura.")
        current = current / part
        if current.is_symlink():
            raise CloudVideoError("No se permiten enlaces simbólicos en la ruta de salida.")
    if candidate.exists():
        raise CloudVideoError(f"Se protege el archivo existente contra sobrescritura: {candidate}")
    if base not in candidate.parent.resolve().parents and candidate.parent.resolve() != base:
        raise CloudVideoError("La salida debe permanecer dentro del directorio de producción.")
    return candidate


def _open_destination_parent(root: Path, relative: str) -> tuple[int, Path, str]:
    """Open/create each directory without following symlinks; retain its fd across the job."""
    if not (os.name == "posix" and hasattr(os, "O_NOFOLLOW")
            and os.open in os.supports_dir_fd and os.mkdir in os.supports_dir_fd
            and os.stat in os.supports_dir_fd and os.link in os.supports_dir_fd):
        raise CloudVideoError("La escritura cloud segura requiere operaciones POSIX dir_fd y O_NOFOLLOW.")
    rel = Path(relative)
    if rel.is_absolute() or not relative or rel.suffix.lower() != ".mp4":
        raise CloudVideoError("La salida debe ser una ruta relativa MP4.")
    if any(part in {"", ".", ".."} for part in rel.parts):
        raise CloudVideoError("Ruta de salida no segura.")
    root.mkdir(parents=True, exist_ok=True)
    base = root.expanduser().resolve()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        directory_fd = os.open(base, flags)
        for part in rel.parts[:-1]:
            try:
                os.mkdir(part, mode=0o700, dir_fd=directory_fd)
            except FileExistsError:
                pass
            next_fd = os.open(part, flags, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        filename = rel.parts[-1]
        try:
            os.stat(filename, dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise CloudVideoError("Se protege el archivo existente contra sobrescritura.")
        return directory_fd, base / rel, filename
    except Exception:
        if "directory_fd" in locals():
            os.close(directory_fd)
        raise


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
        candidate = getattr(item, "path", None)
        if candidate is None and isinstance(item, (str, os.PathLike)):
            candidate = item
        if isinstance(candidate, (str, os.PathLike)):
            path = Path(candidate).expanduser()
            if path.is_file() and path.suffix.lower() == ".mp4":
                return path.resolve()
    raise CloudVideoError("El Space no devolvió un MP4 local reconocible; no se descargan URLs arbitrarias.")


def _copy_exclusive(source: Path, directory_fd: int, filename: str, max_output_bytes: int) -> None:
    """Copy a bounded file through a held directory fd and link it without overwriting."""
    temporary_name = f".{filename}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = None
    try:
        fd = os.open(temporary_name, flags, 0o600, dir_fd=directory_fd)
        total = 0
        with source.open("rb") as src, os.fdopen(fd, "wb", closefd=True) as dst:
            fd = None
            while chunk := src.read(1024 * 1024):
                total += len(chunk)
                if total > max_output_bytes:
                    raise CloudVideoError(
                        f"El vídeo supera el límite de {max_output_bytes} bytes; se cancela la copia."
                    )
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
        os.link(temporary_name, filename, src_dir_fd=directory_fd,
                dst_dir_fd=directory_fd, follow_symlinks=False)
    except FileExistsError as exc:
        raise CloudVideoError("El archivo de destino apareció durante la generación; no se sobrescribió.") from exc
    except OSError as exc:
        raise CloudVideoError(f"No se pudo copiar el vídeo de forma segura: {exc}") from exc
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(temporary_name, dir_fd=directory_fd)
        except FileNotFoundError:
            pass



def _create_client_with_timeout(client_factory, space_id: str, *, token: str | None,
                                timeout_seconds: int):
    """Initialize Gradio in a daemon thread with a bounded wait."""
    result_queue: queue.Queue = queue.Queue(maxsize=1)

    def initialize() -> None:
        try:
            parameters = inspect.signature(client_factory).parameters
            kwargs = {
                "verbose": False,
                "httpx_kwargs": {"timeout": DEFAULT_CLIENT_CONNECT_TIMEOUT_SECONDS},
            }
            if token:
                if "token" in parameters:
                    kwargs["token"] = token
                elif "hf_token" in parameters:
                    kwargs["hf_token"] = token
                elif any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
                    kwargs["token"] = token
                else:
                    raise CloudVideoError(
                        "La versión instalada de gradio_client no admite autenticación por token."
                    )
            client = client_factory(space_id, **kwargs)
            result_queue.put((True, client))
        except BaseException as exc:
            result_queue.put((False, exc))

    worker = threading.Thread(target=initialize, name="purffle-gradio-init", daemon=True)
    worker.start()
    worker.join(timeout_seconds)
    if worker.is_alive():
        raise CloudVideoError(
            f"La inicialización del Space excedió {timeout_seconds}s; se cancela antes de enviar el trabajo."
        )
    try:
        succeeded, value = result_queue.get_nowait()
    except queue.Empty as exc:
        raise CloudVideoError("La inicialización del cliente Gradio terminó sin resultado.") from exc
    if not succeeded:
        raise CloudVideoError(f"No se pudo inicializar el cliente Gradio ({type(value).__name__}); revisa el Space y la conectividad.") from value
    return value


def _submit_with_timeout(client, inputs: list[Any], api_name: str, timeout_seconds: int):
    """Submit a queued job and enforce a deadline with best-effort cancellation."""
    job = client.submit(*inputs, api_name=api_name)
    try:
        return job.result(timeout=timeout_seconds)
    except TimeoutError as exc:
        try:
            job.cancel()
        except Exception:
            pass
        raise CloudVideoError(
            f"La generación excedió el límite de {timeout_seconds}s; se solicitó cancelar el trabajo."
        ) from exc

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
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    hf_token: str | None = None,
    provider_timeout_seconds: int = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    client_initialization_timeout_seconds: int = DEFAULT_CLIENT_CONNECT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Run one explicitly approved job from a repository-verified free Space."""
    if not approve_this_call:
        raise CloudVideoError("Generación remota bloqueada: falta approve_this_call=True.")
    if (not isinstance(space_id, str) or len(space_id.split("/")) != 2
            or any(not part or part.strip() != part or any(c.isspace() for c in part) for part in space_id.split("/"))
            or not isinstance(api_name, str) or not api_name.strip() or api_name.strip() != api_name):
        raise CloudVideoError("Indica un Space ID owner/name y api_name válidos.")
    if space_id not in VERIFIED_FREE_SPACES:
        raise CloudVideoError(
            f"Space bloqueado: {space_id!r} no está en la lista de proveedores gratuitos verificados de Purffle."
        )
    if (type(daily_gpu_budget_seconds) is not int or type(estimated_gpu_seconds) is not int
            or daily_gpu_budget_seconds <= 0 or estimated_gpu_seconds <= 0):
        raise CloudVideoError("El presupuesto y la reserva estimada deben ser enteros positivos.")
    if type(max_output_bytes) is not int or max_output_bytes <= 0:
        raise CloudVideoError("max_output_bytes debe ser un entero positivo.")
    if (type(provider_timeout_seconds) is not int or provider_timeout_seconds <= 0
            or type(client_initialization_timeout_seconds) is not int
            or client_initialization_timeout_seconds <= 0):
        raise CloudVideoError("Los límites de tiempo deben ser enteros positivos.")
    if hf_token is not None and (not isinstance(hf_token, str) or not hf_token.strip()):
        raise CloudVideoError("hf_token debe ser una cadena no vacía o None.")
    token = hf_token or os.environ.get("HF_TOKEN")
    if not isinstance(inputs, list):
        raise CloudVideoError("inputs debe ser una lista de argumentos del endpoint.")
    root = Path(output_root)
    destination = _safe_destination(root, output_relative)
    directory_fd, destination, filename = _open_destination_parent(root, output_relative)
    ledger = Path(ledger_path).expanduser().resolve()
    probe_executable = shutil.which(ffprobe)
    if probe_executable is None and Path(ffprobe).is_file():
        probe_executable = str(Path(ffprobe).resolve())
    if probe_executable is None:
        os.close(directory_fd)
        raise CloudVideoError(
            "No se encuentra ffprobe. Instala FFmpeg (incluye ffprobe) y asegúrate de que esté en PATH."
        )
    if not Path("/proc/self/fd").is_dir():
        os.close(directory_fd)
        raise CloudVideoError("La validación segura del MP4 requiere /proc/self/fd en este sistema Linux.")

    if client_factory is None:
        try:
            from gradio_client import Client
        except ImportError as exc:
            os.close(directory_fd)
            raise CloudVideoError("Falta la dependencia opcional gradio_client.") from exc
        client_factory = Client
    client = None
    try:
        client = _create_client_with_timeout(
            client_factory,
            space_id,
            token=token,
            timeout_seconds=client_initialization_timeout_seconds,
        )
    except Exception:
        os.close(directory_fd)
        raise

    today = datetime.now(timezone.utc).date().isoformat()
    lock_path = ledger.with_name(ledger.name + ".lock")
    try:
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
            result = _submit_with_timeout(client, inputs, api_name, provider_timeout_seconds)
            source = _video_path(result)
            if source.stat().st_size > max_output_bytes:
                raise CloudVideoError(
                    f"El vídeo supera el límite de {max_output_bytes} bytes; se rechaza antes de copiar."
                )
            temporary_probe_path = f"/proc/self/fd/{directory_fd}/{filename}"
            _copy_exclusive(source, directory_fd, filename, max_output_bytes)
            created_destination = True
            probe = subprocess.run(
                [probe_executable, "-v", "error", "-show_entries",
                 "format=format_name,duration:stream=codec_type,codec_name,width,height",
                 "-of", "json", temporary_probe_path],
                check=True, capture_output=True, text=True, timeout=30, pass_fds=(directory_fd,),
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
                os.unlink(filename, dir_fd=directory_fd)
            raise
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError, TypeError) as exc:
            if created_destination:
                os.unlink(filename, dir_fd=directory_fd)
            raise CloudVideoError(f"Falló la validación o el guardado del vídeo: {exc}") from exc
        except Exception as exc:
            if created_destination:
                os.unlink(filename, dir_fd=directory_fd)
            raise CloudVideoError(f"Falló la generación en el proveedor Gradio: {exc}") from exc
    finally:
        if client is not None:
            close = getattr(client, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        os.close(directory_fd)
