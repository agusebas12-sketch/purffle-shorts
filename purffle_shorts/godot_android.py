"""Bridge from Purffle to the native Godot Android renderer.

The Android app listens on loopback TCP, receives one GLB + render manifest,
and streams PNG frames back. FFmpeg encodes the frames on the Purffle side.
No publishing, cloud service, or external provider is used.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

ANDROID_PACKAGE = "com.purffle.godotrenderer"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 43171
MAX_MODEL_BYTES = 48 * 1024 * 1024
MAX_PNG_BYTES = 16 * 1024 * 1024
MAX_RESPONSE_LINE = 1024 * 1024


class GodotAndroidRenderError(RuntimeError):
    """The native Android renderer did not produce a valid scene video."""


SUPPORTED_VISEMES = {
    "REST", "SIL", "A", "E", "I", "O", "U", "M", "B", "P",
    "F", "V", "L", "S", "CH", "N", "R",
}


def _validate_facial_timeline(
    timeline: list[dict] | None, duration: float
) -> list[dict]:
    """Validate time-coded viseme cues without inferring phonemes from audio."""
    if timeline is None:
        return []
    if not isinstance(timeline, list) or len(timeline) > 10_000:
        raise GodotAndroidRenderError("La línea temporal facial debe ser una lista de hasta 10000 cues.")
    validated: list[dict] = []
    previous_start = -1.0
    for cue in timeline:
        if not isinstance(cue, dict):
            raise GodotAndroidRenderError("Cada cue facial debe ser un objeto JSON.")
        try:
            start = float(cue["start"])
            end = float(cue["end"])
            viseme = str(cue["viseme"]).upper()
            weight = float(cue.get("weight", 1.0))
        except (KeyError, TypeError, ValueError) as exc:
            raise GodotAndroidRenderError("Cada cue facial requiere start, end y viseme válidos.") from exc
        if not (0.0 <= start < end <= float(duration) + 0.001):
            raise GodotAndroidRenderError("Los tiempos faciales deben estar dentro de la duración del plano.")
        if start < previous_start:
            raise GodotAndroidRenderError("Los cues faciales deben estar ordenados por start.")
        if viseme not in SUPPORTED_VISEMES:
            raise GodotAndroidRenderError(f"Visema no compatible: {viseme}")
        if not 0.0 <= weight <= 1.0:
            raise GodotAndroidRenderError("El peso de cada cue facial debe estar entre 0 y 1.")
        validated.append({"start": start, "end": end, "viseme": viseme, "weight": weight})
        previous_start = start
    return validated


@dataclass(frozen=True)
class GodotAndroidRenderResult:
    output: Path
    frames_rendered: int
    fps: int
    duration: float
    gpu_vendor: str
    gpu_name: str
    renderer: str
    animation: str


def _validate_inputs(
    model_path: str | Path,
    output_path: str | Path,
    duration: float,
    fps: int,
    width: int,
    height: int,
    audio_path: str | Path | None,
) -> tuple[Path, Path, bytes, int, Path | None]:
    model = Path(model_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    audio = Path(audio_path).expanduser().resolve() if audio_path else None

    if model.suffix.lower() != ".glb" or not model.is_file():
        raise GodotAndroidRenderError("El modelo debe existir y ser un archivo GLB binario (.glb).")
    if output.suffix.lower() != ".mp4":
        raise GodotAndroidRenderError("La salida debe tener extensión .mp4.")
    if output.exists() or output.is_symlink():
        raise GodotAndroidRenderError(f"No se sobrescribirá un vídeo existente: {output}")
    if audio is not None and not audio.is_file():
        raise GodotAndroidRenderError(f"No se encuentra el audio: {audio}")
    if isinstance(fps, bool) or not 1 <= fps <= 30:
        raise GodotAndroidRenderError("FPS debe estar entre 1 y 30.")
    if not 0.5 <= float(duration) <= 30.0:
        raise GodotAndroidRenderError("La duración debe estar entre 0,5 y 30 segundos por trabajo.")
    if width < 180 or width > 1080 or height < 320 or height > 1920:
        raise GodotAndroidRenderError("La resolución permitida es de 180x320 a 1080x1920.")
    if abs(width / height - 9 / 16) > 0.002:
        raise GodotAndroidRenderError("La salida debe mantener el formato vertical 9:16.")

    size = model.stat().st_size
    if size < 12 or size > MAX_MODEL_BYTES:
        raise GodotAndroidRenderError("El GLB debe ocupar entre 12 bytes y 48 MiB.")
    data = model.read_bytes()
    if data[:4] != b"glTF" or struct.unpack_from("<I", data, 4)[0] != 2:
        raise GodotAndroidRenderError("El archivo no contiene una cabecera GLB versión 2.")
    if struct.unpack_from("<I", data, 8)[0] != len(data):
        raise GodotAndroidRenderError("La longitud declarada en la cabecera GLB no coincide con el archivo.")

    frames = round(float(duration) * fps)
    if not 1 <= frames <= 900:
        raise GodotAndroidRenderError("El trabajo superaría el límite de 900 fotogramas.")
    return model, output, data, frames, audio


def _launch_android_app() -> str | None:
    candidates = [shutil.which("am"), "/system/bin/am"]
    activity_manager = next((item for item in candidates if item and Path(item).exists()), None)
    if activity_manager is None:
        return "No se encontró Android Activity Manager (am) en este entorno."
    try:
        completed = subprocess.run(
            [
                activity_manager,
                "start",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
                "-p",
                ANDROID_PACKAGE,
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"No se pudo iniciar la aplicación Android: {exc}"
    if completed.returncode:
        detail = (completed.stderr or completed.stdout or "").strip()
        return f"Android no pudo abrir {ANDROID_PACKAGE}: {detail[-500:]}"
    return None


def _connect(host: str, port: int, timeout: int, launch_app: bool) -> socket.socket:
    try:
        return socket.create_connection((host, port), timeout=min(timeout, 5))
    except OSError as initial_error:
        if not launch_app:
            raise GodotAndroidRenderError(
                f"No responde el renderizador en {host}:{port}. Abre Purffle Android Renderer y vuelve a intentarlo."
            ) from initial_error

    launch_error = _launch_android_app()
    deadline = time.monotonic() + 30
    last_error: OSError | None = None
    while time.monotonic() < deadline:
        try:
            return socket.create_connection((host, port), timeout=2)
        except OSError as exc:
            last_error = exc
            time.sleep(0.4)
    detail = f" Detalle de inicio: {launch_error}" if launch_error else ""
    raise GodotAndroidRenderError(
        f"No se pudo conectar con Purffle Android Renderer en {host}:{port}. "
        f"Instala/abre la aplicación Android y vuelve a intentarlo.{detail}"
    ) from last_error


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = stream.read(size - len(chunks))
        if not chunk:
            raise GodotAndroidRenderError("La conexión con Godot se cerró durante el envío de fotogramas.")
        chunks.extend(chunk)
    return bytes(chunks)


def _read_json_line(stream: BinaryIO) -> dict:
    line = stream.readline(MAX_RESPONSE_LINE + 1)
    if not line or len(line) > MAX_RESPONSE_LINE or not line.endswith(b"\n"):
        raise GodotAndroidRenderError("Godot devolvió una respuesta vacía o demasiado grande.")
    try:
        payload = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GodotAndroidRenderError("Godot devolvió una respuesta JSON no válida.") from exc
    if not isinstance(payload, dict):
        raise GodotAndroidRenderError("La respuesta de Godot debe ser un objeto JSON.")
    return payload


def _run_ffmpeg_frame_encoder(
    reader: BinaryIO,
    ffmpeg: str,
    silent_output: Path,
    frame_count: int,
    fps: int,
    timeout: int,
) -> tuple[int, dict]:
    process = subprocess.Popen(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-framerate",
            str(fps),
            "-i",
            "pipe:0",
            "-an",
            "-frames:v",
            str(frame_count),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(silent_output),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    frames = 0
    try:
        assert process.stdin is not None
        for _ in range(frame_count):
            size = struct.unpack("!I", _read_exact(reader, 4))[0]
            if size == 0:
                final = _read_json_line(reader)
                if final.get("type") == "error":
                    raise GodotAndroidRenderError(str(final.get("message", "Error de renderizado en Godot.")))
                raise GodotAndroidRenderError("Godot terminó antes de enviar todos los fotogramas.")
            if size > MAX_PNG_BYTES:
                raise GodotAndroidRenderError("Godot envió un fotograma superior al límite de 16 MiB.")
            png = _read_exact(reader, size)
            if not png.startswith(b"\x89PNG\r\n\x1a\n"):
                raise GodotAndroidRenderError("Godot envió un fotograma que no es PNG.")
            process.stdin.write(png)
            frames += 1

        sentinel = struct.unpack("!I", _read_exact(reader, 4))[0]
        if sentinel != 0:
            raise GodotAndroidRenderError("El flujo de fotogramas no terminó con el marcador esperado.")
        final = _read_json_line(reader)
        if final.get("type") == "error":
            raise GodotAndroidRenderError(str(final.get("message", "Error de renderizado en Godot.")))
        if final.get("type") != "complete" or int(final.get("frames_rendered", -1)) != frame_count:
            raise GodotAndroidRenderError("Godot no confirmó la cantidad completa de fotogramas.")
        process.stdin.close()
        stderr = process.stderr.read() if process.stderr else b""
        return_code = process.wait(timeout=timeout)
        if return_code or not silent_output.is_file() or silent_output.stat().st_size == 0:
            detail = stderr.decode("utf-8", errors="replace")[-1200:]
            raise GodotAndroidRenderError(f"FFmpeg no pudo codificar los fotogramas: {detail}")
        return frames, final
    except Exception:
        try:
            if process.stdin and not process.stdin.closed:
                process.stdin.close()
        except OSError:
            pass
        if process.poll() is None:
            process.kill()
        process.wait()
        raise


def _probe_video(ffprobe: str, path: Path, width: int, height: int, require_audio: bool) -> None:
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise GodotAndroidRenderError("FFprobe no pudo validar el MP4 final.")
    try:
        streams = json.loads(result.stdout).get("streams", [])
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise GodotAndroidRenderError("FFprobe devolvió metadatos no válidos.") from exc
    video = [item for item in streams if item.get("codec_type") == "video"]
    audio = [item for item in streams if item.get("codec_type") == "audio"]
    if len(video) != 1 or video[0].get("width") != width or video[0].get("height") != height:
        raise GodotAndroidRenderError("El MP4 no contiene exactamente un vídeo con la resolución solicitada.")
    if require_audio and not audio:
        raise GodotAndroidRenderError("El MP4 final no contiene la pista de audio solicitada.")


def render_android_scene(
    model_path: str | Path,
    output_path: str | Path,
    *,
    animation: str = "",
    duration: float = 8.0,
    fps: int = 24,
    width: int = 720,
    height: int = 1280,
    audio_path: str | Path | None = None,
    facial_timeline: list[dict] | None = None,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    timeout: int = 900,
    launch_app: bool = True,
    ffmpeg: str | None = None,
    ffprobe: str | None = None,
) -> GodotAndroidRenderResult:
    """Render one 9:16 GLB scene on the Android GPU and encode it locally with FFmpeg."""
    model, output, model_bytes, frame_count, audio = _validate_inputs(
        model_path, output_path, duration, fps, width, height, audio_path
    )
    validated_facial_timeline = _validate_facial_timeline(facial_timeline, duration)
    if not 1 <= int(port) <= 65535 or timeout < 1:
        raise GodotAndroidRenderError("Puerto o timeout no válido.")
    ffmpeg_bin = ffmpeg or shutil.which("ffmpeg")
    ffprobe_bin = ffprobe or shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        raise GodotAndroidRenderError("FFmpeg y FFprobe deben estar instalados en el entorno de Purffle.")

    output.parent.mkdir(parents=True, exist_ok=True)
    job = {
        "protocol_version": 1,
        "job_id": uuid.uuid4().hex,
        "asset_name": model.name,
        "asset_base64": base64.b64encode(model_bytes).decode("ascii"),
        "animation": animation,
        "facial_timeline": validated_facial_timeline,
        "duration": float(duration),
        "fps": fps,
        "width": width,
        "height": height,
    }
    request = (json.dumps(job, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")

    try:
        with tempfile.TemporaryDirectory(prefix="purffle-godot-", dir=output.parent) as temp_dir:
            silent_output = Path(temp_dir) / "scene-silent.mp4"
            sock = _connect(host, port, timeout, launch_app)
            with sock:
                sock.settimeout(timeout)
                with sock.makefile("rb") as reader:
                    sock.sendall(request)
                    ready = _read_json_line(reader)
                    if ready.get("type") == "error":
                        raise GodotAndroidRenderError(str(ready.get("message", "Godot rechazó el trabajo.")))
                    if ready.get("type") != "ready":
                        raise GodotAndroidRenderError("Godot no confirmó que el trabajo está preparado.")
                    if ready.get("protocol_version") != 1:
                        raise GodotAndroidRenderError("La versión del protocolo de Godot no coincide.")

                    frames, _ = _run_ffmpeg_frame_encoder(
                        reader, ffmpeg_bin, silent_output, frame_count, fps, timeout
                    )

            if audio is None:
                os.replace(silent_output, output)
            else:
                mux = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-n",
                        "-i",
                        str(silent_output),
                        "-i",
                        str(audio),
                        "-map",
                        "0:v:0",
                        "-map",
                        "1:a:0",
                        "-c:v",
                        "copy",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "192k",
                        "-shortest",
                        "-movflags",
                        "+faststart",
                        str(output),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
                if mux.returncode or not output.is_file() or output.stat().st_size == 0:
                    raise GodotAndroidRenderError(
                        "FFmpeg no pudo unir el audio con el vídeo: " + (mux.stderr or "")[-1200:]
                    )

            _probe_video(ffprobe_bin, output, width, height, audio is not None)
            return GodotAndroidRenderResult(
                output=output,
                frames_rendered=frames,
                fps=fps,
                duration=frames / fps,
                gpu_vendor=str(ready.get("gpu_vendor", "desconocido")),
                gpu_name=str(ready.get("gpu_name", "desconocida")),
                renderer=str(ready.get("renderer", "desconocido")),
                animation=str(ready.get("selected_animation", "")),
            )
    except Exception:
        output.unlink(missing_ok=True)
        raise
