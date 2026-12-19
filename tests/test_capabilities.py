from purffle_shorts.capabilities import capability_report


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
