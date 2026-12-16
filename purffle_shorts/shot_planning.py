"""Reusable anime-oriented shot direction plans for provider-neutral episode production.

This module describes what each shot must communicate. It does not generate media,
choose a paid provider, or claim that a prompt alone guarantees animation quality.
"""
from __future__ import annotations

from typing import Any


def _value(item: Any, key: str, default: Any = "") -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def build_shot_brief(scene: Any, characters: list[Any], guide: dict) -> dict:
    """Create a structured shot brief preserving staging and visible character designs."""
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
            "performance_traits": list(_value(character, "traits", []) or []),
            "reference_image": f"assets/characters/{character_id}-reference.png",
            "sprite_image": f"assets/characters/{character_id}-sprite.png",
        })

    shot = str(_value(scene, "shot") or "").strip()
    visual_prompt = str(_value(scene, "visual_prompt") or "").strip()
    action = str(_value(scene, "action") or "").strip()
    location = str(_value(scene, "location") or "").strip()
    time_of_day = str(_value(scene, "time") or "").strip()
    medium = str(guide.get("medium", "original 2D animation")).strip()
    rendering = str(guide.get("rendering", "")).strip()

    prompt_parts = [
        medium,
        rendering,
        f"Location: {location}." if location else "",
        f"Time and atmosphere: {time_of_day}." if time_of_day else "",
        f"Shot and camera framing: {shot}." if shot else "Medium-wide cinematic anime shot with clear readable staging.",
        f"Visual composition: {visual_prompt}." if visual_prompt else "",
        f"Character action and performance: {action}." if action else "",
    ]
    for member in cast:
        identity = str(member["visual_identity"]).strip()
        if identity:
            prompt_parts.append(f"{member['name']} ({member['character_id']}): {identity}")
    prompt_parts.extend([
        "Preserve the established character designs, facial features, hair, outfit and body proportions.",
        "Use expressive original 2D anime linework, intentional cel shading and coherent perspective.",
        "Stage every listed character visibly and anatomically plausibly; do not replace them with geometric placeholders.",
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
        "continuity_requirements": [
            "Keep each character's approved model-sheet identity across shots.",
            "Keep costume, age cues, proportions and screen direction coherent.",
            "Do not invent additional characters or change the established setting.",
        ],
        "image_prompt": " ".join(part for part in prompt_parts if part),
        "motion_intent": {
            "description": action,
            "dialogue": list(_value(scene, "dialogue", []) or []),
            "audio_notes": _value(scene, "audio_notes"),
            "requires_motion_design": bool(action or _value(scene, "dialogue", [])),
        },
        "status": "direction_ready_media_not_generated",
    }


def build_episode_shot_plan(project: Any, episode: Any, guide: dict) -> dict:
    """Build the reusable shot plan consumed by image, video and 2D animation adapters."""
    return {
        "schema_version": 1,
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
    }
