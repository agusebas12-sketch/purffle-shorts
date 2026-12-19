"""Read-only visual and audiovisual preflight for a real series episode."""
from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from .capabilities import capability_report, plan_visual_method
from .series import load_project
from .series_studio import style_guide
from .shot_planning import build_episode_shot_plan
from .voice_registry import find_voice_registry, validate_voice_registry


def _is_decodable_image(path: Path) -> bool:
    """Require a complete image that Pillow can verify and decode."""
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            image.load()
    except (UnidentifiedImageError, OSError, ValueError):
        return False
    return True


def _read_object(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} no se puede leer: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} debe contener un objeto JSON.")
    return value


def _safe_file(root: Path, relative: Any) -> Path | None:
    if not isinstance(relative, str) or not relative.strip():
        return None
    candidate = (root / relative).resolve()
    if candidate == root or root not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def _asset_records(production_dir: Path) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, int | None, str | None], Path]]:
    """Index approved manifest assets by their declared relative path."""
    root = production_dir.resolve()
    manifest_path = root / "asset-manifest.json"
    if manifest_path.is_symlink():
        raise ValueError("asset-manifest.json no puede ser un enlace simbólico.")
    if not manifest_path.is_file():
        return {}, {}
    resolved = manifest_path.resolve(strict=True)
    if resolved.parent != root:
        raise ValueError("asset-manifest.json debe permanecer dentro del paquete.")
    manifest = _read_object(resolved, "asset-manifest.json")
    records: dict[str, dict[str, Any]] = {}
    scene_keyframes: dict[tuple[str, int | None, str | None], Path] = {}
    for group in ("characters", "scenes"):
        rows = manifest.get(group, [])
        if not isinstance(rows, list):
            raise ValueError(f"asset-manifest.json: {group} debe ser una lista.")
        for row in rows:
            if not isinstance(row, dict):
                continue
            localdream = row.get("provenance") == "generated_with_localdream_android"
            if localdream:
                approved = row.get("approval_status") == "approved"
                relative = row.get("generated_path")
                expected_hash = row.get("sha256")
            else:
                approved = row.get("status") == "approved" or row.get("approval_status") == "approved"
                relative = row.get("suggested_path") or row.get("path")
                expected_hash = None
            if not isinstance(relative, str) or not relative.strip():
                continue
            candidate = _safe_file(root, relative)
            key = Path(relative).as_posix()
            record = {
                "asset_id": row.get("asset_id"),
                "kind": row.get("kind"),
                "approved": bool(approved),
                "path": str(candidate) if candidate else None,
                "reason": None,
            }
            if candidate is None:
                record["reason"] = "missing_or_unsafe_path"
            elif not _is_decodable_image(candidate):
                record["reason"] = "not_a_decodable_image"
            elif localdream:
                if not isinstance(expected_hash, str) or len(expected_hash) != 64:
                    record["reason"] = "missing_sha256"
                else:
                    try:
                        digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
                    except OSError:
                        digest = None
                    if digest != expected_hash:
                        record["reason"] = "sha256_mismatch"
            if not approved and record["reason"] is None:
                record["reason"] = "not_approved"
            if key in records:
                record["approved"] = False
                record["reason"] = "duplicate_manifest_path"
                scene_keyframes.pop(("scene_keyframe", row.get("scene_number"), row.get("character_id")), None)
            records[key] = record
            if (
                approved and record["reason"] is None
                and row.get("kind") == "scene_keyframe"
            ):
                scene_keyframes[("scene_keyframe", row.get("scene_number"), row.get("character_id"))] = candidate
    return records, scene_keyframes


def _inspect_reference(root: Path, records: dict[str, dict[str, Any]], relative: Any, label: str) -> dict[str, Any]:
    """Require a referenced image to be declared, approved, present and decodable."""
    if not isinstance(relative, str) or not relative.strip():
        return {"label": label, "path": relative, "ready": False, "reason": "missing_reference"}
    candidate = _safe_file(root, relative)
    if candidate is None:
        return {"label": label, "path": relative, "ready": False, "reason": "missing_or_unsafe_file"}
    record = records.get(Path(relative).as_posix())
    if record is None:
        return {"label": label, "path": relative, "ready": False, "reason": "not_declared_in_asset_manifest"}
    if not record["approved"]:
        return {"label": label, "path": relative, "ready": False, "reason": record["reason"] or "not_approved"}
    if record["reason"] is not None:
        return {"label": label, "path": relative, "ready": False, "reason": record["reason"]}
    return {"label": label, "path": relative, "resolved_path": str(candidate), "ready": True}


def _audio_preflight(
    audio_plan_path: Path,
    production_root: Path,
    series_root: Path,
    expected_scenes: set[int],
    expected_dialogue: dict[int, list[tuple[str, str]]],
) -> dict[str, Any]:
    """Validate dialogue-to-voice identity and reference WAVs without invoking TTS."""
    if audio_plan_path.is_symlink():
        return {"ready": False, "reason": "audio_plan_symlink_rejected", "dialogue_lines": 0, "voices": []}
    if not audio_plan_path.is_file():
        return {"ready": False, "reason": "audio_plan_missing", "dialogue_lines": 0, "voices": []}
    plan = _read_object(audio_plan_path, "audio-plan.json")
    voice_rows = plan.get("voices")
    cues = plan.get("scene_cues")
    if not isinstance(voice_rows, list) or not isinstance(cues, list):
        return {"ready": False, "reason": "audio_plan_missing_voices_or_scene_cues", "dialogue_lines": 0, "voices": []}
    registry_path = find_voice_registry(audio_plan_path)
    if registry_path is None:
        return {"ready": False, "reason": "qwen3_voice_registry_missing", "dialogue_lines": 0, "voices": []}
    try:
        registry = validate_voice_registry(_read_object(registry_path, "qwen3-voice-registry.json"))
    except ValueError as exc:
        return {"ready": False, "reason": f"invalid_voice_registry: {exc}", "dialogue_lines": 0, "voices": []}

    plan_voices: dict[str, dict[str, Any]] = {}
    for row in voice_rows:
        if not isinstance(row, dict):
            return {"ready": False, "reason": "invalid_voice_row", "dialogue_lines": 0, "voices": []}
        character_id = row.get("character_id")
        if not isinstance(character_id, str) or not character_id.strip() or character_id in plan_voices:
            return {"ready": False, "reason": "missing_or_duplicate_character_voice", "dialogue_lines": 0, "voices": []}
        plan_voices[character_id] = row

    registry_characters = registry["characters"]
    dialogue_lines = 0
    speakers: set[str] = set()
    seen_cues: set[int] = set()
    cue_errors: list[str] = []
    for cue in cues:
        if not isinstance(cue, dict):
            cue_errors.append("invalid_scene_cue")
            continue
        number = cue.get("scene_number")
        if isinstance(number, bool) or not isinstance(number, int) or number < 1 or number in seen_cues:
            cue_errors.append("invalid_or_duplicate_scene_number")
            continue
        seen_cues.add(number)
        if number not in expected_scenes:
            cue_errors.append(f"audio_scene_{number}_not_in_motion_manifest")
        lines = cue.get("dialogue", [])
        if not isinstance(lines, list):
            cue_errors.append(f"scene_{number}_dialogue_not_a_list")
            continue
        for line in lines:
            if not isinstance(line, dict):
                cue_errors.append(f"scene_{number}_invalid_dialogue_line")
                continue
            speaker = line.get("character_id")
            text = line.get("text")
            if not isinstance(speaker, str) or speaker not in plan_voices or speaker not in registry_characters:
                cue_errors.append(f"scene_{number}_speaker_without_registered_voice")
                continue
            if not isinstance(text, str) or not text.strip():
                cue_errors.append(f"scene_{number}_empty_dialogue")
                continue
            speakers.add(speaker)
            dialogue_lines += 1

    cue_numbers = {
        row.get("scene_number") for row in cues
        if isinstance(row, dict) and isinstance(row.get("scene_number"), int)
        and not isinstance(row.get("scene_number"), bool)
    }
    for scene_number in sorted(set(expected_dialogue) | cue_numbers):
        cue = next((row for row in cues if isinstance(row, dict) and row.get("scene_number") == scene_number), None)
        actual_lines = cue.get("dialogue", []) if isinstance(cue, dict) else []
        actual_pairs = [
            (line.get("character_id"), line.get("text"))
            for line in actual_lines if isinstance(line, dict)
        ] if isinstance(actual_lines, list) else []
        if actual_pairs != expected_dialogue.get(scene_number, []):
            cue_errors.append(f"scene_{scene_number}_audio_dialogue_does_not_match_screenplay")

    voice_checks = []
    used_voice_ids: set[str] = set()
    for character_id in sorted(speakers):
        identity = registry_characters[character_id]
        if identity["voice_id"] in used_voice_ids:
            cue_errors.append(f"voice_identity_reused:{character_id}")
        used_voice_ids.add(identity["voice_id"])
        relative = identity.get("reference_audio")
        reference = _safe_file(series_root, relative)
        valid_wav = False
        if reference is not None:
            try:
                with wave.open(str(reference), "rb") as wav:
                    valid_wav = (
                        wav.getnchannels() == 1 and wav.getframerate() == 24000
                        and wav.getsampwidth() == 2 and wav.getnframes() > 0
                    )
            except (OSError, wave.Error):
                valid_wav = False
        voice_checks.append({
            "character_id": character_id,
            "voice_id": identity["voice_id"],
            "engine": identity["engine"],
            "reference_audio": relative,
            "reference_ready": valid_wav,
        })
        if not valid_wav:
            cue_errors.append(f"voice_reference_missing_or_invalid:{character_id}")

    # Music and effects are optional, but any declared local file must exist safely.
    optional_audio = []
    music = plan.get("music")
    if isinstance(music, str):
        optional_audio.append(("music", music))
    effects = plan.get("effects", [])
    if isinstance(effects, list):
        for index, effect in enumerate(effects):
            if isinstance(effect, dict) and isinstance(effect.get("file"), str):
                optional_audio.append((f"effect_{index + 1}", effect["file"]))
    soundtrack_checks = []
    for label, relative in optional_audio:
        path = _safe_file(production_root, relative)
        soundtrack_checks.append({
            "label": label, "path": relative, "ready": path is not None,
        })
        if path is None:
            cue_errors.append(f"optional_audio_missing_or_unsafe:{label}")

    return {
        "ready": not cue_errors and dialogue_lines > 0,
        "dialogue_lines": dialogue_lines,
        "speakers": sorted(speakers),
        "voices": voice_checks,
        "soundtrack_assets": soundtrack_checks,
        "errors": cue_errors,
        "voice_registry": str(registry_path),
        "synthesis_runtime": "not_probed_by_read_only_planner",
    }


def plan_episode_visual_methods(
    series_file: str | Path,
    episode_number: int,
    *,
    production_dir: str | Path | None = None,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Connect story direction to actual motion, asset and audio manifests."""
    source = Path(series_file).expanduser().resolve()
    project = load_project(source)
    episode = next((item for item in project.episodes if item.number == episode_number), None)
    if episode is None:
        raise ValueError(f"No existe el episodio {episode_number} en {project.title}.")
    output_dir = Path(production_dir).expanduser().resolve() if production_dir else (
        source.parent / "episodes" / f"episode-{episode.number:03d}" / "production"
    )
    if not output_dir.is_dir():
        raise FileNotFoundError(f"No existe el directorio de producción: {output_dir}")

    records, approved_keyframes = _asset_records(output_dir)
    motion_path = output_dir / "motion-manifest.json"
    if motion_path.is_symlink():
        raise ValueError("motion-manifest.json no puede ser un enlace simbólico.")
    motion = _read_object(motion_path, "motion-manifest.json") if motion_path.is_file() else {}
    motion_scenes = motion.get("scenes", [])
    if not isinstance(motion_scenes, list):
        raise ValueError("motion-manifest.json: scenes debe ser una lista.")
    motion_by_number: dict[int, dict[str, Any]] = {}
    for row in motion_scenes:
        if not isinstance(row, dict):
            raise ValueError("motion-manifest.json contiene una escena no válida.")
        number = row.get("scene_number")
        if isinstance(number, bool) or not isinstance(number, int) or number < 1 or number in motion_by_number:
            raise ValueError("motion-manifest.json contiene números de escena ausentes o duplicados.")
        motion_by_number[number] = row

    guide = style_guide(project)
    direction = build_episode_shot_plan(project, episode, guide)
    if not direction["shots"]:
        raise ValueError(f"El episodio {episode.number} no contiene escenas para planificar.")
    inventory = report if report is not None else capability_report()
    plans = []
    for shot in direction["shots"]:
        scene_number = shot["scene_number"]
        motion_scene = motion_by_number.get(scene_number)
        references = []
        background = None
        if motion_scene is not None:
            background = motion_scene.get("background")
            references.append(_inspect_reference(output_dir, records, background, "background"))
            layers = motion_scene.get("layers", [])
            if not isinstance(layers, list):
                raise ValueError(f"motion-manifest.json: layers no válidas en escena {scene_number}.")
            for layer_index, layer in enumerate(layers):
                if not isinstance(layer, dict):
                    raise ValueError(f"motion-manifest.json: capa no válida en escena {scene_number}.")
                references.append(_inspect_reference(
                    output_dir, records, layer.get("sprite"), f"layer_{layer_index + 1}_sprite",
                ))
                variants = layer.get("variants", {})
                if not isinstance(variants, dict):
                    raise ValueError(f"motion-manifest.json: variants no válidas en escena {scene_number}.")
                for state, relative in sorted(variants.items()):
                    references.append(_inspect_reference(
                        output_dir, records, relative, f"layer_{layer_index + 1}_{state}",
                    ))
        else:
            references.append({"label": "motion_scene", "ready": False, "reason": "scene_missing_from_motion_manifest"})
        visual_inputs_ready = bool(references) and all(item["ready"] for item in references)
        dialogue_speakers = sorted({
            str(turn["character_id"])
            for turn in shot["motion_intent"].get("speaker_turns", [])
            if turn.get("character_id")
        })
        layers = motion_scene.get("layers", []) if motion_scene is not None else []
        lip_sync_missing = []
        for speaker in dialogue_speakers:
            speaker_layer = next((
                layer for layer in layers
                if isinstance(layer, dict) and layer.get("character_id") == speaker
            ), None)
            variants = speaker_layer.get("variants", {}) if isinstance(speaker_layer, dict) else {}
            if not isinstance(variants, dict) or "talk" not in variants or not ({"neutral", "idle"} & set(variants)):
                lip_sync_missing.append(speaker)
        lip_sync = {
            "status": (
                "not_required" if not dialogue_speakers
                else "approximate_sprite_variants_ready" if not lip_sync_missing
                else "unavailable_missing_talk_or_rest_variants"
            ),
            "speakers": dialogue_speakers,
            "missing_speakers": lip_sync_missing,
            "limitation": "Sprite-state lip sync is approximate; it is not phoneme-aligned.",
        }
        preferences = []
        if shot["motion_intent"]["requires_lip_sync"]:
            preferences.append("dialogue_scene_render")
        preferences.append("still_image_camera_motion")
        plan = plan_visual_method(
            {
                "preferred_methods": preferences,
                "assets": {"approved_still": visual_inputs_ready and bool(background)},
            },
            report=inventory,
        )
        plans.append({
            "scene_number": scene_number,
            "location": shot["location"],
            "duration_seconds": shot["duration_seconds"],
            "shot_direction": shot,
            "motion_manifest_scene_present": motion_scene is not None,
            "render_inputs": references,
            "visual_inputs_ready": visual_inputs_ready,
            "lip_sync": lip_sync,
            "visual_method": plan,
            "evidence": {
                "approved_scene_image": str(approved_keyframes[("scene_keyframe", scene_number, None)])
                if ("scene_keyframe", scene_number, None) in approved_keyframes else None,
                "approval_required": True,
            },
        })

    expected_dialogue = {
        int(scene.number): [
            (str(line.get("character_id") or ""), str(line.get("text") or "").strip())
            for line in (scene.dialogue or [])
        ]
        for scene in episode.scenes
        if scene.dialogue
    }
    audio = _audio_preflight(
        output_dir / "audio-plan.json", output_dir, source.parent,
        set(motion_by_number), expected_dialogue,
    )
    visual_ready = len(plans) == len(motion_by_number) and all(item["visual_inputs_ready"] for item in plans)
    return {
        "schema_version": 2,
        "mode": "read_only_episode_production_preflight",
        "series": project.title,
        "series_file": str(source),
        "episode_number": episode.number,
        "episode_title": episode.title,
        "production_dir": str(output_dir),
        "profile": {
            "aspect_ratio": "9:16",
            "width": 720,
            "height": 1280,
            "fps": 24,
            "duration_limit_seconds": 60,
        },
        "scenes": plans,
        "audio": audio,
        "production_readiness": {
            "visual_inputs_ready": visual_ready,
            "audio_inputs_ready": audio["ready"],
            "render_runtime": "local_ffmpeg_ffprobe_required",
            "synthesis_runtime": audio.get("synthesis_runtime"),
            "inputs_ready": visual_ready and audio["ready"],
            "reason": "Approved image files, voice references and manifest links must all be present before rendering.",
        },
        "summary": {
            "planned": sum(item["visual_method"]["status"] == "planned" for item in plans),
            "blocked": sum(item["visual_method"]["status"] == "blocked" for item in plans),
            "visual_inputs_ready": sum(item["visual_inputs_ready"] for item in plans),
            "total": len(plans),
        },
        "side_effects": [],
        "publication_enabled": False,
        "human_review_required": True,
    }
