import hashlib
import json

import pytest
from PIL import Image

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


def _write_image(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 24), "navy").save(path, format="PNG")
    return path


def _write_manifest(production, rows):
    (production / "asset-manifest.json").write_text(json.dumps({
        "schema_version": 1, "scenes": rows, "characters": [],
    }), encoding="utf-8")


def test_episode_planner_uses_real_scene_and_only_approved_existing_assets(tmp_path):
    series_file, production = _project(tmp_path)
    image = _write_image(production / "assets" / "scenes" / "scene-001.png")
    _write_manifest(production, [
        {"kind": "scene_keyframe", "scene_number": 1, "status": "approved",
         "suggested_path": "assets/scenes/scene-001.png"},
        {"kind": "scene_keyframe", "scene_number": 2, "status": "needed",
         "suggested_path": "assets/scenes/missing.png"},
    ])

    result = plan_episode_visual_methods(series_file, 1, report=_report())

    assert result["mode"] == "read_only_episode_plan"
    assert result["summary"] == {"planned": 1, "blocked": 1, "total": 2}
    assert result["scenes"][0]["visual_method"]["selected_method"] == "still_image_camera_motion"
    assert result["scenes"][1]["visual_method"]["status"] == "blocked"
    assert result["scenes"][1]["visual_method"]["rejected_preferences"][0]["reason"] == "availability_not_verified"
    assert result["scenes"][1]["evidence"]["approved_scene_image"] is None
    assert result["scenes"][0]["evidence"]["approved_scene_image"] == str(image)
    assert result["side_effects"] == []
    assert result["publication_enabled"] is False


def test_episode_planner_rejects_unapproved_missing_and_path_traversal_assets(tmp_path):
    series_file, production = _project(tmp_path)
    outside = _write_image(tmp_path / "outside.png")
    _write_manifest(production, [
        {"kind": "scene_keyframe", "scene_number": 1, "status": "pending",
         "suggested_path": "assets/scenes/pending.png"},
        {"kind": "scene_keyframe", "scene_number": 2, "status": "approved",
         "suggested_path": "../../../../../outside.png"},
    ])

    result = plan_episode_visual_methods(series_file, 1, report=_report())

    assert result["summary"]["planned"] == 0
    assert result["summary"]["blocked"] == 2
    assert all(scene["evidence"]["approved_scene_image"] is None for scene in result["scenes"])
    assert outside.is_file()


def test_episode_planner_rejects_non_image_files_marked_approved(tmp_path):
    series_file, production = _project(tmp_path)
    invalid = production / "assets" / "scenes" / "fake.png"
    invalid.parent.mkdir(parents=True)
    invalid.write_bytes(b"not an image")
    _write_manifest(production, [{
        "kind": "scene_keyframe", "scene_number": 1, "status": "approved",
        "suggested_path": "assets/scenes/fake.png",
    }])

    result = plan_episode_visual_methods(series_file, 1, report=_report())

    assert result["summary"]["planned"] == 0
    assert result["scenes"][0]["evidence"]["approved_scene_image"] is None


def test_episode_planner_rejects_corrupt_manifest_symlink_outside_package(tmp_path):
    series_file, production = _project(tmp_path)
    external = tmp_path / "external-manifest.json"
    external.write_text(json.dumps({
        "schema_version": 1,
        "scenes": [{
            "kind": "scene_keyframe", "scene_number": 1, "status": "approved",
            "suggested_path": "assets/scenes/approved.png",
        }],
    }), encoding="utf-8")
    _write_image(production / "assets" / "scenes" / "approved.png")
    (production / "asset-manifest.json").symlink_to(external)

    with pytest.raises(ValueError, match="enlace simbólico"):
        plan_episode_visual_methods(series_file, 1, report=_report())


def test_episode_planner_validates_localdream_generated_path_approval_and_hash(tmp_path):
    series_file, production = _project(tmp_path)
    generated = _write_image(production / "assets" / "scenes" / "actual-generated.png")
    suggested = _write_image(production / "assets" / "scenes" / "suggested-but-not-generated.png")
    digest = hashlib.sha256(generated.read_bytes()).hexdigest()
    row = {
        "kind": "scene_keyframe", "scene_number": 1, "status": "generated",
        "suggested_path": str(suggested.relative_to(production)),
        "generated_path": str(generated.relative_to(production)),
        "provenance": "generated_with_localdream_android",
        "approval_status": "approved", "sha256": digest,
    }
    _write_manifest(production, [row])

    result = plan_episode_visual_methods(series_file, 1, report=_report())
    assert result["summary"]["planned"] == 1
    assert result["scenes"][0]["evidence"]["approved_scene_image"] == str(generated)

    generated.write_bytes(generated.read_bytes() + b"tampered")
    result = plan_episode_visual_methods(series_file, 1, report=_report())
    assert result["summary"]["planned"] == 0
    assert result["scenes"][0]["evidence"]["approved_scene_image"] is None


def test_episode_planner_requires_explicit_localdream_approval_even_if_status_says_approved(tmp_path):
    series_file, production = _project(tmp_path)
    generated = _write_image(production / "assets" / "scenes" / "generated.png")
    row = {
        "kind": "scene_keyframe", "scene_number": 1, "status": "approved",
        "generated_path": str(generated.relative_to(production)),
        "provenance": "generated_with_localdream_android",
        "approval_status": "pending_review",
        "sha256": hashlib.sha256(generated.read_bytes()).hexdigest(),
    }
    _write_manifest(production, [row])

    result = plan_episode_visual_methods(series_file, 1, report=_report())
    assert result["summary"]["planned"] == 0


def test_episode_planner_rejects_unknown_episode_and_missing_production_dir(tmp_path):
    series_file, production = _project(tmp_path)

    with pytest.raises(ValueError, match="No existe el episodio"):
        plan_episode_visual_methods(series_file, 99, report=_report())
    with pytest.raises(FileNotFoundError):
        plan_episode_visual_methods(series_file, 1, production_dir=tmp_path / "missing", report=_report())
