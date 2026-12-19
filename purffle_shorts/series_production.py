"""End-to-end, local-first production for original animated series episodes.

This module connects approved artwork manifests, 2D character-layer animation,
character dialogue voices and FFmpeg muxing. It never uploads or publishes.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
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


def validate_visual_approvals(asset_manifest_path: str | Path, production_root: str | Path) -> None:
    """Require approval and intact hashes for every Local Dream asset before rendering."""
    root = Path(production_root).expanduser().resolve()
    data = _read_json(Path(asset_manifest_path).expanduser().resolve(), "asset-manifest.json")
    pending: list[str] = []
    for group in ("characters", "scenes"):
        entries = data.get(group, [])
        if not isinstance(entries, list):
            raise SeriesProductionError(f"{group} debe ser una lista en asset-manifest.json.")
        for item in entries:
            if not isinstance(item, dict) or item.get("provenance") != "generated_with_localdream_android":
                continue
            asset_id = str(item.get("asset_id", item.get("suggested_path", "unknown")))
            if item.get("approval_status") != "approved":
                pending.append(asset_id)
                continue
            relative = item.get("generated_path")
            if not isinstance(relative, str) or not relative.strip():
                raise SeriesProductionError(f"El recurso Local Dream {asset_id} no tiene generated_path.")
            path = (root / relative).resolve()
            if root not in path.parents or not path.is_file():
                raise SeriesProductionError(f"El archivo aprobado de {asset_id} falta o sale del paquete.")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != item.get("sha256"):
                raise SeriesProductionError(
                    f"El archivo aprobado de {asset_id} cambió desde su revisión; vuelve a revisarlo."
                )
    if pending:
        raise SeriesProductionError(
            "Hay recursos Local Dream pendientes de revisión y aprobación explícita: "
            + ", ".join(pending[:8])
            + ". Revisa los PNG y ejecuta 'series visuals --manifest asset-manifest.json "
            "--approve-asset-id <asset_id>' antes de renderizar."
        )


def build_audio_manifest(
    audio_plan_path: str | Path,
    motion_manifest_path: str | Path,
    output_path: str | Path,
) -> Path:
    """Convert the production-pack audio plan using only the approved Qwen3 registry."""
    audio_plan_path = Path(audio_plan_path).expanduser().resolve()
    motion_manifest_path = Path(motion_manifest_path).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    plan = _read_json(audio_plan_path, "audio-plan.json")
    registry_path = find_voice_registry(audio_plan_path)
    if registry_path is None:
        raise SeriesProductionError(
            "Falta qwen3-voice-registry.json de la serie. "
            "No se asignarán voces Edge/Chatterbox ni valores predeterminados."
        )
    try:
        plan = apply_voice_registry(plan, load_voice_registry(registry_path))
    except ValueError as exc:
        raise SeriesProductionError(f"Registro Qwen3 de voces no válido: {exc}") from exc
    motion = _read_json(motion_manifest_path, "motion-manifest.json")
    voice_rows = plan.get("voices")
    scene_rows = plan.get("scene_cues")
    motion_scenes = motion.get("scenes")
    if not isinstance(voice_rows, list) or not voice_rows:
        raise SeriesProductionError("audio-plan.json no contiene personajes para asignar voces.")
    if not isinstance(scene_rows, list) or not isinstance(motion_scenes, list) or not motion_scenes:
        raise SeriesProductionError("Faltan escenas en el plan de audio o en el manifiesto de movimiento.")

    characters: dict[str, str] = {}
    voice_configs: dict[str, dict[str, Any]] = {}
    for row in voice_rows:
        if not isinstance(row, dict):
            raise SeriesProductionError("Entrada de voz de personaje no válida.")
        character_id = row.get("character_id")
        if not isinstance(character_id, str) or not character_id.strip() or character_id in characters:
            raise SeriesProductionError("ID de personaje ausente o duplicado en el plan de audio.")
        assigned = row.get("voice")
        identity = row.get("voice_identity")
        if not isinstance(assigned, str) or not assigned.strip() or not isinstance(identity, dict):
            raise SeriesProductionError(
                f"Falta una identidad Qwen3 aprobada para {character_id}; "
                "no se asignarán voces predeterminadas."
            )
        if identity.get("engine") != "qwen3_tts_cpp":
            raise SeriesProductionError(f"Motor no permitido para {character_id}: solo Qwen3-TTS local.")
        characters[character_id] = assigned.strip()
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
        if registry_path:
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
    localdream: bool = False,
    localdream_server: str = "http://127.0.0.1:8081",
    localdream_width: int = 384,
    localdream_height: int = 672,
    localdream_steps: int = 20,
    localdream_cfg: float = 7.0,
    localdream_scheduler: str = "dpm_karras",
    localdream_opencl: bool = False,
    server: str = "http://127.0.0.1:8188",
    positive_node: str = "6",
    negative_node: str = "7",
    timeout: int = 900,
    allow_remote: bool = False,
) -> Path:
    """Generate (optionally), animate, voice and mux one episode without publishing."""
    if format != "short":
        raise SeriesProductionError("Purffle solo produce capítulos cortos verticales (9:16).")
    root = Path(production_dir).expanduser().resolve()
    requested_output = Path(output_path).expanduser()
    # Resolve the parent but preserve the leaf so a dangling symlink is still
    # detected as an existing destination rather than followed on creation.
    output_path = requested_output.parent.resolve() / requested_output.name
    if output_path.exists() or output_path.is_symlink():
        raise SeriesProductionError(
            f"El vídeo de salida ya existe y no se sobrescribirá: {output_path}"
        )
    required = {
        "assets": root / "asset-manifest.json",
        "motion": root / "motion-manifest.json",
        "audio": root / "audio-plan.json",
    }
    missing = [str(path) for path in required.values() if not path.is_file()]
    if missing:
        raise SeriesProductionError("Faltan archivos del paquete de producción:\n" + "\n".join(missing))

    # Existing audio files are never migrated in place. E001 may use the new
    # Qwen3 manifest for a distinct output; callers must choose a fresh path.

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

    selected_providers = int(bool(cloudflare)) + int(bool(localdream)) + int(bool(workflow))
    if selected_providers > 1:
        raise SeriesProductionError("Elige un solo proveedor visual por ejecución.")
    if cloudflare:
        from .visuals import generate_cloudflare_visual_assets
        generated = generate_cloudflare_visual_assets(required["assets"])
    elif localdream:
        from .localdream import generate_localdream_visual_assets
        generated = generate_localdream_visual_assets(
            required["assets"], server=localdream_server, width=localdream_width,
            height=localdream_height, steps=localdream_steps, cfg=localdream_cfg,
            scheduler=localdream_scheduler, use_opencl=localdream_opencl, timeout=timeout,
        )
    elif workflow:
        from .visuals import generate_visual_assets
        generated = generate_visual_assets(
            required["assets"], workflow, server=server, positive_node=positive_node,
            negative_node=negative_node, timeout=timeout, allow_remote=allow_remote,
        )
        if not generated:
            raise SeriesProductionError("ComfyUI no generó ningún recurso visual.")

    validate_visual_approvals(required["assets"], root)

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
        if localdream:
            hint = "Local Dream no generó todos los recursos; confirma que la app y el modelo siguen cargados."
        elif workflow:
            hint = "ComfyUI no generó todos los archivos referenciados; revisa el workflow y los nodos de salida."
        else:
            hint = "Genera los recursos con 'series visuals --manifest asset-manifest.json --provider localdream' o pásale --localdream a 'series produce'."
        raise SeriesProductionError(
            f"Faltan {len(missing_art)} imágenes necesarias para animar el episodio: {sample}{extra}. {hint}"
        )
    motion_data["width"], motion_data["height"] = 720, 1280
    motion_data.setdefault("fps", 24)
    from .audio import render_dialogue_audio
    from .motion import render_motion_manifest

    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Keep every intermediate private to this run. Concurrent renders of the
    # same episode must not share manifests, timing files or temporary media.
    with tempfile.TemporaryDirectory(
        prefix=f".{output_path.stem}-{format}-", dir=output_path.parent,
    ) as temporary_dir:
        work = Path(temporary_dir)
        render_manifest = work / "motion-render.json"
        audio_manifest = build_audio_manifest(
            required["audio"], required["motion"], work / "audio-render.json",
        )
        timing_manifest = work / "audio-timing.json"
        silent_video = work / "scene-silent.mp4"
        soundtrack = work / "soundtrack.mp3"
        temporary_output = work / "episode-final.mp4"

        # Synthesize and measure dialogue first; the resulting shared timeline
        # becomes authoritative for both animation and soundtrack rendering.
        render_dialogue_audio(
            audio_manifest, soundtrack, timing_output=timing_manifest, max_duration=60.0,
        )
        timing = _read_json(timing_manifest, "audio timing manifest")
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
            raise SeriesProductionError("FFmpeg no está instalado; no se puede combinar el episodio.")
        result = subprocess.run(
            [ffmpeg, "-n", "-loglevel", "error", "-i", str(silent_video), "-i", str(soundtrack),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-shortest", "-movflags", "+faststart", str(temporary_output)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode or not temporary_output.is_file() or temporary_output.stat().st_size == 0:
            raise SeriesProductionError("FFmpeg no pudo combinar el episodio: " + result.stderr[-1200:])
        from . import ffmpeg as media_ffmpeg
        try:
            media_info = media_ffmpeg.probe(temporary_output)
        except Exception as exc:
            raise SeriesProductionError(f"No se pudo verificar el MP4 final con FFprobe: {exc}") from exc
        _validate_rendered_episode(media_info, float(timing["duration"]))
        # Exclusive creation is supported by Android shared storage as well
        # as ordinary filesystems; unlike hard links it does not depend on the
        # destination filesystem implementing link(2). Never truncate a file
        # created by another process between the preflight and this point.
        try:
            with temporary_output.open("rb") as source, output_path.open("xb") as destination:
                shutil.copyfileobj(source, destination)
                destination.flush()
                os.fsync(destination.fileno())
        except FileExistsError:
            raise SeriesProductionError(
                f"El vídeo de salida apareció durante el render y se ha conservado: {output_path}"
            ) from None
        except OSError as exc:
            output_path.unlink(missing_ok=True)
            raise SeriesProductionError(
                f"No se pudo guardar el MP4 validado sin sobrescribir archivos: {exc}"
            ) from exc
    return output_path
