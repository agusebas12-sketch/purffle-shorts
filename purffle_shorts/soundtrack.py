"""Mix original music and timed effects under an already-approved dialogue master.

This path deliberately does not synthesize, trim, stretch or replace dialogue.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .audio import AudioProductionError, validate_audio_manifest


def mix_approved_dialogue(
    dialogue_path: str | Path,
    timing_path: str | Path,
    manifest_path: str | Path,
    output_path: str | Path,
    *,
    ffmpeg: str | None = None,
    ffprobe: str | None = None,
) -> Path:
    """Add music/effects to an approved master while preserving its exact duration."""
    dialogue = Path(dialogue_path).expanduser().resolve()
    timing_file = Path(timing_path).expanduser().resolve()
    manifest = Path(manifest_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    if not dialogue.is_file() or not timing_file.is_file() or not manifest.is_file():
        raise AudioProductionError("Falta el diálogo aprobado, su calendario o el manifiesto.")
    if output.exists():
        raise AudioProductionError(f"Producción protegida: no se sobrescribirá {output}.")
    try:
        timing = json.loads(timing_file.read_text(encoding="utf-8"))
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AudioProductionError(f"No se pudo leer el calendario o manifiesto: {exc}") from exc
    if not isinstance(timing, dict):
        raise AudioProductionError("El calendario de diálogo no es válido.")
    duration = timing.get("duration")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0 < duration <= 900:
        raise AudioProductionError("La duración del calendario aprobado no es válida.")
    prepared = validate_audio_manifest(data, manifest.parent)[0]
    if abs(float(prepared["duration"]) - float(duration)) > 0.15:
        raise AudioProductionError("La duración del manifiesto no coincide con el calendario aprobado.")
    if prepared["music"] is None and not prepared["effects"]:
        raise AudioProductionError("El manifiesto no contiene música ni efectos.")
    binary = ffmpeg or shutil.which("ffmpeg")
    probe = ffprobe or shutil.which("ffprobe")
    if not binary or not probe:
        raise AudioProductionError("FFmpeg y FFprobe son necesarios para mezclar y verificar el audio.")

    measured = subprocess.run(
        [probe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(dialogue)],
        capture_output=True, text=True, check=False,
    )
    try:
        dialogue_duration = float(measured.stdout.strip())
    except (TypeError, ValueError):
        dialogue_duration = 0.0
    if measured.returncode or dialogue_duration <= 0 or abs(dialogue_duration - duration) > 0.15:
        raise AudioProductionError(
            "El master hablado no coincide con el calendario aprobado "
            f"({dialogue_duration:.3f}s frente a {duration:.3f}s)."
        )

    # Preserve the encoded dialogue master duration, including MP3 padding.
    mix_duration = dialogue_duration
    inputs = ["-i", str(dialogue)]
    music_index = None
    if prepared["music"] is not None:
        music_index = 1
        inputs += ["-stream_loop", "-1", "-i", str(prepared["music"])]
    effect_indices = []
    for effect in prepared["effects"]:
        effect_indices.append(1 + (1 if music_index is not None else 0) + len(effect_indices))
        inputs += ["-i", str(effect["file"])]

    filters = [
        "[0:a]aformat=sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS[voice]"
    ]
    final_labels = ["[voice]"]
    if music_index is not None:
        filters.append(
            f"[{music_index}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={prepared['music_volume']},atrim=0:{mix_duration:.6f},"
            "asetpts=PTS-STARTPTS[music]"
        )
        if prepared["music_ducking"]:
            filters.append(
                "[music][voice]sidechaincompress=threshold=0.025:ratio=8:"
                "attack=20:release=450:makeup=1[ducked]"
            )
            final_labels.append("[ducked]")
        else:
            final_labels.append("[music]")

    for index, effect in zip(effect_indices, prepared["effects"]):
        delay = round(effect["at"] * 1000)
        filters.append(
            f"[{index}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"adelay={delay}|{delay},volume={effect['volume']}[fx{index}]"
        )
        final_labels.append(f"[fx{index}]")

    filters.append(
        "".join(final_labels)
        + f"amix=inputs={len(final_labels)}:duration=longest:dropout_transition=0,"
          f"apad,atrim=0:{mix_duration:.6f},"
          "loudnorm=I=-16:TP=-1.5:LRA=11[out]"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        binary, "-n", "-loglevel", "error", *inputs,
        "-filter_complex", ";".join(filters), "-map", "[out]",
        "-c:a", "libmp3lame", "-b:a", "192k", str(output),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode or not output.is_file() or output.stat().st_size == 0:
        raise AudioProductionError("FFmpeg no pudo crear la mezcla: " + result.stderr[-1200:])
    verified = subprocess.run(
        [probe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(output)],
        capture_output=True, text=True, check=False,
    )
    try:
        mixed_duration = float(verified.stdout.strip())
    except (TypeError, ValueError):
        mixed_duration = 0.0
    if verified.returncode or abs(mixed_duration - mix_duration) > 0.08:
        raise AudioProductionError(
            f"La mezcla no conserva la duración del master aprobado ({mixed_duration:.3f}s; "
            f"esperados {mix_duration:.3f}s)."
        )
    return output
