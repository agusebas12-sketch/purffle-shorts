from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts import rigging as rigging_module
from purffle_shorts.rigging import RiggingError, prepare_rig, render_rig_frame


def _part(path: Path, color: str, size=(40, 80)):
    Image.new("RGBA", size, color).save(path)


def _rig(tmp_path: Path):
    _part(tmp_path / "torso.png", "red")
    _part(tmp_path / "arm.png", "blue", (20, 60))
    return {
        "schema_version": 1,
        "width": 200,
        "height": 240,
        "root_position": [0.5, 0.55],
        "nodes": [
            {
                "id": "torso", "parent": None, "image": "torso.png",
                "pivot": [20, 40], "z": 0,
                "keyframes": [
                    {"at": 0, "rotation": 0},
                    {"at": 1, "rotation": 0},
                ],
            },
            {
                "id": "arm", "parent": "torso", "image": "arm.png",
                "pivot": [10, 5], "attach": [35, 18], "z": 1,
                "keyframes": [
                    {"at": 0, "rotation": -35},
                    {"at": 1, "rotation": 35},
                ],
            },
        ],
    }


def test_rig_keyframes_support_linear_easing(tmp_path: Path):
    _part(tmp_path / "torso.png", "red")
    data = {"schema_version": 1, "width": 200, "height": 240, "nodes": [{"id": "torso", "parent": None, "image": "torso.png", "pivot": [20, 40], "keyframes": [{"at": 0, "rotation": 0, "easing": "linear"}, {"at": 1, "rotation": 80}]}]}
    rig = prepare_rig(data, tmp_path)
    from purffle_shorts.rigging import _sample
    assert _sample(rig["nodes"]["torso"]["keyframes"], 0.25)["rotation"] == pytest.approx(20)
    data["nodes"][0]["keyframes"][0]["easing"] = "bounce"
    with pytest.raises(RiggingError, match="easing"):
        prepare_rig(data, tmp_path)


def test_rig_composes_hierarchical_parts_on_transparent_canvas(tmp_path: Path):
    rig = prepare_rig(_rig(tmp_path), tmp_path)
    frame = render_rig_frame(rig, 0.5)
    assert frame.size == (200, 240)
    assert frame.mode == "RGBA"
    assert frame.getbbox() is not None
    assert frame.getpixel((100, 132))[3] > 0


def test_child_part_follows_parent_rotation(tmp_path: Path):
    rig_data = _rig(tmp_path)
    rig_data["nodes"][0]["keyframes"] = [
        {"at": 0, "rotation": 0}, {"at": 1, "rotation": 90},
    ]
    rig = prepare_rig(rig_data, tmp_path)
    first = render_rig_frame(rig, 0)
    last = render_rig_frame(rig, 1)
    assert first.getbbox() != last.getbbox()


def test_rig_rejects_missing_parent_and_cycles(tmp_path: Path):
    _part(tmp_path / "torso.png", "red")
    data = _rig(tmp_path)
    data["nodes"][1]["parent"] = "missing"
    with pytest.raises(RiggingError, match="padre inexistente"):
        prepare_rig(data, tmp_path)
    data = _rig(tmp_path)
    data["nodes"][0]["parent"] = "arm"
    data["nodes"][0]["attach"] = [20, 40]
    with pytest.raises(RiggingError, match="exactamente una parte raíz"):
        prepare_rig(data, tmp_path)


def test_rig_rejects_unsafe_paths_and_incomplete_keyframes(tmp_path: Path):
    data = _rig(tmp_path)
    data["nodes"][0]["image"] = "../outside.png"
    with pytest.raises(RiggingError, match="PNG inexistente o fuera"):
        prepare_rig(data, tmp_path)
    data = _rig(tmp_path)
    data["nodes"][0]["keyframes"] = [{"at": 0.2}, {"at": 1}]
    with pytest.raises(RiggingError, match="cubrir at=0"):
        prepare_rig(data, tmp_path)


def test_rig_rejects_duplicate_ids_and_out_of_bounds_pivots(tmp_path: Path):
    data = _rig(tmp_path)
    data["nodes"][1]["id"] = "torso"
    with pytest.raises(RiggingError, match="id único"):
        prepare_rig(data, tmp_path)
    data = _rig(tmp_path)
    data["nodes"][0]["pivot"] = [500, 500]
    with pytest.raises(RiggingError, match="pivote"):
        prepare_rig(data, tmp_path)


def test_motion_manifest_can_render_a_rig_layer(tmp_path: Path):
    from purffle_shorts.motion import compose_frame, validate_manifest

    Image.new("RGB", (200, 240), "navy").save(tmp_path / "background.png")
    rig_data = _rig(tmp_path)
    manifest = {
        "schema_version": 1,
        "width": 200,
        "height": 240,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "background.png",
            "layers": [{
                "rig": rig_data,
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.6},
                    {"at": 1, "x": 0.5, "y": 0.6},
                ],
            }],
        }],
    }
    width, height, _, scenes = validate_manifest(manifest, tmp_path)
    frame = compose_frame(
        scenes[0]["background"], scenes[0]["layers"], 0.5, (width, height)
    )
    assert frame.size == (200, 240)
    assert frame.getpixel((100, 144)) != (0, 0, 128)


def test_motion_manifest_rejects_mixed_rig_and_flat_sprite(tmp_path: Path):
    from purffle_shorts.motion import MotionRenderError, validate_manifest

    Image.new("RGB", (200, 240), "navy").save(tmp_path / "background.png")
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "flat.png")
    manifest = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "background.png",
            "layers": [{
                "sprite": "flat.png",
                "rig": _rig(tmp_path),
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5},
                    {"at": 1, "x": 0.5, "y": 0.5},
                ],
            }],
        }],
    }
    with pytest.raises(MotionRenderError, match="no puede combinarse"):
        validate_manifest(manifest, tmp_path)


def test_rig_limits_part_count_and_image_dimensions(tmp_path: Path):
    with pytest.raises(RiggingError, match="entre 1 y 64"):
        prepare_rig({"schema_version": 1, "nodes": [{}] * 65}, tmp_path)
    Image.new("RGBA", (4097, 1), "red").save(tmp_path / "oversized.png")
    data = {
        "schema_version": 1,
        "nodes": [{
            "id": "part", "parent": None, "image": "oversized.png",
            "pivot": [0, 0], "keyframes": [{"at": 0}, {"at": 1}],
        }],
    }
    with pytest.raises(RiggingError, match="límite seguro"):
        prepare_rig(data, tmp_path)



def test_rig_enforces_total_decoded_image_budget(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(rigging_module, "_MAX_TOTAL_RIG_PIXELS", 5000)
    _part(tmp_path / "base.png", "red")
    _part(tmp_path / "mouth-open.png", "blue")
    data = {
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "head", "parent": None, "image": "base.png",
            "pivot": [20, 40],
            "variants": {"open": "mouth-open.png"},
            "state_keyframes": [
                {"at": 0, "state": "open"}, {"at": 1, "state": "open"}
            ],
            "keyframes": [{"at": 0}, {"at": 1}],
        }],
    }
    with pytest.raises(RiggingError, match="presupuesto total de píxeles"):
        prepare_rig(data, tmp_path)


def test_rig_transform_cache_respects_byte_budget(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(rigging_module, "_MAX_RIG_TRANSFORM_CACHE_BYTES", 1)
    rig = prepare_rig(_rig(tmp_path), tmp_path)
    cache = {}
    frame = render_rig_frame(rig, 0.0, cache)
    assert frame.getbbox() is not None
    assert cache["rig-transforms"] == {}


def test_root_breathing_action_uses_small_normalized_canvas_offsets(tmp_path: Path):
    _part(tmp_path / "torso.png", "red")
    data = {
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "torso", "parent": None, "image": "torso.png",
            "pivot": [20, 40], "action": {"name": "breathing", "cycles": 1},
        }],
    }
    rig = prepare_rig(data, tmp_path)
    frames = rig["nodes"]["torso"]["keyframes"]
    assert max(abs(frame["y"]) for frame in frames) <= 2 / 240
    assert any(frame["y"] < 0 for frame in frames)



def test_rig_rejects_oversized_png_before_rgba_decode(tmp_path: Path, monkeypatch):
    Image.new("RGBA", (4097, 1), "red").save(tmp_path / "oversized.png")

    def unexpected_decode(self, *args, **kwargs):
        pytest.fail("No debe decodificarse un PNG que supera el límite de dimensiones.")

    monkeypatch.setattr(Image.Image, "convert", unexpected_decode)
    data = {
        "schema_version": 1,
        "nodes": [{
            "id": "part", "parent": None, "image": "oversized.png",
            "pivot": [0, 0], "keyframes": [{"at": 0}, {"at": 1}],
        }],
    }
    with pytest.raises(RiggingError, match="límite seguro"):
        prepare_rig(data, tmp_path)


def test_rig_reuses_decoded_artwork_across_scenes(tmp_path: Path):
    data = _rig(tmp_path)
    shared_images = {}
    first = prepare_rig(data, tmp_path, image_cache=shared_images)
    second = prepare_rig(data, tmp_path, image_cache=shared_images)

    assert first["image_pixels"] == 40 * 80 + 20 * 60
    assert second["image_pixels"] == 0
    assert (
        first["nodes"]["torso"]["image"]
        is second["nodes"]["torso"]["image"]
    )
    assert (
        first["nodes"]["arm"]["image"]
        is second["nodes"]["arm"]["image"]
    )


def test_rig_honors_remaining_manifest_pixel_budget(tmp_path: Path):
    data = _rig(tmp_path)
    with pytest.raises(RiggingError, match="presupuesto total de píxeles"):
        prepare_rig(data, tmp_path, max_total_pixels=100)


def test_rig_can_reuse_cached_artwork_when_remaining_budget_is_zero(tmp_path: Path):
    data = _rig(tmp_path)
    shared_images = {}
    first = prepare_rig(data, tmp_path, image_cache=shared_images)
    second = prepare_rig(
        data, tmp_path, image_cache=shared_images, max_total_pixels=0
    )

    assert first["image_pixels"] > 0
    assert second["image_pixels"] == 0
    assert (
        first["nodes"]["torso"]["image"]
        is second["nodes"]["torso"]["image"]
    )



def test_rig_actions_support_staggered_start_and_duration(tmp_path: Path):
    _part(tmp_path / "torso.png", "red")
    data = {
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "torso", "parent": None, "image": "torso.png",
            "pivot": [20, 40],
            "actions": [{"name": "breathing", "start": 0.25, "end": 0.75}],
        }],
    }
    frames = prepare_rig(data, tmp_path)["nodes"]["torso"]["keyframes"]
    by_time = {round(frame["at"], 4): frame for frame in frames}
    assert {0.0, 0.25, 0.5, 0.75, 1.0}.issubset(by_time)
    assert by_time[0.0]["y"] == pytest.approx(0)
    assert by_time[0.25]["y"] == pytest.approx(0)
    assert by_time[0.5]["y"] == pytest.approx(-2 / 240)
    assert by_time[0.75]["y"] == pytest.approx(0)
    assert by_time[1.0]["y"] == pytest.approx(0)


def test_rig_rejects_invalid_action_timing_windows(tmp_path: Path):
    _part(tmp_path / "torso.png", "red")
    data = {
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "torso", "parent": None, "image": "torso.png",
            "pivot": [20, 40],
            "actions": [{"name": "breathing", "start": 0.8, "end": 0.2}],
        }],
    }
    with pytest.raises(RiggingError, match="end debe ser mayor que start"):
        prepare_rig(data, tmp_path)
    data["nodes"][0]["actions"][0]["start"] = 1.1
    data["nodes"][0]["actions"][0]["end"] = 1
    with pytest.raises(RiggingError, match="start"):
        prepare_rig(data, tmp_path)
