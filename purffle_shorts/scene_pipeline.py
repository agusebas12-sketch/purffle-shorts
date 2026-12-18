"""Offline end-to-end rendering for in-character dialogue scenes.

The pipeline synthesizes each character line, measures the encoded speech timing,
drives each character's own rigged mouth, renders the scene, and muxes the soundtrack.
It never calls a remote provider or publishes content.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from collections.abc import Callable
from typing import Any

from .audio import AudioProductionError, render_dialogue_audio
from .motion import MotionRenderError, apply_audio_timing, render_motion_manifest


class ScenePipelineError(ValueError):
    """Invalid scene package or failed offline audio/video render."""


def _validate_speaker_rigs(motion: dict[str, Any], timing: dict[str, Any]) -> None:
    """Require one authored rigged mouth per speaking character in every scene."""
    scenes = motion.get("scenes")
    audio_scenes = timing.get("scenes")
    dialogue = timing.get("dialogue")
    if not isinstance(scenes, list) or not isinstance(audio_scenes, list) or not isinstance(dialogue, list):
        raise ScenePipelineError("Los manifiestos deben contener escenas y diálogo temporizado.")
    if len(scenes) != len(audio_scenes):
        raise ScenePipelineError("El manifiesto visual y el audio deben tener el mismo número de escenas.")
    for scene_index, scene in enumerate(scenes):
        expected = {
            line.get("character_id")
            for line in dialogue
            if isinstance(line, dict) and line.get("scene_index") == scene_index
        }
        if not expected:
            continue
        layers = scene.get("layers", [])
        if not isinstance(layers, list):
            raise ScenePipelineError(f"Las capas de la escena {scene_index + 1} no son válidas.")
        mouths: dict[str, int] = {}
        for layer in layers:
            if not isinstance(layer, dict):
                continue
            speaker = layer.get("lip_sync_speaker")
            if speaker and layer.get("lip_sync_node"):
                mouths[speaker] = mouths.get(speaker, 0) + 1
        for speaker in sorted(expected):
            count = mouths.get(speaker, 0)
            if count != 1:
                raise ScenePipelineError(
                    f"El personaje {speaker} habla en la escena {scene_index + 1}, "
                    f"pero necesita exactamente un rig con lip_sync_node y lip_sync_speaker "
                    f"(encontrados: {count})."
                )


def render_narrative_scene(
    audio_manifest_path: str | Path,
    motion_manifest_path: str | Path,
    output_path: str | Path,
    *,
    synthesize: Callable | None = None,
    ffmpeg: str | None = None,
    ffprobe: str | None = None,
) -> Path:
    """Create one final MP4 with measured character dialogue and per-speaker lip sync.

    Qwen3-TTS local is used in production. The optional synthesize callback exists
    solely for deterministic offline tests and is never selected as a fallback.
    """
    audio_manifest = Path(audio_manifest_path).expanduser().resolve()
    motion_manifest = Path(motion_manifest_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    if output.suffix.lower() != ".mp4":
        raise ScenePipelineError("El vídeo final debe usar extensión .mp4.")
    if output.exists() or output.is_symlink():
        raise ScenePipelineError(f"El vídeo final ya existe y no se sobrescribirá: {output}")
    if not audio_manifest.is_file() or not motion_manifest.is_file():
        raise ScenePipelineError("No se encuentran los manifiestos de audio y movimiento.")
    binary = ffmpeg or shutil.which("ffmpeg")
    probe_binary = ffprobe or shutil.which("ffprobe")
    if not binary or not probe_binary:
        raise ScenePipelineError("FFmpeg y FFprobe deben estar instalados localmente.")
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        motion_data = json.loads(motion_manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ScenePipelineError(f"No se pudo leer el manifiesto visual: {exc}") from exc

    try:
        with tempfile.TemporaryDirectory(prefix="purffle-scene-", dir=output.parent) as temp:
            work = Path(temp)
            audio_path = work / "dialogue.mp3"
            timing_path = work / "audio-timing.json"
            silent_video = work / "scene-silent.mp4"

            render_dialogue_audio(
                audio_manifest, audio_path, synthesize=synthesize,
                ffmpeg=binary, ffprobe=probe_binary, timing_output=timing_path,
            )
            timing_data = json.loads(timing_path.read_text(encoding="utf-8"))
            _validate_speaker_rigs(motion_data, timing_data)
            # Validate timing before spending time rendering frames.
            apply_audio_timing(motion_data, timing_data)
            render_motion_manifest(
                motion_manifest, silent_video, audio_timing_path=timing_path,
            )

            mux = subprocess.run(
                [
                    binary, "-n", "-loglevel", "error",
                    "-i", str(silent_video), "-i", str(audio_path),
                    "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", str(output),
                ],
                capture_output=True, text=True, check=False, timeout=180,
            )
            if mux.returncode or not output.is_file() or output.stat().st_size == 0:
                raise ScenePipelineError(
                    "No se pudo unir el vídeo con las voces de los personajes: "
                    + (mux.stderr or "FFmpeg no generó el archivo final.")[-1200:]
                )

            probe = subprocess.run(
                [
                    probe_binary, "-v", "error", "-show_entries", "stream=codec_type",
                    "-of", "json", str(output),
                ],
                capture_output=True, text=True, check=False, timeout=30,
            )
            try:
                stream_types = {
                    stream.get("codec_type")
                    for stream in json.loads(probe.stdout).get("streams", [])
                }
            except (TypeError, ValueError, json.JSONDecodeError):
                stream_types = set()
            if probe.returncode or not {"video", "audio"}.issubset(stream_types):
                raise ScenePipelineError(
                    "El MP4 final no contiene simultáneamente una pista de vídeo y otra de audio."
                )
    except (AudioProductionError, MotionRenderError) as exc:
        output.unlink(missing_ok=True)
        raise ScenePipelineError(str(exc)) from exc
    except Exception:
        output.unlink(missing_ok=True)
        raise
    return output
