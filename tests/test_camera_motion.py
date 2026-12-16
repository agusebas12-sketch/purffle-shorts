import pytest
from PIL import Image, ImageDraw

from purffle_shorts.camera_motion import (
    CameraMotionError,
    apply_camera,
    camera_pose,
    prepare_camera,
)


def test_static_camera_is_identity():
    camera = prepare_camera()
    frame = Image.new("RGB", (80, 120), "navy")
    rendered = apply_camera(frame, camera, 0.5)
    assert rendered.tobytes() == frame.tobytes()


def test_camera_track_interpolates_pan_and_zoom():
    camera = prepare_camera({
        "keyframes": [
            {"at": 0, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
            {"at": 1, "x": 0.1, "y": -0.1, "zoom": 1.5, "rotation": 4},
        ]
    })
    pose = camera_pose(camera, 1, (720, 1280))
    assert pose == {"x": 0.1, "y": -0.1, "zoom": 1.5, "rotation": 4.0}


def test_camera_track_supports_linear_and_hold_easing():
    camera = prepare_camera({"keyframes": [{"at": 0, "x": 0, "easing": "linear"}, {"at": 1, "x": 0.2}]})
    assert camera_pose(camera, 0.25, (100, 100))["x"] == pytest.approx(0.05)
    held = prepare_camera({"keyframes": [{"at": 0, "x": 0, "easing": "hold"}, {"at": 1, "x": 0.2}]})
    assert camera_pose(held, 0.75, (100, 100))["x"] == 0
    assert camera_pose(held, 1, (100, 100))["x"] == pytest.approx(0.2)
    with pytest.raises(CameraMotionError, match="easing"):
        prepare_camera({"keyframes": [{"at": 0, "easing": "bounce"}, {"at": 1}]})


def test_impact_shake_is_deterministic_and_decays_to_zero():
    camera = prepare_camera({
        "shake_events": [
            {"at": 0.2, "duration": 0.2, "amplitude": 12, "frequency": 10}
        ]
    })
    middle_a = camera_pose(camera, 0.3, (720, 1280))
    middle_b = camera_pose(camera, 0.3, (720, 1280))
    end = camera_pose(camera, 0.4, (720, 1280))
    assert middle_a == middle_b
    assert (middle_a["x"], middle_a["y"]) != (0, 0)
    assert end["x"] == 0
    assert end["y"] == 0


def test_camera_transform_changes_frame_without_changing_dimensions():
    camera = prepare_camera({
        "keyframes": [
            {"at": 0, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
            {"at": 1, "x": 0, "y": 0, "zoom": 1.4, "rotation": 3},
        ]
    })
    frame = Image.new("RGB", (320, 320), "white")
    ImageDraw.Draw(frame).rectangle((20, 20, 100, 100), fill="red")
    rendered = apply_camera(frame, camera, 1)
    assert rendered.size == frame.size
    assert rendered.tobytes() != frame.tobytes()


@pytest.mark.parametrize("camera", [
    {"keyframes": [{"at": 0}, {"at": 0}]},
    {"keyframes": [{"at": 0}, {"at": 0.8}]},
    {"keyframes": [{"at": 0}, {"at": 1, "zoom": 0.5}]},
    {"shake_events": [{"at": 0, "duration": 0, "amplitude": 10}]},
    {"shake_events": [{"at": 0, "duration": 0.2, "amplitude": 41}]},
    {"shake_events": [{"at": 0, "duration": 0.2, "amplitude": 5, "frequency": 31}]},
])
def test_invalid_camera_data_is_rejected(camera):
    with pytest.raises(CameraMotionError):
        prepare_camera(camera)
