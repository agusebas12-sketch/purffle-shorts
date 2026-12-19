import json

from purffle_shorts.episode_capability_planner import plan_episode_visual_methods
from purffle_shorts.series import Character, Episode, Scene, SeriesProject, save_project


def _project(tmp_path):
    project = SeriesProject(
        title="Una historia de prueba",
        genre=["drama"],
        visual_style="realistic",
        characters=[Character(id="ana", name="Ana", role="protagonist", visual_description="Adult woman.")],
        episodes=[Episode(number=1, title="La llamada", scenes=[
            Scene(number=1, location="Kitchen", characters=["ana"], action="Ana mira el teléfono.", estimated_seconds=8),
            Scene(number=2, location="Street", characters=["ana"], dialogue=[
                {"character_id": "ana", "text": "¿Hola?"}
            ], estimated_seconds=8),
        ])],
    )
    path = save_project(project, tmp_path / "series")
    production = path.parent / "episodes" / "episode-001" / "production"
    production.mkdir(parents=True)
    return path, production


def _report():
    return {
        "capabilities": [
            {"id": "dialogue_scene_render", "available": None, "status": "implemented_requires_authored_assets", "execution": "local_offline"},
            {"id": "still_image_camera_motion", "available": True, "status": "ready", "execution": "local_offline"},
            {"id": "source_media_assembly", "available": True, "status": "ready", "execution": "local_offline"},
        ]
    }


def test_episode_planner_uses_real_scene_and_only_approved_existing_assets(tmp_path):
    series_file, production = _project(tmp_path)
    image = production / "assets" / "scenes" / "scene-001.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"approved test fixture")
    (production / "asset-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "scenes": [
            {"kind": "scene_keyframe", "scene_number": 1, "status": "approved",
             "suggested_path": "assets/scenes/scene-001.png"},
            {"kind": "scene_keyframe", "scene_number": 2, "status": "needed",
             "suggested_path": "assets/scenes/missing.png"},
        ],
        "characters": [],
    }), encoding="utf-8")

    result = plan_episode_visual_methods(series_file, 1, report=_report())

    assert result["mode"] == "read_only_episode_plan"
    assert result["summary"] == {"planned": 1, "blocked": 1, "total": 2}
    assert result["scenes"][0]["visual_method"]["selected_method"] == "still_image_camera_motion"
    assert result["scenes"][1]["visual_method"]["status"] == "blocked"
    assert result["scenes"][1]["visual_method"]["rejected_preferences"][0]["reason"] == "availability_not_verified"
    assert result["scenes"][1]["evidence"]["approved_scene_image"] is None
    assert result["side_effects"] == []
    assert result["publication_enabled"] is False


def test_episode_planner_rejects_unapproved_missing_and_path_traversal_assets(tmp_path):
    series_file, production = _project(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"not an approved asset")
    (production / "asset-manifest.json").write_text(json.dumps({
        "scenes": [
            {"kind": "scene_keyframe", "scene_number": 1, "status": "pending",
             "suggested_path": "assets/scenes/pending.png"},
            {"kind": "scene_keyframe", "scene_number": 2, "status": "approved",
             "suggested_path": "../../../../../outside.png"},
        ],
        "characters": [],
    }), encoding="utf-8")

    result = plan_episode_visual_methods(series_file, 1, report=_report())

    assert result["summary"]["planned"] == 0
    assert result["summary"]["blocked"] == 2
    assert all(scene["evidence"]["approved_scene_image"] is None for scene in result["scenes"])


def test_episode_planner_rejects_unknown_episode_and_missing_production_dir(tmp_path):
    series_file, production = _project(tmp_path)

    import pytest
    with pytest.raises(ValueError, match="No existe el episodio"):
        plan_episode_visual_methods(series_file, 99, report=_report())
    with pytest.raises(FileNotFoundError):
        plan_episode_visual_methods(series_file, 1, production_dir=tmp_path / "missing", report=_report())
