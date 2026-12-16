"""Provider-neutral production planning, continuity checks and export packs for animated series.

This module is deliberately offline-first: it prepares prompts and production manifests but
never calls a paid image, LLM, voice or publishing API.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .series import Episode, SeriesProject, episode_manifest, slugify
from .shot_planning import build_episode_shot_plan

STYLE_GUIDES = {
    "anime": {
        "medium": "original 2D anime-inspired illustration",
        "rendering": "expressive linework, cinematic framing, controlled cel shading",
        "camera": "dynamic compositions, readable silhouettes, intentional close-ups",
        "avoid": "existing anime franchises, recognizable copyrighted characters, logos",
    },
    "2d": {
        "medium": "original hand-drawn 2D animation",
        "rendering": "consistent contour lines, layered painted backgrounds, limited palette",
        "camera": "clear staging, expressive poses, smooth readable motion",
        "avoid": "stock clip-art, inconsistent character proportions, logos",
    },
    "3d": {
        "medium": "original stylized 3D animation",
        "rendering": "coherent materials, soft cinematic lighting, expressive facial rigs",
        "camera": "physical camera language, depth, motivated movement",
        "avoid": "photorealistic impersonation, recognizable franchise models, logos",
    },
    "manhwa": {
        "medium": "original Korean webtoon-inspired visual storytelling",
        "rendering": "clean ink, deliberate panel rhythm, selective color and atmospheric effects",
        "camera": "vertical reveal panels, reaction close-ups, dramatic pauses",
        "avoid": "copying a named webtoon, existing characters, logos",
    },
    "comic": {
        "medium": "original graphic-novel illustration",
        "rendering": "confident inking, designed color blocks, selective halftone texture",
        "camera": "panel-like compositions, visual impact, readable action",
        "avoid": "imitating a living artist, existing comic characters, logos",
    },
    "cinematic": {
        "medium": "original stylized cinematic animation",
        "rendering": "film-inspired lighting, nuanced color grade, atmospheric depth",
        "camera": "establishing shots, motivated coverage, controlled movement",
        "avoid": "real-person likeness without permission, franchise imagery, logos",
    },
    "storybook": {
        "medium": "original illustrated storybook animation",
        "rendering": "textured painterly surfaces, warm visual motifs, handcrafted detail",
        "camera": "gentle parallax, composed tableaux, page-turn-like transitions",
        "avoid": "existing storybook characters, logos",
    },
    "mixed": {
        "medium": "original mixed-media animation, with a coherent style per sequence",
        "rendering": "consistent palette and design language across chosen media",
        "camera": "transitions motivated by story and scene purpose",
        "avoid": "unlicensed franchise elements, logos, abrupt inconsistent character redesigns",
    },
}

@dataclass
class QualityCheck:
    code: str
    level: str
    message: str

@dataclass
class QualityReport:
    passed: bool
    checks: list[QualityCheck]
    @property
    def blockers(self) -> list[QualityCheck]:
        return [item for item in self.checks if item.level == "blocker"]


def style_guide(project: SeriesProject) -> dict:
    guide = dict(STYLE_GUIDES[project.visual_style])
    guide.update({
        "series": project.title,
        "genre_mix": project.genre,
        "language": project.language,
        "audience": project.audience,
        "world_setting": project.world_bible.setting,
        "canon_constraints": project.world_bible.canon_constraints,
        "character_consistency": "Preserve each character's face, hair, body proportions, clothing motifs and age across every shot.",
    })
    return guide


def continuity_report(project: SeriesProject, episode: Episode) -> dict:
    """Check canon references and character presence; never silently rewrite established canon."""
    project.validate()
    known = {character.id for character in project.characters}
    checks: list[dict] = []
    previous = [item for item in project.episodes if item.number < episode.number]
    prior_facts = {fact.strip() for item in previous for fact in item.canon_facts if fact.strip()}
    for fact in episode.canon_facts:
        if fact.strip() in prior_facts:
            checks.append({"level": "warning", "code": "repeated-canon-fact",
                           "message": f"El hecho canónico ya aparece en episodios anteriores: {fact}"})
    for scene in episode.scenes:
        missing = sorted(set(scene.characters) - known)
        if missing:
            checks.append({"level": "blocker", "code": "unknown-character",
                           "message": f"Escena {scene.number}: personajes desconocidos {', '.join(missing)}"})
        for line in scene.dialogue:
            if line.get("character_id") not in scene.characters:
                checks.append({"level": "blocker", "code": "speaker-not-present",
                               "message": f"Escena {scene.number}: habla un personaje que no está presente."})
    if not checks:
        checks.append({"level": "ok", "code": "continuity-clean", "message": "No se detectaron conflictos estructurales."})
    return {"series": project.slug, "episode_number": episode.number, "checks": checks,
            "prior_episode_count": len(previous), "prior_canon_facts": sorted(prior_facts)}


def quality_report(project: SeriesProject, episode: Episode) -> QualityReport:
    project.validate()
    checks: list[QualityCheck] = []
    def add(code: str, level: str, message: str) -> None:
        checks.append(QualityCheck(code, level, message))
    season = next((item for item in project.seasons if episode.number in item.episode_numbers), None)
    if season is None or len(season.episode_numbers) < 5:
        add("season-under-five-episodes", "blocker", "Cada temporada debe incluir al menos 5 capítulos cortos antes de aprobar la producción.")
    if not episode.scenes:
        add("no-scenes", "blocker", "El episodio no tiene escenas.")
    estimated_duration = sum(float(scene.estimated_seconds) for scene in episode.scenes)
    if not 30 <= estimated_duration <= 60:
        add(
            "episode-duration-out-of-range",
            "blocker",
            f"La duración estimada del episodio es {estimated_duration:g}s; debe estar entre 30 y 60 segundos.",
        )
    if not episode.synopsis.strip():
        add("missing-synopsis", "warning", "Falta la sinopsis.")
    for scene in episode.scenes:
        if not scene.action.strip():
            add("missing-action", "blocker", f"La escena {scene.number} no tiene acción descrita.")
        if not scene.visual_prompt.strip():
            add("missing-visual-prompt", "warning", f"La escena {scene.number} necesita una indicación visual.")
        for character_id in scene.characters:
            character = next((c for c in project.characters if c.id == character_id), None)
            if character and not character.visual_description.strip():
                add("missing-character-design", "warning", f"Falta el diseño visual de {character.name}.")
    if not episode.cliffhanger.strip():
        add("missing-ending-beat", "warning", "Define el cierre o gancho final del episodio.")
    if not checks:
        add("ready-for-human-review", "ok", "Estructura lista para revisión humana.")
    passed = not any(item.level == "blocker" for item in checks)
    return QualityReport(passed=passed, checks=checks)


def build_production_pack(project: SeriesProject, episode: Episode, output: str | Path) -> Path:
    """Export a complete editable production handoff; it does not fabricate media or publish."""
    project.validate()
    manifest = episode_manifest(project, episode)
    root = Path(output).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    guide = style_guide(project)
    continuity = continuity_report(project, episode)
    quality = quality_report(project, episode)
    if not quality.passed:
        blockers = [item.message for item in quality.blockers]
        raise ValueError("No se puede preparar la producción: " + " ".join(blockers))
    assets = []
    for scene in episode.scenes:
        assets.append({
            "asset_id": f"scene-{scene.number:03d}-keyframe",
            "kind": "scene_keyframe",
            "scene_number": scene.number,
            "status": "needed",
            "prompt": " ".join(filter(None, [
                guide["medium"], guide["rendering"], scene.visual_prompt, scene.action,
                "Characters: " + ", ".join(scene.characters),
                "Location: " + scene.location,
                "Maintain original character model consistency.",
                "Avoid: " + guide["avoid"],
            ])),
            "suggested_path": f"assets/scenes/scene-{scene.number:03d}-{slugify(scene.location)[:48]}.png",
            "provenance": "prompt_only_no_image_generated",
        })
    character_assets = []
    for character in project.characters:
        character_assets.extend([
            {
                "asset_id": f"character-{character.id}-reference",
                "kind": "character_reference",
                "character_id": character.id,
                "status": "needed",
                "prompt": " ".join(filter(None, [guide["medium"], guide["rendering"], character.visual_description,
                                                  "Character model sheet: front, profile, three-quarter, expressions.",
                                                  "Keep the design original and consistent."])),
                "suggested_path": f"assets/characters/{character.id}-reference.png",
                "provenance": "prompt_only_no_image_generated",
            },
            {
                "asset_id": f"character-{character.id}-sprite",
                "kind": "transparent_character_sprite",
                "character_id": character.id,
                "status": "needed",
                "prompt": " ".join(filter(None, [guide["medium"], character.visual_description,
                                                  "Full-body isolated character cut-out, neutral standing pose, transparent background, clean silhouette, no text, preserve exact model-sheet design."])),
                "suggested_path": f"assets/characters/{character.id}-sprite.png",
                "reference_image": f"assets/characters/{character.id}-reference.png",
                "denoise_strength": 0.58,
                "provenance": "prompt_only_no_image_generated",
            },
        ])
    # Build two reference-conditioned acting drawings per character and scene.
    # The base sprite remains the neutral pose; generated poses become held anime cuts.
    pose_assets = []
    for scene in episode.scenes:
        for character_id in scene.characters:
            character = next((item for item in project.characters if item.id == character_id), None)
            if character is None:
                continue
            base_sprite = f"assets/characters/{character_id}-sprite.png"
            action_text = scene.action.strip()[:220]
            for pose_role, pose_instruction in (
                ("anticipation", "Anticipation pose immediately before this action"),
                ("action", "Peak expressive action pose showing this action"),
            ):
                pose_path = (
                    f"assets/characters/{character_id}/poses/"
                    f"scene-{scene.number:03d}-{pose_role}.png"
                )
                pose_assets.append({
                    "asset_id": f"character-{character_id}-scene-{scene.number:03d}-{pose_role}",
                    "kind": "transparent_character_pose",
                    "character_id": character_id,
                    "scene_number": scene.number,
                    "pose_role": pose_role,
                    "status": "needed",
                    # The img2img reference already carries the character design; keep text
                    # focused on the action so the 77-token SD1.5 prompt budget is respected.
                    "prompt": " ".join(filter(None, [
                        f"{character.name}: {pose_instruction.lower()}.",
                        action_text[:140],
                    ])),
                    "suggested_path": pose_path,
                    "reference_image": base_sprite,
                    "denoise_strength": 0.58,
                    "provenance": "prompt_only_no_image_generated",
                })
    character_assets.extend(pose_assets)

    motion_scenes = []
    for scene in episode.scenes:
        layers = []
        for index, character_id in enumerate(scene.characters):
            x = round((index + 1) / (len(scene.characters) + 1), 3)
            base_sprite = f"assets/characters/{character_id}-sprite.png"
            anticipation = (
                f"assets/characters/{character_id}/poses/scene-{scene.number:03d}-anticipation.png"
            )
            action_pose = f"assets/characters/{character_id}/poses/scene-{scene.number:03d}-action.png"
            layers.append({
                "character_id": character_id,
                "sprite": base_sprite,
                "variants": {"base": base_sprite, "anticipation": anticipation, "action": action_pose},
                "state_keyframes": [
                    {"at": 0.0, "state": "base"},
                    {"at": 0.24, "state": "anticipation"},
                    {"at": 0.48, "state": "action"},
                    {"at": 0.82, "state": "base"},
                    {"at": 1.0, "state": "base"},
                ],
                "keyframes": [
                    {"at": 0, "x": x, "y": 0.72, "scale": 1, "rotation": 0},
                    {"at": 1, "x": min(0.95, x + 0.04), "y": 0.72, "scale": 1.03, "rotation": 0},
                ],
                "status": "needs_pose_art_and_motion_review",
            })
        motion_scenes.append({
            "scene_number": scene.number,
            "duration": max(1, scene.estimated_seconds),
            "background": f"assets/scenes/scene-{scene.number:03d}-{slugify(scene.location)[:48]}.png",
            "layers": layers,
        })
    motion_manifest = {
        "schema_version": 1,
        "width": 720,
        "height": 1280,
        "fps": 24,
        "scenes": motion_scenes,
        "notes": [
            "Plantilla editable; no se han generado imágenes.",
            "Los fondos deben ser PNG/JPG y los sprites de personajes PNG transparentes.",
            "Revisa las posiciones, escalas y keyframes antes del render.",
            "Las capas admiten poses de anticipación/acción generadas como dibujos independientes y cortes temporizados.",
            "Las poses son key art discreto, no interpolación corporal ni animación generativa continua.",
            "La aprobación humana de cada sprite, pose y fondo sigue siendo obligatoria.",
        ],
    }
    audio = {
        "default_language": project.language,
        "voices": [{"character_id": c.id, "character_name": c.name,
                    "voice_direction": c.voice_description or "Define age-appropriate tone, pace and emotional range.",
                    "status": "unassigned"} for c in project.characters],
        "scene_cues": [{"scene_number": scene.number, "notes": scene.audio_notes,
                        "dialogue": scene.dialogue} for scene in episode.scenes],
        "music_policy": "Use original, licensed or public-domain music only.",
    }
    package = {
        "schema_version": 1,
        "series": project.title,
        "episode_number": episode.number,
        "deliverables": {"short": manifest["deliverable"]},
        "production_status": "planning",
        "human_approval_required": True,
        "publishing_enabled": False,
        "quality": {"passed": quality.passed, "checks": [asdict(c) for c in quality.checks]},
    }
    files = {
        "screenplay.json": manifest,
        "style-guide.json": guide,
        "shot-plan.json": build_episode_shot_plan(project, episode, guide),
        "continuity-report.json": continuity,
        "asset-manifest.json": {"schema_version": 1, "characters": character_assets, "scenes": assets},
        "motion-manifest.json": motion_manifest,
        "audio-plan.json": audio,
        "production.json": package,
    }
    for name, value in files.items():
        (root / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    storyboard = [
        f"# {project.title} — Episodio {episode.number}: {episode.title}", "",
        f"**Géneros:** {', '.join(project.genre)}  ",
        f"**Dirección visual:** {guide['medium']}  ",
        f"**Sinopsis:** {episode.synopsis or 'Pendiente'}", "",
    ]
    for scene in episode.scenes:
        storyboard.extend([f"## Escena {scene.number} — {scene.location}",
                           f"**Duración estimada:** {scene.estimated_seconds}s",
                           f"**Personajes:** {', '.join(scene.characters) or 'Ninguno'}",
                           f"**Acción:** {scene.action or 'Pendiente'}",
                           f"**Plano:** {scene.shot or 'Por definir'}",
                           f"**Imagen:** {scene.visual_prompt or 'Pendiente'}"])
        for line in scene.dialogue:
            character = next((c.name for c in project.characters if c.id == line.get("character_id")), line.get("character_id", "?"))
            storyboard.append(f"- **{character}:** {line.get('text', '')}")
        if scene.audio_notes:
            storyboard.append(f"**Audio:** {scene.audio_notes}")
        storyboard.append("")
    storyboard.extend(["## Cierre", episode.cliffhanger or "Pendiente", ""])
    (root / "storyboard.md").write_text("\n".join(storyboard), encoding="utf-8")
    return root
