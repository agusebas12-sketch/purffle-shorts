"""Visual-style-neutral shot and performance direction for narrative series.

This module describes what a shot must communicate. It does not generate media,
synthesize audio, render lip sync, choose a paid provider, or guarantee visual quality.
"""
from __future__ import annotations

from typing import Any


def _value(item: Any, key: str, default: Any = "") -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def build_shot_brief(scene: Any, characters: list[Any], guide: dict) -> dict:
    """Create a shot brief with cast identity, acting, dialogue, camera and sound intent."""
    by_id = {_value(character, "id"): character for character in characters}
    cast = []
    for character_id in _value(scene, "characters", []) or []:
        character = by_id.get(character_id)
        if character is None:
            continue
        cast.append({
            "character_id": character_id,
            "name": _value(character, "name"),
            "visual_identity": _value(character, "visual_description"),
            "voice_identity": _value(character, "voice_description"),
            "performance_traits": list(_value(character, "traits", []) or []),
            "reference_image": f"assets/characters/{character_id}-reference.png",
            "sprite_image": f"assets/characters/{character_id}-sprite.png",
        })

    shot = str(_value(scene, "shot") or "").strip()
    visual_prompt = str(_value(scene, "visual_prompt") or "").strip()
    action = str(_value(scene, "action") or "").strip()
    location = str(_value(scene, "location") or "").strip()
    time_of_day = str(_value(scene, "time") or "").strip()
    medium = str(guide.get("medium", "cinematic human-centered scene")).strip()
    rendering = str(guide.get("rendering", "")).strip()
    performance = _value(scene, "performance", {}) or {}
    dialogue = list(_value(scene, "dialogue", []) or [])
    cast_names = {member["character_id"]: member["name"] for member in cast}
    speaker_ids = list(dict.fromkeys(
        str(_value(line, "character_id") or "") for line in dialogue
        if _value(line, "character_id")
    ))
    speaker_turns = [
        {
            "character_id": speaker_id,
            "character_name": cast_names.get(speaker_id, speaker_id),
            "voice_identity": next((member["voice_identity"] for member in cast if member["character_id"] == speaker_id), ""),
            "text": str(_value(line, "text") or ""),
            "mouth_actor": speaker_id,
        }
        for line in dialogue
        for speaker_id in [str(_value(line, "character_id") or "")]
    ]
    listening_characters = [
        member["character_id"] for member in cast
        if member["character_id"] not in speaker_ids
    ]
    directed_performance = [
        {
            "character_id": character_id,
            "character_name": cast_names.get(character_id, character_id),
            "cues": dict(cues),
        }
        for character_id, cues in performance.items()
    ] if isinstance(performance, dict) else []

    prompt_parts = [
        medium,
        rendering,
        f"Location: {location}." if location else "",
        f"Time and atmosphere: {time_of_day}." if time_of_day else "",
        f"Shot and camera framing: {shot}." if shot else "Cinematic medium shot with clear, readable staging.",
        f"Visual composition: {visual_prompt}." if visual_prompt else "",
        f"Character action and performance: {action}." if action else "",
    ]
    for member in cast:
        identity = str(member["visual_identity"]).strip()
        if identity:
            prompt_parts.append(f"{member['name']} ({member['character_id']}) visual identity: {identity}")
    for item in directed_performance:
        cue_text = "; ".join(f"{key.replace('_', ' ')}: {value}" for key, value in item["cues"].items())
        prompt_parts.append(f"{item['character_name']} acting direction: {cue_text}")
    prompt_parts.extend([
        "Respect the selected visual medium and preserve each established character's face, age cues, hair, clothing and proportions.",
        "Use believable anatomy, coherent perspective, motivated lighting and emotionally readable facial and body acting.",
        "Body movement must look ordinary, relaxed and physically continuous: natural weight shifts, grounded foot placement, believable balance, soft starts and stops, and smooth transitions.",
        "All spoken dialogue is diegetic and comes from the visible character identified as its speaker; do not add an external narrator or voice-over by default.",
        "During each dialogue turn, only the assigned speaker performs speech mouth shapes; other characters remain non-speaking with resting mouths and natural listening reactions.",
        "For dialogue, favor restrained conversational gestures, small posture adjustments, breathing, blinking, eye contact and listening reactions; avoid looping idle motion, robotic repetition, stiff poses, exaggerated gestures and sudden limb snaps.",
        "Actions must respect contact and object interaction: hands reach before grasping, maintain contact while holding, release before withdrawing, and preserve spatial continuity between shots.",
        "Stage every listed character consistently; avoid generic geometric placeholders or unintended redesigns.",
        "No lettering, captions, logos or recognizable existing franchise characters.",
    ])

    return {
        "scene_number": _value(scene, "number"),
        "duration_seconds": _value(scene, "estimated_seconds", 1),
        "location": location,
        "time_of_day": time_of_day,
        "shot": shot,
        "action": action,
        "visual_prompt": visual_prompt,
        "characters": cast,
        "performance_direction": directed_performance,
        "continuity_requirements": [
            "Preserve each character's approved visual and vocal identity across shots.",
            "Keep costume, age cues, proportions, screen direction and spatial relationships coherent.",
            "Do not invent additional speaking characters or change the established setting.",
            "Keep each actor's expression, gaze, gesture and vocal delivery consistent with the dramatic beat.",
            "Dialogue is spoken in-scene by its character_id speaker, never by an unrequested external narrator.",
            "Only the active speaker receives speech mouth motion; listeners keep resting mouths and perform silent reactions.",
            "Preserve natural body mechanics, grounded balance, subtle breathing and smooth acceleration/deceleration; never use mechanical looping or abrupt pose changes.",
            "Maintain hand-object contact, foot placement, body orientation and screen-space continuity across adjacent shots.",
        ],
        "image_prompt": " ".join(part for part in prompt_parts if part),
        "motion_intent": {
            "description": action,
            "dialogue": dialogue,
            "dialogue_mode": "in_scene_character_performance",
            "narration_voiceover": "disabled_unless_explicitly_requested",
            "speaker_turns": speaker_turns,
            "listening_characters": listening_characters,
            "performance": directed_performance,
            "audio_notes": _value(scene, "audio_notes"),
            "requires_motion_design": bool(action or dialogue or directed_performance),
            "movement_quality": "natural_grounded_continuous",
            "motion_principles": ["subtle_human_micro-movements", "grounded_weight_and_balance", "smooth_acceleration_and_settling", "continuous_hand_object_contact", "spatial_continuity_between_shots"],
            "requires_lip_sync": bool(dialogue),
            "lip_sync_status": "approximate_text_timed_visemes_available_not_phoneme_aligned",
            "mouth_motion_policy": "active_speaker_only_listeners_at_rest",
        },
        "status": "direction_ready_media_not_generated",
    }


def build_episode_shot_plan(project: Any, episode: Any, guide: dict) -> dict:
    """Build a provider-neutral shot plan for live-action, illustrated and 3D adapters."""
    return {
        "schema_version": 2,
        "series": _value(project, "title"),
        "episode_number": _value(episode, "number"),
        "episode_title": _value(episode, "title"),
        "visual_style": _value(project, "visual_style"),
        "aspect_ratio": "9:16",
        "target_fps": 24,
        "shots": [
            build_shot_brief(scene, _value(project, "characters", []), guide)
            for scene in _value(episode, "scenes", [])
        ],
        "provider_policy": {
            "preferred": "local_or_open_model_when_compatible",
            "remote_generation": "disabled_until_explicitly_configured",
            "human_review_required": True,
        },
        "dialogue_policy": {
            "default_mode": "in_scene_character_performance",
            "external_narration": "opt_in_only",
            "speaker_identity": "dialogue_character_id",
            "mouth_motion": "active_speaker_only",
        },
        "capability_boundary": {
            "shot_direction": "structured",
            "audio_synthesis": "separate_audio_pipeline",
            "lip_sync": "approximate_text_timed_viseme_renderer_available_requires_authored_mouth_variants",
            "visual_generation": "provider_dependent_and_requires_review",
        },
    }
