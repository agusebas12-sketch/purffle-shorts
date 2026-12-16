from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.motion import MotionRenderError, compose_frame, validate_manifest


def _render_layer(tmp_path: Path, parallax=None):
    background = tmp_path / "background.png"
    sprite = tmp_path / "sprite.png"
    Image.new("RGB", (320, 320), "navy").save(background)
    Image.new("RGBA", (80, 80), (255, 0, 0, 255)).save(sprite)
    layer = {
        "sprite": "sprite.png",
        "keyframes": [
            {"at": 0, "x": 0.5, "y": 0.5},
            {"at": 1, "x": 0.5, "y": 0.5},
        ],
    }
    if parallax is not None:
        layer["parallax"] = parallax
    manifest = {
        "schema_version": 1,
        "width": 320,
        "height": 320,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "background.png",
            "camera": {
                "keyframes": [
                    {"at": 0, "x": 0.1, "y": 0, "zoom": 1, "rotation": 0},
                    {"at": 1, "x": 0.1, "y": 0, "zoom": 1, "rotation": 0},
                ],
            },
            "layers": [layer],
        }],
    }
    _, _, _, scenes = validate_manifest(manifest, tmp_path)
    return compose_frame(
        scenes[0]["background"], scenes[0]["layers"], 0.5, (320, 320),
        camera=scenes[0]["camera"],
    )


def _red_center_x(frame):
    left, _, right, _ = frame.getchannel("R").getbbox()
    return (left + right - 1) / 2


def test_parallax_depth_changes_layer_response_to_camera_pan(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "background-depth").mkdir()
    (tmp_path / "normal-depth").mkdir()
    (tmp_path / "foreground-depth").mkdir()
    background_depth = _red_center_x(_render_layer(tmp_path / "background-depth", 0))
    normal_depth = _red_center_x(_render_layer(tmp_path / "normal-depth", 1))
    foreground_depth = _red_center_x(_render_layer(tmp_path / "foreground-depth", 2))

    assert background_depth == pytest.approx(160, abs=1)
    assert normal_depth == pytest.approx(192, abs=1)
    assert foreground_depth == pytest.approx(224, abs=1)


def test_default_parallax_preserves_existing_camera_motion(tmp_path):
    (tmp_path / "default").mkdir()
    (tmp_path / "explicit").mkdir()
    default = _render_layer(tmp_path / "default")
    explicit = _render_layer(tmp_path / "explicit", 1)
    assert list(default.getdata()) == list(explicit.getdata())


@pytest.mark.parametrize("value", [-0.01, 2.01, True, "1"])
def test_parallax_rejects_invalid_values(tmp_path, value):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "background.png")
    Image.new("RGBA", (80, 80), (255, 0, 0, 255)).save(tmp_path / "sprite.png")
    manifest = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "background.png",
            "layers": [{
                "sprite": "sprite.png",
                "parallax": value,
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5},
                    {"at": 1, "x": 0.5, "y": 0.5},
                ],
            }],
        }],
    }
    with pytest.raises(MotionRenderError, match="parallax"):
        validate_manifest(manifest, tmp_path)

def test_scene_background_parallax_controls_backdrop_depth(tmp_path):
    from PIL import ImageDraw

    background = Image.new("RGB", (320, 320), "black")
    ImageDraw.Draw(background).rectangle((150, 150, 169, 169), fill="white")
    background.save(tmp_path / "background.png")
    manifest = {
        "schema_version": 1,
        "width": 320,
        "height": 320,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "background.png",
            "background_parallax": 0,
            "camera": {
                "keyframes": [
                    {"at": 0, "x": 0.1, "y": 0, "zoom": 1, "rotation": 0},
                    {"at": 1, "x": 0.1, "y": 0, "zoom": 1, "rotation": 0},
                ],
            },
        }],
    }
    _, _, _, scenes = validate_manifest(manifest, tmp_path)
    frame = compose_frame(
        scenes[0]["background"], scenes[0]["layers"], 0.5, (320, 320),
        camera=scenes[0]["camera"],
        background_parallax=scenes[0]["background_parallax"],
    )
    left, _, right, _ = frame.getchannel("R").getbbox()
    # The backdrop plane cancels the 32px camera pan and remains centered.
    assert (left + right - 1) / 2 == pytest.approx(160, abs=1)


@pytest.mark.parametrize("value", [-0.01, 2.01, True, "1"])
def test_background_parallax_rejects_invalid_values(tmp_path, value):
    Image.new("RGB", (320, 320), "black").save(tmp_path / "background.png")
    manifest = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "background.png",
            "background_parallax": value,
        }],
    }
    with pytest.raises(MotionRenderError, match="background_parallax"):
        validate_manifest(manifest, tmp_path)
