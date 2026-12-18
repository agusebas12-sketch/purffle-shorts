"""Explicitly guarded adapter for Action Editor Studio's Hugging Face ZeroGPU API.

This provider uses the caller's own free Hugging Face GPU quota. It is not enabled
until a user-authorized live smoke test confirms the current Space contract.
No publishing or paid fallback is performed.
"""
from __future__ import annotations

import inspect
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from .cloud_video import (
    CloudVideoError,
    _copy_exclusive,
    _file_lock,
    _open_destination_parent,
    _read_ledger,
    _safe_destination,
    _save_ledger,
)

ACTION_EDITOR_SPACE_ID = "actioneditor/action-editor-studio"
ACTION_EDITOR_HOST = "actioneditor-action-editor-studio.hf.space"
ACTION_EDITOR_BASE_URL = f"https://{ACTION_EDITOR_HOST}"
# Keep disabled until an explicitly approved live request succeeds and its output is reviewed.
ACTION_EDITOR_LIVE_VERIFIED = False
MAX_FREE_DAILY_GPU_SECONDS = 300
MAX_PROVIDER_BUDGET_MINUTES = 4
DEFAULT_MAX_OUTPUT_BYTES = 250 * 1024 * 1024


def _make_client(client_factory, token: str, timeout_seconds: int):
    parameters = inspect.signature(client_factory).parameters
    kwargs: dict[str, Any] = {
        "verbose": False,
        "httpx_kwargs": {"timeout": timeout_seconds},
    }
    if "token" in parameters:
        kwargs["token"] = token
    elif "hf_token" in parameters:
        kwargs["hf_token"] = token
    elif any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        kwargs["token"] = token
    else:
        raise CloudVideoError("La versión instalada de gradio_client no admite autenticación Hugging Face.")
    return client_factory(ACTION_EDITOR_SPACE_ID, **kwargs)


def _provider_file_url(value: Any) -> str:
    if not isinstance(value, str):
        raise CloudVideoError("El proveedor no devolvió una URL de archivo válida.")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname != ACTION_EDITOR_HOST
            or parsed.username or parsed.password
            or not parsed.path.startswith("/gradio_api/file=")
            or parsed.query or parsed.fragment):
        raise CloudVideoError("Se rechazó una URL de archivo fuera del host y ruta permitidos de Action Editor.")
    if not parsed.path.lower().endswith(".mp4"):
        raise CloudVideoError("Action Editor no devolvió un MP4 final.")
    return value


def _download_video(url: str, destination: Path, token: str, max_bytes: int, get=requests.get) -> None:
    url = _provider_file_url(url)
    headers = {"X-HF-Authorization": f"Bearer {token}"}
    total = 0
    try:
        response = get(url, headers=headers, stream=True, timeout=(15, 60))
        response.raise_for_status()
        with destination.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise CloudVideoError(f"El vídeo supera el límite de {max_bytes} bytes.")
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
    except CloudVideoError:
        destination.unlink(missing_ok=True)
        raise
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise CloudVideoError(f"No se pudo descargar el MP4 desde Action Editor: {exc}") from exc
    if total <= 0:
        destination.unlink(missing_ok=True)
        raise CloudVideoError("Action Editor devolvió un archivo vacío.")


def _submit(client, args: list[Any], api_name: str, timeout_seconds: int):
    job = client.submit(*args, api_name=api_name)
    try:
        return job.result(timeout=timeout_seconds)
    except TimeoutError as exc:
        try:
            job.cancel()
        except Exception:
            pass
        raise CloudVideoError(
            f"Action Editor excedió {timeout_seconds}s durante {api_name}; se solicitó cancelar la llamada. "
            "La cancelación remota es de mejor esfuerzo."
        ) from exc


def render_action_editor_video(
    *,
    prompt: str,
    output_root: str | Path,
    output_relative: str,
    ledger_path: str | Path,
    estimated_gpu_seconds: int,
    approve_this_call: bool = False,
    start_image_path: str | Path | None = None,
    model: str = "a14b",
    size: str = "Portrait 480p",
    seconds: int = 5,
    piece: str = "5 s pieces",
    seed: int = 1,
    hf_token: str | None = None,
    client_factory=None,
    download_get=requests.get,
    ffprobe: str = "ffprobe",
    provider_timeout_seconds: int = 900,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> dict[str, Any]:
    """Generate one vertical clip, using only the caller's explicitly approved free quota."""
    if not approve_this_call:
        raise CloudVideoError("Generación remota bloqueada: falta approve_this_call=True.")
    if not ACTION_EDITOR_LIVE_VERIFIED:
        raise CloudVideoError(
            "Action Editor está integrado en modo seguro, pero sigue deshabilitado hasta una prueba "
            "real autorizada y una revisión visual del resultado."
        )
    token = hf_token or os.environ.get("HF_TOKEN")
    if not isinstance(token, str) or not token.strip():
        raise CloudVideoError("Falta HF_TOKEN. Crea un token Hugging Face de lectura y guárdalo en el entorno seguro.")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000:
        raise CloudVideoError("El prompt debe contener entre 1 y 4000 caracteres.")
    if model not in {"a14b", "Fast"}:
        raise CloudVideoError("model debe ser 'a14b' o 'Fast'.")
    if size not in {"Portrait 480p", "Portrait 720p"}:
        raise CloudVideoError("Solo se permiten tamaños verticales Portrait 480p o Portrait 720p.")
    if type(seconds) is not int or not 5 <= seconds <= 60:
        raise CloudVideoError("seconds debe estar entre 5 y 60.")
    if piece not in {"5 s pieces", "2.5 s pieces"}:
        raise CloudVideoError("piece debe ser '5 s pieces' o '2.5 s pieces'.")
    if type(seed) is not int or type(estimated_gpu_seconds) is not int or estimated_gpu_seconds <= 0:
        raise CloudVideoError("seed y estimated_gpu_seconds deben ser enteros; la reserva debe ser positiva.")
    if estimated_gpu_seconds > MAX_FREE_DAILY_GPU_SECONDS:
        raise CloudVideoError("La reserva supera los 300 segundos diarios incluidos en una cuenta gratuita.")
    if type(provider_timeout_seconds) is not int or provider_timeout_seconds <= 0:
        raise CloudVideoError("provider_timeout_seconds debe ser un entero positivo.")
    if type(max_output_bytes) is not int or max_output_bytes <= 0:
        raise CloudVideoError("max_output_bytes debe ser un entero positivo.")
    if start_image_path is not None:
        start_image = Path(start_image_path).expanduser().resolve()
        if not start_image.is_file() or start_image.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise CloudVideoError("La referencia inicial debe ser una imagen PNG, JPG o WEBP existente.")
        if start_image.stat().st_size > 20 * 1024 * 1024:
            raise CloudVideoError("La imagen de referencia supera el límite de 20 MiB.")

    root = Path(output_root)
    _safe_destination(root, output_relative)
    directory_fd, destination, filename = _open_destination_parent(root, output_relative)
    probe_executable = shutil.which(ffprobe)
    if probe_executable is None and Path(ffprobe).is_file():
        probe_executable = str(Path(ffprobe).resolve())
    if probe_executable is None:
        os.close(directory_fd)
        raise CloudVideoError("No se encuentra ffprobe; instala FFmpeg y asegúrate de que esté en PATH.")
    if not Path("/proc/self/fd").is_dir():
        os.close(directory_fd)
        raise CloudVideoError("La validación segura del MP4 requiere /proc/self/fd en Linux.")

    if client_factory is None:
        try:
            from gradio_client import Client
        except ImportError as exc:
            os.close(directory_fd)
            raise CloudVideoError("Falta gradio_client. Instala el extra opcional cloud-video.") from exc

        client_factory = Client

    client = None
    ledger = Path(ledger_path).expanduser().resolve()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    lock_path = ledger.with_name(ledger.name + ".lock")
    created_destination = False
    try:
        client = _make_client(client_factory, token.strip(), provider_timeout_seconds)
        with _file_lock(lock_path):
            data = _read_ledger(ledger)
            used = data["days"].get(today, 0)
            if used + estimated_gpu_seconds > MAX_FREE_DAILY_GPU_SECONDS:
                raise CloudVideoError(
                    f"Cuota gratuita local insuficiente: {used}s reservados + {estimated_gpu_seconds}s "
                    f"nuevos > {MAX_FREE_DAILY_GPU_SECONDS}s diarios."
                )
            data["days"][today] = used + estimated_gpu_seconds
            _save_ledger(ledger, data)

        remote_image = None
        if start_image_path is not None:
            uploaded = client.upload_files([str(Path(start_image_path).expanduser().resolve())])
            if not isinstance(uploaded, list) or len(uploaded) != 1 or not isinstance(uploaded[0], str):
                raise CloudVideoError("Action Editor no confirmó la subida de la imagen de referencia.")
            remote_image = uploaded[0]

        params: dict[str, Any] = {
            "prompt": prompt.strip(),
            "model": model,
            "size": size,
            "seconds": seconds,
            "piece": piece,
            "seed": seed,
            "budget": min(MAX_PROVIDER_BUDGET_MINUTES, max(1, math.ceil(estimated_gpu_seconds / 60))),
            "save": False,
            "save_inputs": False,
            "save_settings": False,
        }
        if remote_image:
            params["start_image"] = remote_image

        started = _submit(client, ["video", params], "/start", provider_timeout_seconds)
        if not isinstance(started, dict) or started.get("refused") or not started.get("job"):
            reason = started.get("status", "Action Editor rechazó el trabajo.") if isinstance(started, dict) else "Respuesta inicial no válida."
            raise CloudVideoError(str(reason)[:1000])
        job_id = started["job"]
        deadline = time.monotonic() + provider_timeout_seconds
        final: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            step = _submit(client, [job_id], "/step", max(1, int(deadline - time.monotonic())))
            if not isinstance(step, dict):
                raise CloudVideoError("Action Editor devolvió un estado de trabajo no válido.")
            if step.get("save_blocked"):
                raise CloudVideoError(f"El trabajo {job_id} quedó bloqueado al guardar resultados en el proveedor.")
            if step.get("paused"):
                raise CloudVideoError(
                    f"El trabajo {job_id} quedó pausado por cuota ZeroGPU tras {step.get('gpu_seconds', 0)}s. "
                    "No se ha descargado ni se ha declarado completo."
                )
            if step.get("done"):
                final = step
                break
        if final is None:
            raise CloudVideoError(
                f"El trabajo {job_id} superó el límite total de {provider_timeout_seconds}s. "
                "El proveedor puede conservarlo temporalmente; no se inicia otro trabajo."
            )

        files = final.get("files")
        if not isinstance(files, list):
            raise CloudVideoError("Action Editor no devolvió una lista de archivos.")
        video_urls = []
        for value in files:
            try:
                video_urls.append(_provider_file_url(value))
            except CloudVideoError:
                continue
        if not video_urls:
            raise CloudVideoError("Action Editor terminó sin devolver un enlace MP4 final.")
        video_url = video_urls[-1]

        with tempfile.TemporaryDirectory(prefix="purffle-action-editor-", dir=destination.parent) as temp:
            downloaded = Path(temp) / "provider-output.mp4"
            _download_video(video_url, downloaded, token.strip(), max_output_bytes, get=download_get)
            if downloaded.stat().st_size > max_output_bytes:
                raise CloudVideoError("El MP4 supera el límite de tamaño configurado.")
            temporary_probe_path = f"/proc/self/fd/{directory_fd}/{filename}"
            _copy_exclusive(downloaded, directory_fd, filename, max_output_bytes)
            created_destination = True
            probe = subprocess.run(
                [probe_executable, "-v", "error", "-show_entries",
                 "format=format_name,duration:stream=codec_type,codec_name,width,height",
                 "-of", "json", temporary_probe_path],
                check=True, capture_output=True, text=True, timeout=30, pass_fds=(directory_fd,),
            )
            metadata = json.loads(probe.stdout)
            streams = metadata.get("streams", [])
            video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
            format_name = (metadata.get("format") or {}).get("format_name", "")
            duration = float((metadata.get("format") or {}).get("duration", "nan"))
            if ("mp4" not in format_name.split(",") or not video_stream
                    or type(video_stream.get("width")) is not int
                    or type(video_stream.get("height")) is not int
                    or video_stream["width"] <= 0 or video_stream["height"] <= video_stream["width"]
                    or not math.isfinite(duration) or duration <= 0 or duration > seconds + 1):
                raise CloudVideoError("El resultado no es un MP4 vertical válido con duración y dimensiones esperadas.")
            return {
                "path": str(destination),
                "duration_seconds": duration,
                "width": video_stream["width"],
                "height": video_stream["height"],
                "codec": video_stream.get("codec_name", ""),
                "space_id": ACTION_EDITOR_SPACE_ID,
                "gpu_seconds_reported": final.get("gpu_seconds"),
                "gpu_seconds_reserved": estimated_gpu_seconds,
                "publication": False,
            }
    except CloudVideoError:
        if created_destination:
            os.unlink(filename, dir_fd=directory_fd)
        raise
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError, TypeError) as exc:
        if created_destination:
            os.unlink(filename, dir_fd=directory_fd)
        raise CloudVideoError(f"Falló la descarga o validación del vídeo de Action Editor: {exc}") from exc
    except Exception as exc:
        if created_destination:
            os.unlink(filename, dir_fd=directory_fd)
        raise CloudVideoError(f"Falló la integración con Action Editor: {type(exc).__name__}: {exc}") from exc
    finally:
        if client is not None:
            close = getattr(client, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        os.close(directory_fd)
