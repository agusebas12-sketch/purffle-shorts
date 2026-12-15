"""End-to-end, local-first production for original animated series episodes.

This module connects approved artwork manifests, 2D character-layer animation,
character dialogue voices and FFmpeg muxing. It never uploads or publishes.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .voice_registry import apply_voice_registry, find_voice_registry, load_voice_registry


class SeriesProductionError(ValueError):
    """Invalid or incomplete episode production package."""


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SeriesProductionError(f"No se pudo leer {label}: {exc}") from exc
    if not isinstance(value, dict):
        raise SeriesProductionError(f"{label} debe contener un objeto JSON.")
    return value


def build_audio_manifest(
    audio_plan_path: str | Path,
    motion_manifest_path: str | Path,
    output_path: str | Path,
    *,
    default_voice: str = "es-MX-DaliaNeural",
    alternate_voice: str = "es-MX-JorgeNeural",
) -> Path:
    """Convert the production-pack audio plan into the executable audio schema."""
    audio_plan_path = Path(audio_plan_path).expanduser().resolve()
    motion_manifest_path = Path(motion_manifest_path).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    plan = _read_json(audio_plan_path, "audio-plan.json")
    registry_path = find_voice_registry(audio_plan_path)
    if registry_path is not None:
        plan = apply_voice_registry(plan, load_voice_registry(registry_path))
    motion = _read_json(motion_manifest_path, "motion-manifest.json")
    voice_rows = plan.get("voices")
    scene_rows = plan.get("scene_cues")
    motion_scenes = motion.get("scenes")
    if not isinstance(voice_rows, list) or not voice_rows:
        raise SeriesProductionError("audio-plan.json no contiene personajes para asignar voces.")
    if not isinstance(scene_rows, list) or not isinstance(motion_scenes, list) or not motion_scenes:
        raise SeriesProductionError("Faltan escenas en el plan de audio o en el manifiesto de movimiento.")
    if not default_voice.strip() or not alternate_voice.strip():
        raise SeriesProductionError("Los nombres de las voces no pueden estar vacíos.")

    characters: dict[str, str] = {}
    voice_configs: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(voice_rows):
        if not isinstance(row, dict):
            raise SeriesProductionError("Entrada de voz de personaje no válida.")
        character_id = row.get("character_id")
        if not isinstance(character_id, str) or not character_id.strip() or character_id in characters:
            raise SeriesProductionError("ID de personaje ausente o duplicado en el plan de audio.")
        # An explicit voice assignment wins; otherwise alternate the two free Spanish voices.
        assigned = row.get("voice")
        characters[character_id] = assigned.strip() if isinstance(assigned, str) and assigned.strip() else (
            default_voice if index % 2 == 0 else alternate_voice
        )
        identity = row.get("voice_identity")
        if isinstance(identity, dict):
            voice_configs[character_id] = dict(identity)

    cues_by_number: dict[int, dict[str, Any]] = {}
    for cue in scene_rows:
        if (
            not isinstance(cue, dict)
            or isinstance(cue.get("scene_number"), bool)
            or not isinstance(cue.get("scene_number"), int)
            or cue["scene_number"] < 1
        ):
            raise SeriesProductionError("Referencia de escena no válida en el plan de audio.")
        number = cue["scene_number"]
        if number in cues_by_number:
            raise SeriesProductionError(f"Escena de audio duplicada: {number}.")
        cues_by_number[number] = cue

    scenes = []
    seen_numbers = set()
    dialogue_count = 0
    for scene in motion_scenes:
        if (
            not isinstance(scene, dict)
            or isinstance(scene.get("scene_number"), bool)
            or not isinstance(scene.get("scene_number"), int)
            or scene["scene_number"] < 1
        ):
            raise SeriesProductionError("Cada escena del manifiesto de movimiento necesita scene_number.")
        number = scene["scene_number"]
        if number in seen_numbers:
            raise SeriesProductionError(f"Escena de movimiento duplicada: {number}.")
        seen_numbers.add(number)
        duration = scene.get("duration")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise SeriesProductionError(f"Duración no válida en escena {number}.")
        cue = cues_by_number.get(number, {})
        dialogue = cue.get("dialogue", [])
        if not isinstance(dialogue, list):
            raise SeriesProductionError(f"Diálogo no válido en escena {number}.")
        clean_dialogue = []
        for line in dialogue:
            if not isinstance(line, dict):
                raise SeriesProductionError(f"Línea de diálogo no válida en escena {number}.")
            character_id, text = line.get("character_id"), line.get("text")
            if character_id not in characters:
                raise SeriesProductionError(f"Personaje sin voz asignada: {character_id}.")
            if not isinstance(text, str) or not text.strip():
                raise SeriesProductionError(f"Texto vacío en el diálogo de la escena {number}.")
            clean_dialogue.append({"character_id": character_id, "text": text.strip()})
            dialogue_count += 1
        scenes.append({"duration": float(duration), "dialogue": clean_dialogue})

    orphaned_cues = sorted(set(cues_by_number) - seen_numbers)
    if orphaned_cues:
        numbers = ", ".join(str(number) for number in orphaned_cues)
        raise SeriesProductionError(
            f"El plan de audio contiene escenas que no existen en motion-manifest.json: {numbers}."
        )

    if not scenes or not dialogue_count:
        raise SeriesProductionError("No hay diálogos. Añade diálogo al episodio antes de generar sus voces.")
    voice_profiles: dict[str, dict[str, str]] = {}
    for row in voice_rows:
        character_id = row["character_id"]
        profile = row.get("prosody")
        if profile is not None:
            if not isinstance(profile, dict):
                raise SeriesProductionError(f"Prosodia no válida para {character_id}.")
            voice_profiles[character_id] = {
                key: str(profile[key]) for key in ("rate", "pitch", "volume") if key in profile
            }
    manifest = {"schema_version": 1, "characters": characters, "scenes": scenes}
    if voice_configs:
        manifest["voice_configs"] = voice_configs
        if any(config.get("engine") == "chatterbox" for config in voice_configs.values()) and registry_path:
            manifest["voice_reference_root"] = str(registry_path.parent.resolve())
    if voice_profiles:
        manifest["voice_profiles"] = voice_profiles
    # Optional local soundtrack assets pass through to audio.py, which validates
    # their paths, timing and volumes before any rendering starts.
    if "music" in plan:
        manifest["music"] = plan["music"]
    if "effects" in plan:
        manifest["effects"] = plan["effects"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output_path


def _validate_rendered_episode(info: dict[str, Any], expected_duration: float) -> None:
    """Reject an MP4 unless it is a complete vertical episode with synced audio."""
    if not isinstance(info, dict):
        raise SeriesProductionError("FFprobe no devolvió información válida del episodio.")
    if not info.get("has_video") or not info.get("has_audio"):
        raise SeriesProductionError("El MP4 final debe contener pistas de vídeo y audio.")
    if info.get("width") != 720 or info.get("height") != 1280:
        raise SeriesProductionError("El MP4 final no tiene la resolución vertical esperada de 720x1280.")
    try:
        duration = float(info.get("duration", 0))
        video_duration = float(info.get("video_duration", 0))
        audio_duration = float(info.get("audio_duration", 0))
        expected = float(expected_duration)
    except (TypeError, ValueError):
        raise SeriesProductionError("No se pudo verificar la duración de las pistas del MP4 final.") from None
    if (not all(math.isfinite(value) for value in (duration, video_duration, audio_duration, expected))
            or not 30 <= duration <= 60 or not 30 <= expected <= 60):
        raise SeriesProductionError("La duración del episodio debe estar entre 30 y 60 segundos.")
    for label, stream_duration in (("vídeo", video_duration), ("audio", audio_duration)):
        if not 30 <= stream_duration <= 60 or abs(stream_duration - expected) > 1.5:
            raise SeriesProductionError(
                f"La pista de {label} ({stream_duration:.2f}s) no coincide con el calendario "
                f"del episodio ({expected:.2f}s)."
            )
    if abs(duration - expected) > 1.5:
        raise SeriesProductionError(
            f"El MP4 final ({duration:.2f}s) no coincide con el calendario de audio ({expected:.2f}s)."
        )


def _apply_dialogue_facial_states(motion_data: dict[str, Any], timing: dict[str, Any]) -> None:
    """Drive authored talk/neutral sprite variants from measured dialogue timings."""
    scenes = motion_data.get("scenes")
    timed_scenes = timing.get("scenes")
    dialogue_rows = timing.get("dialogue", [])
    if not isinstance(scenes, list) or not isinstance(timed_scenes, list):
        raise SeriesProductionError("El calendario de diálogo no contiene escenas válidas.")
    if len(scenes) != len(timed_scenes) or not isinstance(dialogue_rows, list):
        raise SeriesProductionError("El calendario de diálogo no coincide con las escenas animadas.")

    by_scene: dict[int, list[dict[str, Any]]] = {}
    for row in dialogue_rows:
        if not isinstance(row, dict):
            raise SeriesProductionError("Entrada de sincronización de diálogo no válida.")
        index = row.get("scene_index")
        character_id = row.get("character_id")
        start, end = row.get("start"), row.get("end")
        if (isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(scenes)
                or not isinstance(character_id, str) or not character_id.strip()
                or isinstance(start, bool) or not isinstance(start, (int, float))
                or isinstance(end, bool) or not isinstance(end, (int, float))
                or not 0 <= start < end):
            raise SeriesProductionError("Tiempo o personaje no válido en el calendario de diálogo.")
        by_scene.setdefault(index, []).append(row)

    for scene_index, (scene, timed_scene) in enumerate(zip(scenes, timed_scenes)):
        if not isinstance(scene, dict) or not isinstance(timed_scene, dict):
            raise SeriesProductionError("Escena o tiempo de escena no válido.")
        scene_start = timed_scene.get("start")
        scene_duration = timed_scene.get("duration")
        if (isinstance(scene_start, bool) or not isinstance(scene_start, (int, float))
                or isinstance(scene_duration, bool) or not isinstance(scene_duration, (int, float))
                or scene_duration <= 0):
            raise SeriesProductionError("Duración o inicio de escena no válido en el calendario.")
        for layer in scene.get("layers", []):
            if not isinstance(layer, dict) or layer.get("state_keyframes"):
                continue  # Preserve deliberately authored facial animation.
            character_id = layer.get("character_id")
            variants = layer.get("variants", {})
            if not isinstance(character_id, str) or not isinstance(variants, dict) or "talk" not in variants:
                continue
            resting_state = "neutral" if "neutral" in variants else "idle" if "idle" in variants else None
            if resting_state is None:
                continue
            animation_duration = scene.get("animation_duration", scene_duration)
            if (isinstance(animation_duration, bool)
                    or not isinstance(animation_duration, (int, float))
                    or animation_duration <= 0):
                raise SeriesProductionError("Duración de animación no válida en escena.")
            events: dict[float, tuple[int, str]] = {0.0: (0, resting_state)}
            # Add a trailing hold only when the animation itself reaches the
            # measured audio scene end. If audio padding extends the scene,
            # retain the real dialogue-end transition instead of stretching it.
            if abs(float(animation_duration) - float(scene_duration)) <= 1e-6:
                events[1.0] = (3, resting_state)
            scene_end = float(scene_start) + float(scene_duration)
            for row in by_scene.get(scene_index, []):
                if row["character_id"] != character_id:
                    continue
                row_start = float(row["start"])
                row_end = float(row["end"])
                if row_start < float(scene_start) or row_end > scene_end:
                    raise SeriesProductionError("El diálogo queda fuera de los límites de su escena.")
                start = row_start
                end = row_end
                if end <= start:
                    continue
                start_at = min(1.0, max(0.0, (start - float(scene_start)) / float(scene_duration)))
                end_at = min(1.0, max(0.0, (end - float(scene_start)) / float(scene_duration)))
                events[start_at] = (2, "talk")
                events[end_at] = (1, resting_state)
            ordered = [
                {"at": at, "state": events[at][1]}
                for at in sorted(events)
            ]
            layer["state_keyframes"] = ordered


def produce_episode(
    production_dir: str | Path,
    output_path: str | Path,
    *,
    format: str = "short",
    workflow: str | None = None,
    cloudflare: bool = False,
    server: str = "http://127.0.0.1:8188",
    positive_node: str = "6",
    negative_node: str = "7",
    timeout: int = 900,
    allow_remote: bool = False,
    default_voice: str = "es-MX-DaliaNeural",
    alternate_voice: str = "es-MX-JorgeNeural",
    audio_file: str | Path | None = None,
    timing_file: str | Path | None = None,
) -> Path:
    """Animate and mux an episode, optionally reusing an approved soundtrack and timing file."""
    if format != "short":
        raise SeriesProductionError("Purffle solo produce capítulos cortos verticales (9:16).")
    root = Path(production_dir).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    required = {
        "assets": root / "asset-manifest.json",
        "motion": root / "motion-manifest.json",
        "audio": root / "audio-plan.json",
    }
    missing = [str(path) for path in required.values() if not path.is_file()]
    if missing:
        raise SeriesProductionError("Faltan archivos del paquete de producción:\n" + "\n".join(missing))

    if (audio_file is None) != (timing_file is None):
        raise SeriesProductionError("Para reutilizar audio aprobado debes indicar juntos --audio-file y --timing-file.")
    approved_audio = Path(audio_file).expanduser().resolve() if audio_file is not None else None
    approved_timing = Path(timing_file).expanduser().resolve() if timing_file is not None else None
    if approved_audio is not None:
        if not approved_audio.is_file() or approved_audio.stat().st_size == 0:
            raise SeriesProductionError(f"El audio aprobado no existe o está vacío: {approved_audio}")
        if approved_timing is None or not approved_timing.is_file():
            raise SeriesProductionError(f"Falta el calendario de audio aprobado: {approved_timing}")
        if output_path in {approved_audio, approved_timing}:
            raise SeriesProductionError("La salida MP4 no puede sobrescribir el audio ni su calendario.")
        approved_timing_data = _read_json(approved_timing, "audio timing manifest")
        try:
            approved_duration = float(approved_timing_data.get("duration", 0))
        except (TypeError, ValueError):
            approved_duration = 0.0
        if not math.isfinite(approved_duration) or not 30.0 <= approved_duration <= 60.0:
            raise SeriesProductionError("El calendario del audio aprobado debe durar entre 30 y 60 segundos.")

    motion_data = _read_json(required["motion"], "motion-manifest.json")
    planned_scenes = motion_data.get("scenes")
    if not isinstance(planned_scenes, list) or not planned_scenes:
        raise SeriesProductionError("motion-manifest.json no contiene escenas para renderizar.")
    try:
        planned_duration = sum(float(scene["duration"]) for scene in planned_scenes)
    except (KeyError, TypeError, ValueError):
        raise SeriesProductionError("El manifiesto de movimiento contiene duraciones de escena no válidas.") from None
    if not math.isfinite(planned_duration) or not 30.0 <= planned_duration <= 60.0:
        raise SeriesProductionError(
            f"La duración planificada del episodio es {planned_duration:g}s; debe estar entre 30 y 60 segundos."
        )

    if cloudflare:
        from .visuals import generate_cloudflare_visual_assets
        generated = generate_cloudflare_visual_assets(required["assets"])
    elif workflow:
        from .visuals import generate_visual_assets
        generated = generate_visual_assets(
            required["assets"], workflow, server=server, positive_node=positive_node,
            negative_node=negative_node, timeout=timeout, allow_remote=allow_remote,
        )
        if not generated:
            raise SeriesProductionError("ComfyUI no generó ningún recurso visual.")

    # Fail early with an actionable message instead of reaching the renderer with a
    # production-pack template that contains prompts but no actual artwork.
    references: list[str] = []
    scenes = motion_data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise SeriesProductionError("motion-manifest.json no contiene escenas para renderizar.")
    for index, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise SeriesProductionError(f"Escena de movimiento {index} no válida.")
        background = scene.get("background")
        if isinstance(background, str) and background.strip():
            references.append(background)
        layers = scene.get("layers", [])
        if not isinstance(layers, list):
            raise SeriesProductionError(f"Capas no válidas en escena {index}.")
        for layer in layers:
            if not isinstance(layer, dict):
                raise SeriesProductionError(f"Capa no válida en escena {index}.")
            sprite = layer.get("sprite")
            if isinstance(sprite, str) and sprite.strip():
                references.append(sprite)
            variants = layer.get("variants", {})
            if not isinstance(variants, dict):
                raise SeriesProductionError(f"Variantes no válidas en escena {index}.")
            for state, relative in variants.items():
                if not isinstance(state, str) or not state.strip() or not isinstance(relative, str) or not relative.strip():
                    raise SeriesProductionError(f"Variante facial no válida en escena {index}.")
                references.append(relative)
    missing_art: list[str] = []
    for relative in dict.fromkeys(references):
        asset_path = (root / relative).resolve()
        if root not in asset_path.parents or not asset_path.is_file():
            missing_art.append(relative)
    if missing_art:
        sample = ", ".join(missing_art[:5])
        extra = f" y {len(missing_art) - 5} más" if len(missing_art) > 5 else ""
        if workflow:
            hint = "ComfyUI no generó todos los archivos referenciados; revisa el workflow y los nodos de salida."
        else:
            hint = "Genera los recursos con 'series visuals --manifest asset-manifest.json --workflow workflow-api.json' o pásale --workflow a 'series produce'."
        raise SeriesProductionError(
            f"Faltan {len(missing_art)} imágenes necesarias para animar el episodio: {sample}{extra}. {hint}"
        )
    motion_data["width"], motion_data["height"] = 720, 1280
    motion_data.setdefault("fps", 24)
    render_manifest = root / f".motion-render-{format}.json"
    generated_audio = approved_audio is None
    audio_manifest = None
    timing_manifest = None
    if generated_audio:
        audio_manifest = build_audio_manifest(
            required["audio"], required["motion"], root / f".audio-render-{format}.json",
            default_voice=default_voice, alternate_voice=alternate_voice,
        )
        timing_manifest = root / f".audio-timing-{format}.json"
    from .motion import render_motion_manifest

    work = root / "renders"
    work.mkdir(parents=True, exist_ok=True)
    silent_video = work / f".{output_path.stem}-{format}-silent.mp4"
    soundtrack = approved_audio or work / f".{output_path.stem}-{format}-audio.mp3"
    temporary_paths = [silent_video, render_manifest]
    if generated_audio:
        temporary_paths.extend([soundtrack, audio_manifest, timing_manifest])
    try:
        if generated_audio:
            from .audio import render_dialogue_audio
            # Synthesize and measure dialogue first; the resulting shared timeline
            # becomes authoritative for both animation and soundtrack rendering.
            render_dialogue_audio(
                audio_manifest, soundtrack, timing_output=timing_manifest, max_duration=60.0,
            )
            timing = _read_json(timing_manifest, "audio timing manifest")
        else:
            # Approved audio and its measured timeline are inputs: never rewrite or delete them.
            timing = approved_timing_data
        timed_scenes = timing.get("scenes")
        if not isinstance(timed_scenes, list) or len(timed_scenes) != len(motion_data.get("scenes", [])):
            raise SeriesProductionError("El calendario de audio no coincide con las escenas animadas.")
        for scene, timing_row in zip(motion_data["scenes"], timed_scenes):
            original_duration = float(scene["duration"])
            scene["animation_duration"] = original_duration
            scene["duration"] = float(timing_row["duration"])
        _apply_dialogue_facial_states(motion_data, timing)
        if float(timing["duration"]) > 60.0:
            raise SeriesProductionError("La sincronización supera el límite de 60 segundos del episodio.")
        render_manifest.write_text(
            json.dumps(motion_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        render_motion_manifest(render_manifest, silent_video)
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise SeriesProductionError("FFmpeg no está instalado; no se puede combinar vídeo y audio.")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(silent_video), "-i", str(soundtrack),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-shortest", "-movflags", "+faststart", str(output_path)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode or not output_path.is_file() or output_path.stat().st_size == 0:
            raise SeriesProductionError("FFmpeg no pudo combinar el episodio: " + result.stderr[-1200:])
        from . import ffmpeg as media_ffmpeg
        try:
            media_info = media_ffmpeg.probe(output_path)
        except Exception as exc:
            raise SeriesProductionError(f"No se pudo verificar el MP4 final con FFprobe: {exc}") from exc
        _validate_rendered_episode(media_info, float(timing["duration"]))
    finally:
        for temporary in temporary_paths:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return output_path
