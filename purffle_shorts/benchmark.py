"""Run a deterministic, local-only audiovisual benchmark and record measured output.

The sample is intentionally synthetic: it measures renderer/export behavior, not
art direction, acting quality, device thermals, or production readiness.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path
from statistics import fmean

from PIL import Image, ImageChops, ImageStat

from . import ffmpeg
from .animation_demo import build_demo_package


def _probe_video(path: Path) -> dict:
    executable = ffmpeg.ffprobe_bin()
    if not executable:
        raise RuntimeError("El benchmark necesita ffprobe; instala FFmpeg/FFprobe localmente.")
    result = subprocess.run(
        [
            executable, "-v", "error", "-count_frames", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,avg_frame_rate,nb_read_frames,duration",
            "-show_entries", "format=duration,size", "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        raise RuntimeError(f"ffprobe no pudo validar el vídeo: {result.stderr[-1200:]}")
    try:
        data = json.loads(result.stdout)
        stream = data["streams"][0]
        fps = float(Fraction(stream["avg_frame_rate"]))
        duration = float(data["format"]["duration"])
        frames = int(stream["nb_read_frames"])
        size = int(data["format"]["size"])
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise RuntimeError(f"ffprobe devolvió metadatos incompletos: {exc}") from exc
    return {
        "codec": stream.get("codec_name"),
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": fps,
        "duration_seconds": duration,
        "frame_count": frames,
        "file_size_bytes": size,
    }


def _sample_motion(video: Path, directory: Path, duration: float, fps: int) -> dict:
    timestamps = [0.0, duration / 2, max(0.0, duration - 1 / fps)]
    frames = []
    for index, timestamp in enumerate(timestamps):
        sample = directory / f"sample-{index}.png"
        ffmpeg.run(
            ["-ss", f"{timestamp:.6f}", "-i", str(video), "-frames:v", "1", str(sample)],
            label=f"benchmark frame {index}",
        )
        if not sample.is_file():
            raise RuntimeError(f"No se pudo extraer el fotograma de control {index}.")
        with Image.open(sample) as image:
            frames.append(image.convert("RGB").copy())
    differences = []
    for first, second in zip(frames, frames[1:]):
        if first.size != second.size:
            raise RuntimeError("Los fotogramas de control tienen dimensiones distintas.")
        differences.append(fmean(ImageStat.Stat(ImageChops.difference(first, second)).mean))
    if not any(value > 0 for value in differences):
        raise RuntimeError("El vídeo de benchmark no presenta cambios visibles entre fotogramas.")
    return {
        "sample_timestamps_seconds": timestamps,
        "mean_absolute_pixel_difference": differences,
        "motion_detected": True,
    }


def run_benchmark(
    output_dir: str | Path,
    *,
    width: int = 360,
    height: int = 640,
    fps: int = 12,
    duration: float = 3.0,
) -> dict:
    """Render a fresh synthetic portrait sample and write a reproducible metrics report."""
    if isinstance(width, bool) or not isinstance(width, int) or not 160 <= width <= 1920:
        raise ValueError("width debe estar entre 160 y 1920.")
    if isinstance(height, bool) or not isinstance(height, int) or not 160 <= height <= 1920:
        raise ValueError("height debe estar entre 160 y 1920.")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 12 <= fps <= 30:
        raise ValueError("fps debe estar entre 12 y 30.")
    if width % 2 or height % 2:
        raise ValueError("width y height deben ser pares para H.264 y yuv420p.")
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not 0.5 <= duration <= 30:
        raise ValueError("duration debe estar entre 0.5 y 30 segundos.")

    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    report_path = root / "benchmark-report.json"
    if report_path.exists() or report_path.is_symlink():
        raise FileExistsError(f"El informe ya existe y no se sobrescribirá: {report_path}")

    started = time.perf_counter()
    package = build_demo_package(
        root, render=True, width=width, height=height, fps=fps, duration=float(duration),
    )
    video = package / "preview.mp4"
    if not video.is_file() or video.stat().st_size <= 0:
        raise RuntimeError("El render no produjo un MP4 válido.")
    end_to_end_wall_seconds = time.perf_counter() - started
    metadata = _probe_video(video)
    expected_frames = round(float(duration) * fps)
    if metadata["codec"] != "h264":
        raise RuntimeError(f"Se esperaba H.264 y se obtuvo {metadata['codec']!r}.")
    if (metadata["width"], metadata["height"]) != (width, height):
        raise RuntimeError("La resolución del MP4 no coincide con la solicitada.")
    if abs(metadata["fps"] - fps) > 0.01:
        raise RuntimeError("Los FPS del MP4 no coinciden con los solicitados.")
    if abs(metadata["duration_seconds"] - float(duration)) > 1 / fps:
        raise RuntimeError("La duración del MP4 se desvía más de un fotograma.")
    if abs(metadata["frame_count"] - expected_frames) > 1:
        raise RuntimeError("El número de fotogramas del MP4 no coincide con la duración/FPS.")

    with tempfile.TemporaryDirectory(prefix="purffle-benchmark-") as temp_dir:
        motion = _sample_motion(video, Path(temp_dir), float(duration), fps)

    digest = hashlib.sha256(video.read_bytes()).hexdigest()
    report = {
        "schema_version": 1,
        "benchmark": "synthetic_2d_rig_portrait",
        "scope": "renderer_and_mp4_export_only_not_art_or_acting_quality",
        "execution": "local_offline",
        "ffmpeg_version": ffmpeg.version(),
        "requested": {
            "width": width, "height": height, "fps": fps, "duration_seconds": float(duration),
        },
        "measured": {
            **metadata,
            "end_to_end_wall_seconds": round(end_to_end_wall_seconds, 4),
            "sha256": digest,
            "video_path": str(video),
        },
        "motion_check": motion,
        "resource_observations": {
            "peak_memory_mb": None,
            "thermal": "not_measured",
            "note": "La medición de memoria pico y temperatura requiere instrumentación específica del dispositivo.",
        },
        "human_review_required": True,
        "publication_enabled": False,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
