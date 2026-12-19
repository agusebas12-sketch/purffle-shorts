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
    (production / "motion-manifest.json").write_text(json.dumps({
        "scenes": [
            {"scene_number": 1, "duration": 8, "background": "assets/scenes/scene-001.png", "layers": []},
            {"scene_number": 2, "duration": 8, "background": "assets/scenes/scene-002.png", "layers": []},
        ],
    }), encoding="utf-8")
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

    assert result["mode"] == "read_only_episode_production_preflight"
    assert result["summary"]["planned"] == 1
    assert result["summary"]["blocked"] == 1
    assert result["summary"]["total"] == 2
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
    (production / "motion-manifest.json").write_text(json.dumps({
        "scenes": [
            {"scene_number": 1, "duration": 8, "background": "assets/scenes/actual-generated.png", "layers": []},
            {"scene_number": 2, "duration": 8, "background": "assets/scenes/scene-002.png", "layers": []},
        ],
    }), encoding="utf-8")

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



def test_episode_preflight_connects_motion_assets_audio_plan_and_qwen3_references(tmp_path):
    import wave

    series_file, production = _project(tmp_path)
    background_1 = _write_image(production / "assets/scenes/scene-001.png")
    background_2 = _write_image(production / "assets/scenes/scene-002.png")
    sprite = _write_image(production / "assets/characters/ana.png")
    _write_manifest(production, [
        {"kind": "scene_keyframe", "scene_number": 1, "status": "approved",
         "suggested_path": "assets/scenes/scene-001.png"},
        {"kind": "scene_keyframe", "scene_number": 2, "status": "approved",
         "suggested_path": "assets/scenes/scene-002.png"},
        {"kind": "transparent_character_sprite", "character_id": "ana", "status": "approved",
         "suggested_path": "assets/characters/ana.png"},
    ])
    (production / "motion-manifest.json").write_text(json.dumps({
        "width": 720, "height": 1280, "fps": 24,
        "scenes": [
            {"scene_number": 1, "duration": 8, "background": "assets/scenes/scene-001.png",
             "layers": [{"character_id": "ana", "sprite": "assets/characters/ana.png"}]},
            {"scene_number": 2, "duration": 8, "background": "assets/scenes/scene-002.png",
             "layers": [{"character_id": "ana", "sprite": "assets/characters/ana.png"}]},
        ],
    }), encoding="utf-8")
    (production / "audio-plan.json").write_text(json.dumps({
        "voices": [{"character_id": "ana", "voice": "ana-qwen3"}],
        "scene_cues": [{"scene_number": 2, "dialogue": [
            {"character_id": "ana", "text": "¿Hola?"},
        ]}],
    }), encoding="utf-8")
    reference = series_file.parent / "voices" / "ana.wav"
    reference.parent.mkdir(parents=True)
    with wave.open(str(reference), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\\x00\\x00" * 240)
    (series_file.parent / "qwen3-voice-registry.json").write_text(json.dumps({
        "schema_version": 1,
        "characters": {"ana": {
            "voice_id": "ana-qwen3", "engine": "qwen3_tts_cpp",
            "locale": "es-419", "reference_audio": "voices/ana.wav",
            "reference_text": "Hola.", "seed": 42,
        }},
    }), encoding="utf-8")

    result = plan_episode_visual_methods(series_file, 1, report=_report())

    assert result["mode"] == "read_only_episode_production_preflight"
    assert result["summary"]["visual_inputs_ready"] == 2
    assert result["production_readiness"]["visual_inputs_ready"] is True
    assert result["production_readiness"]["audio_inputs_ready"] is True
    assert result["production_readiness"]["inputs_ready"] is True
    assert result["audio"]["speakers"] == ["ana"]
    assert result["audio"]["voices"][0]["reference_ready"] is True
    assert result["scenes"][0]["render_inputs"][0]["resolved_path"] == str(background_1)
    assert result["scenes"][1]["render_inputs"][0]["resolved_path"] == str(background_2)
    assert result["side_effects"] == []
    assert result["publication_enabled"] is False


def test_episode_preflight_blocks_motion_references_not_approved_in_asset_manifest(tmp_path):
    series_file, production = _project(tmp_path)
    background = _write_image(production / "assets/scenes/scene-001.png")
    sprite = _write_image(production / "assets/characters/ana.png")
    _write_manifest(production, [
        {"kind": "scene_keyframe", "scene_number": 1, "status": "approved",
         "suggested_path": "assets/scenes/scene-001.png"},
        {"kind": "transparent_character_sprite", "character_id": "ana", "status": "needed",
         "suggested_path": "assets/characters/ana.png"},
    ])
    (production / "motion-manifest.json").write_text(json.dumps({
        "scenes": [
            {"scene_number": 1, "duration": 8, "background": "assets/scenes/scene-001.png",
             "layers": [{"character_id": "ana", "sprite": "assets/characters/ana.png"}]},
            {"scene_number": 2, "duration": 8, "background": "assets/scenes/scene-002.png",
             "layers": []},
        ],
    }), encoding="utf-8")
    (production / "audio-plan.json").write_text(json.dumps({
        "voices": [], "scene_cues": [],
    }), encoding="utf-8")

    result = plan_episode_visual_methods(series_file, 1, report=_report())

    assert result["scenes"][0]["render_inputs"][0]["ready"] is True
    assert result["scenes"][0]["render_inputs"][1]["reason"] == "not_approved"
    assert result["scenes"][0]["visual_inputs_ready"] is False
    assert result["scenes"][1]["render_inputs"][0]["reason"] == "missing_or_unsafe_file"
    assert result["production_readiness"]["visual_inputs_ready"] is False
    assert result["production_readiness"]["audio_inputs_ready"] is False
    assert result["production_readiness"]["inputs_ready"] is False
    assert background.is_file() and sprite.is_file()
