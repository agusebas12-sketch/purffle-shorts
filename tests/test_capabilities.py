import pytest

from purffle_shorts.capabilities import capability_report, plan_visual_method


def test_capability_report_is_read_only_and_describes_local_paths():
    report = capability_report(
        which=lambda name: f"/usr/bin/{name}" if name in {"ffmpeg", "ffprobe"} else None,
        find_spec=lambda name: object() if name == "PIL" else None,
    )

    assert report["mode"] == "read_only_no_provider_probes"
    assert report["runtime"] == {"ffmpeg": True, "ffprobe": True, "pillow": True}
    capabilities = {item["id"]: item for item in report["capabilities"]}
    assert capabilities["source_media_assembly"]["available"] is True
    assert capabilities["still_image_camera_motion"]["execution"] == "local_offline"
    assert capabilities["layered_2d_rig_animation"]["available"] is True
    assert capabilities["dialogue_scene_render"]["available"] is None
    assert capabilities["local_image_generation"]["available"] is None
    assert capabilities["godot_android_rigged_3d"]["available"] is False
    assert capabilities["hosted_video_generation"]["available"] is False
    assert report["policy"]["model_downloads"] == "never_automatic"


def test_capability_report_blocks_local_renderers_without_required_tools():
    report = capability_report(which=lambda _name: None, find_spec=lambda _name: None)
    capabilities = {item["id"]: item for item in report["capabilities"]}

    assert report["runtime"] == {"ffmpeg": False, "ffprobe": False, "pillow": False}
    assert capabilities["source_media_assembly"]["status"] == "blocked_missing_runtime"
    assert capabilities["still_image_camera_motion"]["available"] is False
    assert capabilities["layered_2d_rig_animation"]["available"] is False


def test_capability_report_never_claims_unprobed_services_are_available():
    report = capability_report(which=lambda _name: None, find_spec=lambda _name: None)
    capabilities = {item["id"]: item for item in report["capabilities"]}

    for capability_id in ("local_image_generation", "local_comfyui_generation", "dialogue_scene_render"):
        assert capabilities[capability_id]["available"] is None
    assert capabilities["hosted_video_generation"]["available"] is False
    assert report["policy"]["remote_generation"] == "disabled_without_explicit_approval"


def test_2d_motion_requires_ffmpeg_and_pillow_but_not_ffprobe():
    report = capability_report(
        which=lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None,
        find_spec=lambda name: object() if name == "PIL" else None,
    )
    capabilities = {item["id"]: item for item in report["capabilities"]}

    assert report["runtime"] == {"ffmpeg": True, "ffprobe": False, "pillow": True}
    assert capabilities["source_media_assembly"]["available"] is False
    assert capabilities["still_image_camera_motion"]["available"] is True
    assert capabilities["layered_2d_rig_animation"]["available"] is True


def test_planner_selects_only_verified_method_with_confirmed_assets():

    report = capability_report(
        which=lambda name: f"/usr/bin/{name}" if name in {"ffmpeg", "ffprobe"} else None,
        find_spec=lambda name: object() if name == "PIL" else None,
    )
    plan = plan_visual_method(
        {
            "preferred_methods": [
                "hosted_video_generation",
                "layered_2d_rig_animation",
                "still_image_camera_motion",
            ],
            "assets": {"approved_2d_rig": True, "approved_still": True},
        },
        report=report,
    )

    assert plan["status"] == "planned"
    assert plan["selected_method"] == "layered_2d_rig_animation"
    assert plan["rejected_preferences"][0]["reason"] == "capability_unavailable"
    assert plan["side_effects"] == []


def test_planner_blocks_unverified_providers_and_missing_assets():
    from purffle_shorts.capabilities import plan_visual_method

    report = capability_report(
        which=lambda name: f"/usr/bin/{name}" if name in {"ffmpeg", "ffprobe"} else None,
        find_spec=lambda name: object() if name == "PIL" else None,
    )
    plan = plan_visual_method(
        {
            "preferred_methods": ["local_image_generation", "still_image_camera_motion"],
            "assets": {"approved_still": False},
        },
        report=report,
    )

    assert plan["status"] == "blocked"
    assert plan["selected_method"] is None
    assert plan["rejected_preferences"][0]["reason"] == "availability_not_verified"
    assert plan["rejected_preferences"][1]["missing_assets"] == ["approved_still"]


def test_planner_rejects_malformed_preferences():
    from purffle_shorts.capabilities import plan_visual_method

    with pytest.raises(ValueError, match="preferred_methods"):
        plan_visual_method({"preferred_methods": [], "assets": {}})


def test_planner_ignores_unknown_preferences_and_uses_next_valid_method():
    report = capability_report(
        which=lambda name: f"/usr/bin/{name}" if name in {"ffmpeg", "ffprobe"} else None,
        find_spec=lambda name: object() if name == "PIL" else None,
    )

    plan = plan_visual_method(
        {
            "preferred_methods": [
                "not_a_real_method",
                "still_image_camera_motion",
            ],
            "assets": {"approved_still": True},
        },
        report=report,
    )

    assert plan["status"] == "planned"
    assert plan["selected_method"] == "still_image_camera_motion"
    assert plan["rejected_preferences"] == [
        {"method": "not_a_real_method", "reason": "not_in_capability_inventory"}
    ]
