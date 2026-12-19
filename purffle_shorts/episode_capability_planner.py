"""Plan visual methods directly from a validated series episode and production assets.

This planner is read-only. It trusts only explicitly approved asset-manifest entries
whose files exist inside the selected production directory.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .capabilities import capability_report, plan_visual_method
from .series import load_project
from .series_studio import style_guide
from .shot_planning import build_episode_shot_plan


def _approved_asset_paths(production_dir: Path) -> dict[tuple[str, int | None, str | None], Path]:
    manifest_path = production_dir / "asset-manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"asset-manifest.json no se puede leer: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError("asset-manifest.json debe contener un objeto JSON.")

    approved: dict[tuple[str, int | None, str | None], Path] = {}
    root = production_dir.resolve()
    for collection, expected_kind in (("scenes", "scene_keyframe"),):
        rows = manifest.get(collection, [])
        if not isinstance(rows, list):
            raise ValueError(f"asset-manifest.json: {collection} debe ser una lista.")
        for row in rows:
            if not isinstance(row, dict) or row.get("kind") != expected_kind:
                continue
            if row.get("status") != "approved" and row.get("approval_status") != "approved":
                continue
            relative = row.get("suggested_path") or row.get("path")
            if not isinstance(relative, str) or not relative.strip():
                continue
            candidate = (root / relative).resolve()
            if candidate != root and root not in candidate.parents:
                continue
            if not candidate.is_file():
                continue
            key = (expected_kind, row.get("scene_number"), row.get("character_id"))
            approved[key] = candidate
    return approved


def plan_episode_visual_methods(
    series_file: str | Path,
    episode_number: int,
    *,
    production_dir: str | Path | None = None,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Derive per-scene plans from the actual series model and approved on-disk assets."""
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

    approved = _approved_asset_paths(output_dir)
    guide = style_guide(project)
    direction = build_episode_shot_plan(project, episode, guide)
    if not direction["shots"]:
        raise ValueError(f"El episodio {episode.number} no contiene escenas para planificar.")
    inventory = report if report is not None else capability_report()
    plans = []
    for shot in direction["shots"]:
        scene_number = shot["scene_number"]
        still_exists = ("scene_keyframe", scene_number, None) in approved
        preferences = []
        if shot["motion_intent"]["requires_lip_sync"]:
            preferences.append("dialogue_scene_render")
        preferences.append("still_image_camera_motion")
        plan = plan_visual_method(
            {
                "preferred_methods": preferences,
                "assets": {
                    "approved_still": still_exists,
                },
            },
            report=inventory,
        )
        plans.append({
            "scene_number": scene_number,
            "location": shot["location"],
            "duration_seconds": shot["duration_seconds"],
            "shot_direction": shot,
            "visual_method": plan,
            "evidence": {
                "approved_scene_image": str(approved[("scene_keyframe", scene_number, None)])
                if still_exists else None,
                "approval_required": True,
            },
        })

    return {
        "schema_version": 1,
        "mode": "read_only_episode_plan",
        "series": project.title,
        "series_file": str(source),
        "episode_number": episode.number,
        "episode_title": episode.title,
        "production_dir": str(output_dir),
        "scenes": plans,
        "summary": {
            "planned": sum(item["visual_method"]["status"] == "planned" for item in plans),
            "blocked": sum(item["visual_method"]["status"] == "blocked" for item in plans),
            "total": len(plans),
        },
        "side_effects": [],
        "publication_enabled": False,
        "human_review_required": True,
    }
