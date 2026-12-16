from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.rigging import RiggingError, prepare_rig, render_rig_frame


def _follow_rig(tmp_path: Path, follow_through=None):
    Image.new("RGBA", (80, 80), "red").save(tmp_path / "torso.png")
    Image.new("RGBA", (30, 20), "blue").save(tmp_path / "hair.png")
    hair = {
        "id": "hair",
        "parent": "torso",
        "image": "hair.png",
        "pivot": [15, 10],
        "attach": [40, 10],
        "keyframes": [{"at": 0}, {"at": 1}],
    }
    if follow_through is not None:
        hair["follow_through"] = follow_through
    return {
        "schema_version": 1,
        "width": 160,
        "height": 160,
        "root_position": [0.5, 0.5],
        "nodes": [
            {
                "id": "torso",
                "parent": None,
                "image": "torso.png",
                "pivot": [40, 40],
                "keyframes": [
                    {"at": 0, "rotation": 0},
                    {"at": 1, "rotation": 90},
                ],
            },
            hair,
        ],
    }


def test_follow_through_delays_child_rotation_without_detaching_anchor(tmp_path: Path):
    plain = prepare_rig(_follow_rig(tmp_path), tmp_path)
    delayed = prepare_rig(
        _follow_rig(tmp_path, {"delay": 0.2, "strength": 0.5}), tmp_path
    )

    # At the start both rigs are identical; during a turn the secondary part lags.
    assert render_rig_frame(plain, 0).tobytes() == render_rig_frame(delayed, 0).tobytes()
    assert (
        render_rig_frame(plain, 0.5).tobytes()
        != render_rig_frame(delayed, 0.5).tobytes()
    )
    assert (
        render_rig_frame(plain, 1).tobytes()
        != render_rig_frame(delayed, 1).tobytes()
    )


@pytest.mark.parametrize(
    "follow_through",
    [
        [],
        {"delay": -0.01},
        {"delay": 0.3},
        {"strength": -0.1},
        {"strength": 1.1},
    ],
)
def test_follow_through_rejects_invalid_settings(tmp_path: Path, follow_through):
    with pytest.raises(RiggingError):
        prepare_rig(_follow_rig(tmp_path, follow_through), tmp_path)


def test_follow_through_is_not_allowed_on_root_parts(tmp_path: Path):
    data = _follow_rig(tmp_path)
    data["nodes"][0]["follow_through"] = {"delay": 0.05}
    with pytest.raises(RiggingError, match="partes hijas"):
        prepare_rig(data, tmp_path)


def test_follow_through_zero_strength_preserves_existing_render(tmp_path: Path):
    plain = prepare_rig(_follow_rig(tmp_path), tmp_path)
    neutral = prepare_rig(
        _follow_rig(tmp_path, {"delay": 0.2, "strength": 0}), tmp_path
    )
    assert render_rig_frame(plain, 0.65).tobytes() == render_rig_frame(
        neutral, 0.65
    ).tobytes()
