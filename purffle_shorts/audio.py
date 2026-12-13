"""Character dialogue audio production for Purffle series.

Uses the free Edge TTS service only when explicitly invoked. Voice assignments and
all media inputs are local files; no upload or publishing is performed.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


class AudioProductionError(ValueError):
    """Invalid audio manifest or unavailable synthesis/rendering dependency."""


def _safe_asset(root: Path, value: str, label: str, required: bool = True) -> Path | None:
    if not value and not required:
        return None
    candidate = (root / value).resolve()
    if candidate != root.resolve() and root.resolve() not in candidate.parents:
        raise AudioProductionError(f"La ruta de {label} escapa de la carpeta del manifiesto.")
    if not candidate.is_file():
        raise AudioProductionError(f"No existe el archivo de {label}: {candidate}")
    return candidate


def validate_audio_manifest(data: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise AudioProductionError("Se requiere audio-manifest schema_version=1.")
    characters = data.get("characters")
    scenes = data.get("scenes")
    if not isinstance(characters, dict) or not characters:
        raise AudioProductionError("Define characters como mapa character_id → voice.")
    if not isinstance(scenes, list) or not scenes:
        raise AudioProductionError("El manifiesto necesita escenas.")
    for character_id, voice in characters.items():
        if not isinstance(character_id, str) or not character_id.strip():
            raise AudioProductionError("ID de personaje no válido.")
        if not isinstance(voice, str) or not voice.strip() or len(voice) > 100:
            raise AudioProductionError(f"Voz no válida para {character_id}.")
    voice_profiles = data.get("voice_profiles", {})
    if not isinstance(voice_profiles, dict):
        raise AudioProductionError("voice_profiles debe ser un mapa de perfiles por personaje.")
    clean_profiles = {}
    for character_id, profile in voice_profiles.items():
        if character_id not in characters or not isinstance(profile, dict):
            raise AudioProductionError(f"Perfil de voz no válido: {character_id}.")
        rate = profile.get("rate", "+0%")
        pitch = profile.get("pitch", "+0Hz")
        volume = profile.get("volume", "+0%")
        if (not isinstance(rate, str) or len(rate) > 12 or rate[-1:] != "%"
                or not isinstance(pitch, str) or len(pitch) > 12 or not pitch.endswith("Hz")
                or not isinstance(volume, str) or len(volume) > 12 or volume[-1:] != "%"):
            raise AudioProductionError(f"Prosodia no válida para {character_id}.")
        clean_profiles[character_id] = {"rate": rate, "pitch": pitch, "volume": volume}
    prepared = []
    total = 0.0
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise AudioProductionError(f"Escena {index} no válida.")
        duration = scene.get("duration")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0.5 <= duration <= 900:
            raise AudioProductionError(f"Duración no válida en escena {index}.")
        total += float(duration)
        if total > 900:
            raise AudioProductionError("El audio total supera 15 minutos.")
        dialogue = scene.get("dialogue", [])
        if not isinstance(dialogue, list):
            raise AudioProductionError("dialogue debe ser una lista.")
        clean = []
        for line in dialogue:
            if not isinstance(line, dict):
                raise AudioProductionError("Línea de diálogo no válida.")
            character_id, text = line.get("character_id"), line.get("text")
            if character_id not in characters:
                raise AudioProductionError(f"Personaje sin voz asignada: {character_id}")
            if not isinstance(text, str) or not text.strip() or len(text) > 5000:
                raise AudioProductionError("Texto de diálogo vacío o demasiado largo.")
            clean.append({"character_id": character_id, "text": text.strip()})
        prepared.append({"duration": float(duration), "dialogue": clean})
    music = _safe_asset(root, str(data.get("music", "")), "música", required=False)
    effects = []
    for effect in data.get("effects", []):
        if not isinstance(effect, dict):
            raise AudioProductionError("Efecto de sonido no válido.")
        path = _safe_asset(root, str(effect.get("file", "")), "efecto")
        at = effect.get("at", 0)
        volume = effect.get("volume", 0.7)
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not 0 <= at <= total:
            raise AudioProductionError("Instante de efecto fuera de la duración.")
        if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not 0 <= volume <= 2:
            raise AudioProductionError("Volumen de efecto fuera de rango.")
        effects.append({"file": path, "at": float(at), "volume": float(volume)})
    return [{"duration": total, "scenes": prepared, "music": music, "effects": effects,
              "voice_profiles": clean_profiles}]


async def _synthesize_edge(
    text: str, voice: str, destination: Path, *, rate: str = "+0%",
    pitch: str = "+0Hz", volume: str = "+0%",
) -> None:
    try:
        import edge_tts
    except ImportError as exc:
        raise AudioProductionError("Instala edge-tts para generar voces gratuitas.") from exc
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume).save(str(destination))


def _required_scene_duration(
    scene_duration: float,
    clip_durations: list[float],
    *,
    minimum_pause: float = 0.35,
    boundary_pause: float = 0.35,
) -> float:
    """Return the authored duration or the minimum safe duration for full dialogue."""
    if scene_duration <= 0 or minimum_pause < 0 or boundary_pause < 0:
        raise AudioProductionError("Parámetros de duración de escena no válidos.")
    if any(duration <= 0 for duration in clip_durations):
        raise AudioProductionError("Duración de diálogo no válida.")
    required = (
        sum(clip_durations)
        + minimum_pause * max(0, len(clip_durations) - 1)
        + (boundary_pause if clip_durations else 0.0)
    )
    return max(float(scene_duration), required)


def _schedule_scene_offsets(
    scene_duration: float, clip_durations: list[float], *, minimum_pause: float = 0.35,
) -> list[float]:
    """Place complete speech clips sequentially with balanced natural pauses."""
    if not clip_durations:
        return []
    if any(duration <= 0 for duration in clip_durations):
        raise AudioProductionError("Duración de diálogo no válida.")
    pause_slots = len(clip_durations) + 1
    fixed_pauses = minimum_pause * max(0, len(clip_durations) - 1)
    remaining = scene_duration - sum(clip_durations) - fixed_pauses
    if remaining < 0:
        raise AudioProductionError(
            "Los diálogos hablados superan la duración de la escena; "
            "reduce el texto o amplía la escena."
        )
    flexible_pause = remaining / pause_slots
    starts = []
    cursor = flexible_pause
    for index, duration in enumerate(clip_durations):
        starts.append(cursor)
        cursor += duration
        if index < len(clip_durations) - 1:
            cursor += minimum_pause + flexible_pause
    return starts


def render_dialogue_audio(
    manifest_path: str | Path,
    output_path: str | Path,
    *,
    synthesize=_synthesize_edge,
    ffmpeg: str | None = None,
    ffprobe: str | None = None,
    timing_output: str | Path | None = None,
    max_duration: float | None = None,
) -> Path:
    """Synthesize each character line and mix a timed episode soundtrack to MP3."""
    manifest_path = Path(manifest_path).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AudioProductionError(f"No se pudo leer el manifiesto: {exc}") from exc
    prepared = validate_audio_manifest(data, manifest_path.parent)[0]
    binary = ffmpeg or shutil.which("ffmpeg")
    if not binary:
        raise AudioProductionError("FFmpeg no está instalado.")
    probe_binary = ffprobe or shutil.which("ffprobe")
    if any(scene["dialogue"] for scene in prepared["scenes"]) and not probe_binary:
        raise AudioProductionError("FFprobe es necesario para medir la duración real de cada diálogo.")
    work = output_path.parent / (output_path.stem + "-audio-work")
    work.mkdir(parents=True, exist_ok=True)
    clips: list[tuple[Path, float]] = []
    scene_cursor = 0.0
    scene_timing: list[dict[str, float]] = []
    async def create_clips():
        nonlocal scene_cursor
        clip_index = 0
        for scene_index, scene in enumerate(prepared["scenes"]):
            scene_clips: list[tuple[Path, float]] = []
            for line in scene["dialogue"]:
                clip_index += 1
                target = work / f"dialogue-{clip_index:04d}.mp3"
                character_id = line["character_id"]
                voice = data["characters"][character_id]
                profile = prepared["voice_profiles"].get(character_id, {})
                if synthesize is _synthesize_edge:
                    await synthesize(
                        line["text"], voice, target,
                        rate=profile.get("rate", "+0%"),
                        pitch=profile.get("pitch", "+0Hz"),
                        volume=profile.get("volume", "+0%"),
                    )
                else:
                    # Keep custom/test synthesizers compatible with the original 3-argument API.
                    await synthesize(line["text"], voice, target)
                if not target.is_file() or target.stat().st_size == 0:
                    raise AudioProductionError(f"No se generó el diálogo {clip_index}.")
                probe = subprocess.run(
                    [probe_binary, "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", str(target)],
                    capture_output=True, text=True, check=False,
                )
                try:
                    clip_duration = float(probe.stdout.strip())
                except (TypeError, ValueError):
                    clip_duration = 0.0
                if probe.returncode or clip_duration <= 0:
                    raise AudioProductionError(
                        f"No se pudo medir la duración del diálogo {clip_index}."
                    )
                scene_clips.append((target, clip_duration))
            clip_durations = [duration for _, duration in scene_clips]
            actual_duration = _required_scene_duration(
                scene["duration"], clip_durations,
            )
            if max_duration is not None and scene_cursor + actual_duration > max_duration:
                raise AudioProductionError(
                    f"La sincronización necesita {scene_cursor + actual_duration:.2f} s; "
                    f"el límite del episodio es {max_duration:.2f} s."
                )
            offsets = _schedule_scene_offsets(actual_duration, clip_durations)
            clips.extend(
                (path, scene_cursor + offset)
                for (path, _), offset in zip(scene_clips, offsets)
            )
            scene_timing.append({
                "scene_index": float(scene_index),
                "original_duration": float(scene["duration"]),
                "duration": float(actual_duration),
                "start": float(scene_cursor),
            })
            scene_cursor += actual_duration
    asyncio.run(create_clips())
    prepared["duration"] = scene_cursor
    # Keep global effect cues aligned when an earlier scene grows.
    for effect in prepared["effects"]:
        original_at = effect["at"]
        original_cursor = 0.0
        accumulated_extension = 0.0
        for timing in scene_timing:
            original_end = original_cursor + timing["original_duration"]
            if original_at < original_end:
                break
            accumulated_extension += timing["duration"] - timing["original_duration"]
            original_cursor = original_end
        effect["at"] = original_at + accumulated_extension
    if timing_output is not None:
        timing_path = Path(timing_output).expanduser().resolve()
        timing_path.parent.mkdir(parents=True, exist_ok=True)
        timing_path.write_text(
            json.dumps({"duration": scene_cursor, "scenes": scene_timing},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if not clips and prepared["music"] is None and not prepared["effects"]:
        raise AudioProductionError("No hay diálogos, música ni efectos para mezclar.")
    inputs: list[str] = []
    for path, _ in clips:
        inputs += ["-i", str(path)]
    music_index = None
    if prepared["music"]:
        music_index = len(clips)
        inputs += ["-stream_loop", "-1", "-i", str(prepared["music"])]
    effect_indices = []
    for effect in prepared["effects"]:
        effect_indices.append(len(clips) + (1 if music_index is not None else 0) + len(effect_indices))
        inputs += ["-i", str(effect["file"])]
    filters = []
    labels = []
    for index, (_, start) in enumerate(clips):
        delay = round(start * 1000)
        filters.append(f"[{index}:a]adelay={delay}|{delay},volume=1.0[a{index}]")
        labels.append(f"[a{index}]")
    if music_index is not None:
        filters.append(f"[{music_index}:a]volume=0.16,atrim=0:{prepared['duration']},asetpts=PTS-STARTPTS[music]")
        labels.append("[music]")
    for index, effect in zip(effect_indices, prepared["effects"]):
        delay = round(effect["at"] * 1000)
        filters.append(f"[{index}:a]adelay={delay}|{delay},volume={effect['volume']}[fx{index}]")
        labels.append(f"[fx{index}]")
    if not labels:
        raise AudioProductionError("No hay pistas de audio utilizables.")
    filters.append("".join(labels) + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=2,apad,atrim=0:{prepared['duration']},loudnorm=I=-16:TP=-1.5:LRA=11[out]")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [binary, "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filters),
               "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "192k", str(output_path)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode or not output_path.is_file() or output_path.stat().st_size == 0:
        raise AudioProductionError("FFmpeg no pudo mezclar el audio: " + result.stderr[-1000:])
    return output_path
