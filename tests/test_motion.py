from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from purffle_shorts.motion import (
    MotionRenderError,
    _pose,
    compose_frame,
    validate_manifest,
)
from purffle_shorts.motion_easing import ease_progress


@pytest.mark.parametrize(
    ("curve", "expected"),
    [
        ("smooth", 0.15625),
        ("linear", 0.25),
        ("ease_in", 0.0625),
        ("ease_out", 0.4375),
        ("ease_in_out", 0.1464466094),
        ("hold", 0.0),
    ],
)
def test_supported_easing_curves_are_normalized(curve, expected):
    assert ease_progress(0.25, curve) == pytest.approx(expected)


def test_compose_frame_reuses_transformed_sprite_across_frames(tmp_path, monkeypatch):
    background = tmp_path / "background.png"
    sprite_path = tmp_path / "sprite.png"
    Image.new("RGB", (64, 64), "navy").save(background)
    sprite = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
    ImageDraw.Draw(sprite).rectangle((2, 2, 14, 22), fill="red")
    sprite.save(sprite_path)

    layer = {
        "sprite": sprite_path,
        "keyframes": [
            {"at": 0, "x": 0.5, "y": 0.5, "scale": 1.0, "rotation": 0.0},
            {"at": 1, "x": 0.5, "y": 0.5, "scale": 1.0, "rotation": 0.0},
        ],
    }
    cache = {}
    resize_calls = []
    original_resize = Image.Image.resize
    resize_depth = 0

    def counted_resize(image, size, *args, **kwargs):
        nonlocal resize_depth
        if resize_depth == 0:
            resize_calls.append((image.size, size))
        resize_depth += 1
        try:
            return original_resize(image, size, *args, **kwargs)
        finally:
            resize_depth -= 1

    monkeypatch.setattr(Image.Image, "resize", counted_resize)
    compose_frame(background, [layer], 0.0, (64, 64), cache)
    compose_frame(background, [layer], 1.0, (64, 64), cache)

    # One resize for the background and one for the character sprite total.
    assert len(resize_calls) == 2
    assert len(cache["sprite-transforms"]) == 1
    assert next(iter(cache["sprite-transforms"].values())).size == (1, 1)


def test_compose_frame_center_crops_background_without_stretching(tmp_path: Path):
    background = tmp_path / "wide-background.png"
    # The source has a wide 2:1 aspect ratio. Fitting it into a square
    # should crop the left and right edges, not squeeze them.
    image = Image.new("RGB", (200, 100), "green")
    ImageDraw.Draw(image).rectangle((0, 0, 49, 99), fill="red")
    ImageDraw.Draw(image).rectangle((150, 0, 199, 99), fill="blue")
    image.save(background)

    frame = compose_frame(background, [], 0.0, (100, 100))

    assert frame.size == (100, 100)
    assert frame.getpixel((0, 50)) == (0, 128, 0)
    assert frame.getpixel((99, 50)) == (0, 128, 0)
    assert frame.getpixel((50, 50)) == (0, 128, 0)

def test_keyframes_support_linear_and_ease_out_segments():
    frames = [
        {"at": 0, "x": 0.1, "y": 0.5, "scale": 1, "rotation": 0, "easing": "linear"},
        {"at": 1, "x": 0.9, "y": 0.5, "scale": 2, "rotation": 20},
    ]
    assert _pose(frames, 0.25)["x"] == pytest.approx(0.3)
    frames[0]["easing"] = "ease_out"
    assert _pose(frames, 0.25)["x"] == pytest.approx(0.45)


def test_keyframes_interpolate_with_smoothstep():
    frames = [
        {"at": 0, "x": 0.1, "y": 0.5, "scale": 1, "rotation": 0},
        {"at": 1, "x": 0.9, "y": 0.5, "scale": 2, "rotation": 20},
    ]
    pose = _pose(frames, 0.5)
    assert pose["x"] == pytest.approx(0.5)
    assert pose["scale"] == pytest.approx(1.5)
    assert pose["rotation"] == pytest.approx(10)


def test_manifest_rejects_unknown_keyframe_easing(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (64, 128), (255, 0, 0, 255)).save(tmp_path / "hero.png")
    data = {"schema_version": 1, "scenes": [{"duration": 2, "background": "bg.png", "layers": [{"sprite": "hero.png", "keyframes": [{"at": 0, "x": 0.2, "y": 0.7, "easing": "bounce"}, {"at": 1, "x": 0.8, "y": 0.7}]}]}]}
    with pytest.raises(MotionRenderError, match="easing"):
        validate_manifest(data, tmp_path)


def test_manifest_requires_full_scene_keyframe_coverage(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (64, 128), (255, 0, 0, 255)).save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "scenes": [{
            "duration": 3,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "keyframes": [
                    {"at": 0.2, "x": 0.2, "y": 0.7},
                    {"at": 1, "x": 0.8, "y": 0.7},
                ],
            }],
        }],
    }
    with pytest.raises(MotionRenderError, match="at=0"):
        validate_manifest(data, tmp_path)


def test_manifest_accepts_portrait_motion_and_composes_frame(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (64, 128), (255, 0, 0, 255)).save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "width": 360,
        "height": 640,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "keyframes": [
                    {"at": 0, "x": 0.25, "y": 0.7},
                    {"at": 1, "x": 0.75, "y": 0.7, "scale": 1.2, "rotation": 5},
                ],
            }],
        }],
    }
    width, height, fps, scenes = validate_manifest(data, tmp_path)
    assert (width, height, fps) == (360, 640, 12)
    frame = compose_frame(scenes[0]["background"], scenes[0]["layers"], 0.5, (width, height))
    assert frame.size == (360, 640)
    assert frame.getpixel((180, 448)) != (0, 0, 128)


def test_manifest_keeps_original_animation_duration_when_scene_is_extended(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1,
        "scenes": [{
            "duration": 15.64,
            "animation_duration": 15.0,
            "background": "bg.png",
        }],
    }
    _, _, _, scenes = validate_manifest(data, tmp_path)
    assert scenes[0]["duration"] == pytest.approx(15.64)
    assert scenes[0]["animation_duration"] == pytest.approx(15.0)


def test_manifest_rejects_animation_duration_longer_than_extended_scene(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1,
        "scenes": [{
            "duration": 15.0,
            "animation_duration": 15.5,
            "background": "bg.png",
        }],
    }
    with pytest.raises(MotionRenderError, match="fuera de rango"):
        validate_manifest(data, tmp_path)


def test_manifest_accepts_long_scene_duration(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    data = {"schema_version": 1, "scenes": [{"duration": 121, "background": "bg.png"}]}
    _, _, _, scenes = validate_manifest(data, tmp_path)
    assert scenes[0]["duration"] == 121


def test_manifest_rejects_excessive_total_duration(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1,
        "scenes": [
            {"duration": 450, "background": "bg.png"},
            {"duration": 451, "background": "bg.png"},
        ],
    }
    with pytest.raises(MotionRenderError, match="total"):
        validate_manifest(data, tmp_path)


def test_manifest_rejects_asset_path_escape(tmp_path: Path):
    outside = tmp_path.parent / "outside.png"
    Image.new("RGB", (320, 320), "navy").save(outside)
    data = {
        "schema_version": 1,
        "scenes": [{"duration": 2, "background": "../outside.png"}],
    }
    with pytest.raises(MotionRenderError, match="fuera"):
        validate_manifest(data, tmp_path)



def test_expression_sprite_states_switch_during_animation(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (64, 128), (255, 0, 0, 255)).save(tmp_path / "neutral.png")
    Image.new("RGBA", (64, 128), (0, 255, 0, 255)).save(tmp_path / "talk.png")
    data = {
        "schema_version": 1,
        "width": 320,
        "height": 320,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "neutral.png",
                "variants": {"neutral": "neutral.png", "talk": "talk.png"},
                "state_keyframes": [
                    {"at": 0, "state": "neutral"},
                    {"at": 0.4, "state": "talk"},
                    {"at": 1, "state": "neutral"},
                ],
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5},
                    {"at": 1, "x": 0.5, "y": 0.5},
                ],
            }],
        }],
    }
    _, _, _, scenes = validate_manifest(data, tmp_path)
    neutral = compose_frame(scenes[0]["background"], scenes[0]["layers"], 0.2, (320, 320))
    talking = compose_frame(scenes[0]["background"], scenes[0]["layers"], 0.7, (320, 320))
    assert neutral.getpixel((160, 160)) == (255, 0, 0)
    assert talking.getpixel((160, 160)) == (0, 255, 0)


def test_expression_state_must_reference_existing_variant(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (64, 128), (255, 0, 0, 255)).save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "variants": {"neutral": "hero.png"},
                "state_keyframes": [{"at": 0, "state": "neutral"}, {"at": 1, "state": "missing"}],
                "keyframes": [{"at": 0, "x": 0.5, "y": 0.5}, {"at": 1, "x": 0.5, "y": 0.5}],
            }],
        }],
    }
    with pytest.raises(MotionRenderError, match="variante existente"):
        validate_manifest(data, tmp_path)

def test_landscape_sprite_scale_uses_landscape_reference_canvas(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (64, 128), (255, 0, 0, 255)).save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "width": 1280,
        "height": 720,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5},
                    {"at": 1, "x": 0.5, "y": 0.5},
                ],
            }],
        }],
    }
    width, height, _, scenes = validate_manifest(data, tmp_path)
    frame = compose_frame(scenes[0]["background"], scenes[0]["layers"], 0.5, (width, height))
    # At native 16:9 resolution a 64x128 source sprite must remain 64x128,
    # rather than being incorrectly reduced to approximately 36x72.
    assert frame.getpixel((640, 360)) == (255, 0, 0)
    assert frame.getpixel((608, 296)) == (255, 0, 0)
    assert frame.getpixel((607, 296)) == (0, 0, 128)



def test_compose_frame_reuses_decoded_assets_across_frames(tmp_path: Path, monkeypatch):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (64, 128), (255, 0, 0, 255)).save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "width": 320,
        "height": 320,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "keyframes": [
                    {"at": 0, "x": 0.4, "y": 0.5},
                    {"at": 1, "x": 0.6, "y": 0.5},
                ],
            }],
        }],
    }
    _, _, _, scenes = validate_manifest(data, tmp_path)
    original_open = Image.open
    opened = []

    def counting_open(path, *args, **kwargs):
        opened.append(Path(path))
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr("purffle_shorts.motion.Image.open", counting_open)
    cache = {}
    first = compose_frame(
        scenes[0]["background"], scenes[0]["layers"], 0.0, (320, 320), cache
    )
    second = compose_frame(
        scenes[0]["background"], scenes[0]["layers"], 1.0, (320, 320), cache
    )

    assert first.size == second.size == (320, 320)
    assert first.getpixel((128, 160)) == (255, 0, 0)
    assert second.getpixel((192, 160)) == (255, 0, 0)
    assert len(opened) == 2


def test_motion_manifest_connects_dialogue_to_character_mouth_visemes(tmp_path: Path):
    Image.new("RGB", (200, 240), "navy").save(tmp_path / "bg.png")
    for state, color in {
        "closed": "red", "open": "blue", "wide": "green",
        "round": "yellow", "teeth": "white",
    }.items():
        Image.new("RGBA", (40, 20), color).save(tmp_path / f"mouth-{state}.png")
    data = {
        "schema_version": 1,
        "width": 200,
        "height": 240,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "dialogue": [
                {"speaker": "mara", "text": "Mara mira la radio", "start": 0.2, "end": 1.2},
                {"speaker": "teo", "text": "Adiós", "start": 1.3, "end": 1.8},
            ],
            "layers": [{
                "lip_sync_node": "mouth",
                "lip_sync_speaker": "mara",
                "rig": {
                    "schema_version": 1,
                    "width": 200,
                    "height": 240,
                    "nodes": [{
                        "id": "mouth", "parent": None,
                        "image": "mouth-closed.png", "pivot": [20, 10],
                        "variants": {
                            state: f"mouth-{state}.png"
                            for state in ("closed", "open", "wide", "round", "teeth")
                        },
                        "keyframes": [{"at": 0}, {"at": 1}],
                    }],
                },
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5},
                    {"at": 1, "x": 0.5, "y": 0.5},
                ],
            }],
        }],
    }
    _, _, _, scenes = validate_manifest(data, tmp_path)
    mouth = scenes[0]["layers"][0]["rig"]["nodes"]["mouth"]
    frames = mouth["state_keyframes"]
    assert frames[0] == {"at": 0.0, "state": "closed"}
    assert frames[-1] == {"at": 1.0, "state": "closed"}
    assert any(frame["state"] == "wide" for frame in frames)
    assert max(frame["at"] for frame in frames if frame["at"] < 1) <= 0.6
    frame = compose_frame(
        scenes[0]["background"], scenes[0]["layers"], 0.4, (200, 240)
    )
    assert frame.size == (200, 240)



def test_rig_frames_are_not_retained_in_full_canvas_sprite_cache(tmp_path: Path):
    Image.new("RGB", (200, 240), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "torso.png")
    manifest = {
        "schema_version": 1, "width": 200, "height": 240, "fps": 12,
        "scenes": [{
            "duration": 2, "background": "bg.png",
            "layers": [{
                "rig": {
                    "schema_version": 1, "width": 200, "height": 240,
                    "nodes": [{
                        "id": "torso", "parent": None, "image": "torso.png",
                        "pivot": [20, 40],
                        "keyframes": [{"at": 0, "rotation": 0}, {"at": 1, "rotation": 0}],
                    }],
                },
                "keyframes": [{"at": 0, "x": 0.5, "y": 0.5}, {"at": 1, "x": 0.5, "y": 0.5}],
            }],
        }],
    }
    width, height, _, scenes = validate_manifest(manifest, tmp_path)
    cache = {}
    compose_frame(scenes[0]["background"], scenes[0]["layers"], 0.1, (width, height), cache)
    compose_frame(scenes[0]["background"], scenes[0]["layers"], 0.2, (width, height), cache)
    assert cache.get("sprite-transforms", {}) == {}



def test_lip_sync_rejects_malformed_dialogue_and_same_speaker_overlap(tmp_path: Path):
    Image.new("RGB", (200, 240), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (40, 20), "red").save(tmp_path / "mouth.png")
    base_rig = {
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "mouth", "parent": None, "image": "mouth.png",
            "pivot": [20, 10], "variants": {"closed": "mouth.png"},
            "keyframes": [{"at": 0}, {"at": 1}],
        }],
    }
    layer = {
        "rig": base_rig, "lip_sync_node": "mouth", "lip_sync_speaker": "mara",
        "keyframes": [{"at": 0, "x": 0.5, "y": 0.5}, {"at": 1, "x": 0.5, "y": 0.5}],
    }
    malformed = {
        "schema_version": 1, "scenes": [{
            "duration": 2, "background": "bg.png",
            "dialogue": [{"text": "hola", "start": 0, "end": 1}],
            "layers": [layer],
        }],
    }
    with pytest.raises(MotionRenderError, match="speaker y text válidos"):
        validate_manifest(malformed, tmp_path)
    overlap = {
        "schema_version": 1, "scenes": [{
            "duration": 2, "background": "bg.png",
            "dialogue": [
                {"speaker": "mara", "text": "hola", "start": 0.2, "end": 1.2},
                {"speaker": "mara", "text": "adiós", "start": 1.0, "end": 1.5},
            ],
            "layers": [layer],
        }],
    }
    with pytest.raises(MotionRenderError, match="se solapan"):
        validate_manifest(overlap, tmp_path)

@pytest.mark.parametrize("use_symlink", [False, True])
def test_motion_renderer_refuses_to_overwrite_existing_output(
    tmp_path: Path, monkeypatch, use_symlink: bool,
):
    from purffle_shorts.motion import render_motion_manifest

    protected = tmp_path / "approved-video.mp4"
    protected.write_bytes(b"previously approved video")
    output = protected
    if use_symlink:
        output = tmp_path / "video-alias.mp4"
        output.symlink_to(protected)

    def unexpected_ffmpeg_lookup(_):
        pytest.fail("No debe iniciarse FFmpeg si el destino ya existe.")

    monkeypatch.setattr("purffle_shorts.motion.shutil.which", unexpected_ffmpeg_lookup)
    with pytest.raises(MotionRenderError, match="ya existe; no se sobrescribirá"):
        render_motion_manifest(tmp_path / "missing-manifest.json", output)

    assert protected.read_bytes() == b"previously approved video"

def test_lip_sync_requires_explicit_speaker_identity(tmp_path: Path):
    Image.new("RGB", (200, 240), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (40, 20), "red").save(tmp_path / "mouth.png")
    manifest = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "dialogue": [
                {"speaker": "mara", "text": "hola", "start": 0.2, "end": 1.0},
                {"speaker": "teo", "text": "sí", "start": 0.4, "end": 1.2},
            ],
            "layers": [{
                "lip_sync_node": "mouth",
                "rig": {
                    "schema_version": 1,
                    "width": 200,
                    "height": 240,
                    "nodes": [{
                        "id": "mouth", "parent": None, "image": "mouth.png",
                        "pivot": [20, 10],
                        "variants": {"closed": "mouth.png", "open": "mouth.png"},
                        "keyframes": [{"at": 0}, {"at": 1}],
                    }],
                },
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5},
                    {"at": 1, "x": 0.5, "y": 0.5},
                ],
            }],
        }],
    }
    with pytest.raises(MotionRenderError, match="necesita lip_sync_speaker"):
        validate_manifest(manifest, tmp_path)



def test_apply_audio_timing_maps_measured_dialogue_to_motion_scenes():
    from purffle_shorts.motion import apply_audio_timing

    manifest = {
        "schema_version": 1,
        "scenes": [
            {"duration": 10, "layers": []},
            {"duration": 10, "layers": []},
        ],
    }
    timing = {
        "duration": 5.5,
        "scenes": [
            {"scene_index": 0, "start": 0.0, "duration": 2.5},
            {"scene_index": 1, "start": 2.5, "duration": 3.0},
        ],
        "dialogue": [
            {"scene_index": 0, "character_id": "mara", "text": "¿Me oyes?",
             "start": 0.3, "end": 1.1},
            {"scene_index": 1, "character_id": "teo", "text": "Sí, perfectamente.",
             "start": 2.8, "end": 4.2},
        ],
    }

    aligned = apply_audio_timing(manifest, timing)

    assert [scene["duration"] for scene in aligned["scenes"]] == [2.5, 3.0]
    assert aligned["scenes"][0]["dialogue"] == [
        {"speaker": "mara", "text": "¿Me oyes?", "start": 0.3, "end": 1.1}
    ]
    assert aligned["scenes"][1]["dialogue"][0]["speaker"] == "teo"
    assert manifest["scenes"][0]["duration"] == 10  # input is not mutated


@pytest.mark.parametrize("broken", [
    {"duration": 2, "scenes": [{"scene_index": 0, "start": 0, "duration": 2}]},
    {"duration": 2, "scenes": [{"scene_index": 1, "start": 0, "duration": 2}], "dialogue": []},
    {"duration": 2, "scenes": [{"scene_index": 0, "start": 0, "duration": 2}],
     "dialogue": [{"scene_index": 0, "character_id": "mara", "text": "hola",
                   "start": 1.5, "end": 2.1}]},
    {"duration": 2, "scenes": [{"scene_index": 0, "start": 0, "duration": 2}],
     "dialogue": [
         {"scene_index": 0, "character_id": "mara", "text": "hola", "start": 0.2, "end": 1.2},
         {"scene_index": 0, "character_id": "mara", "text": "adiós", "start": 1.0, "end": 1.5},
     ]},
])
def test_apply_audio_timing_rejects_stale_or_invalid_timing(broken):
    from purffle_shorts.motion import apply_audio_timing

    manifest = {"schema_version": 1, "scenes": [{"duration": 2, "layers": []}]}
    with pytest.raises(MotionRenderError):
        apply_audio_timing(manifest, broken)


def test_apply_audio_timing_rejects_non_object_motion_scene():
    from purffle_shorts.motion import apply_audio_timing

    manifest = {"schema_version": 1, "scenes": ["not-an-object"]}
    timing = {
        "duration": 2,
        "scenes": [{"scene_index": 0, "start": 0, "duration": 2}],
        "dialogue": [],
    }
    with pytest.raises(MotionRenderError, match="Cada escena"):
        apply_audio_timing(manifest, timing)


def test_manifest_camera_is_validated_and_composed(tmp_path: Path):
    background = Image.new("RGB", (160, 160), "navy")
    ImageDraw.Draw(background).rectangle((8, 8, 48, 48), fill="red")
    background.save(tmp_path / "bg.png")
    data = {
        "schema_version": 1, "width": 160, "height": 160, "fps": 12,
        "scenes": [{
            "duration": 2, "background": "bg.png",
            "camera": {
                "keyframes": [
                    {"at": 0, "zoom": 1},
                    {"at": 1, "zoom": 1.5, "x": 0.05},
                ],
                "shake_events": [
                    {"at": 0.4, "duration": 0.2, "amplitude": 8, "frequency": 12}
                ],
            },
            "layers": [],
        }],
    }
    width, height, _, scenes = validate_manifest(data, tmp_path)
    assert scenes[0]["camera"]["keyframes"][-1]["zoom"] == 1.5
    static = compose_frame(scenes[0]["background"], [], 1, (width, height))
    moving = compose_frame(
        scenes[0]["background"], [], 1, (width, height), camera=scenes[0]["camera"]
    )
    assert moving.size == static.size
    assert moving.tobytes() != static.tobytes()


def test_manifest_rejects_camera_shake_that_runs_past_scene_end(tmp_path: Path):
    Image.new("RGB", (160, 160), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1, "width": 160, "height": 160, "scenes": [{
            "duration": 2, "background": "bg.png",
            "camera": {"shake_events": [
                {"at": 0.9, "duration": 0.2, "amplitude": 8}
            ]},
            "layers": [],
        }],
    }
    with pytest.raises(MotionRenderError, match="Cámara no válida"):
        validate_manifest(data, tmp_path)


def test_manifest_renders_seeded_environmental_and_action_effects(tmp_path: Path):
    Image.new("RGB", (160, 160), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1, "width": 160, "height": 160, "fps": 12,
        "scenes": [{
            "duration": 2, "background": "bg.png", "layers": [],
            "effects": [
                {"type": "rain", "at": 0, "duration": 1, "count": 24, "seed": 73},
                {"type": "magic", "at": 0.2, "duration": 0.6, "count": 18, "seed": 91},
            ],
        }],
    }
    width, height, _, scenes = validate_manifest(data, tmp_path)
    effects = scenes[0]["effects"]
    first = compose_frame(scenes[0]["background"], [], 0.5, (width, height), effects=effects)
    second = compose_frame(scenes[0]["background"], [], 0.5, (width, height), effects=effects)
    assert first.tobytes() == second.tobytes()
    assert first.tobytes() != Image.new("RGB", (width, height), "navy").tobytes()


@pytest.mark.parametrize("effects", [
    [{"type": "unknown"}],
    [{"type": "rain", "count": 257}],
    [{"type": "rain", "count": 256}, {"type": "snow", "count": 257}],
    [{"type": "flash", "at": 0.9, "duration": 0.2}],
    [{"type": "dust", "region": {"x": 0.8, "width": 0.4}}],
    [{"type": "fire", "seed": True}],
    [{"type": "smoke", "color": "red"}],
])
def test_manifest_rejects_invalid_or_unbounded_visual_effects(tmp_path: Path, effects):
    Image.new("RGB", (160, 160), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1, "width": 160, "height": 160,
        "scenes": [{"duration": 2, "background": "bg.png", "layers": [], "effects": effects}],
    }
    with pytest.raises(MotionRenderError, match="Efectos no válidos"):
        validate_manifest(data, tmp_path)


def test_manifest_without_effects_keeps_static_frame_unchanged(tmp_path: Path):
    Image.new("RGB", (160, 160), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1, "width": 160, "height": 160,
        "scenes": [{"duration": 2, "background": "bg.png", "layers": []}],
    }
    width, height, _, scenes = validate_manifest(data, tmp_path)
    frame = compose_frame(scenes[0]["background"], [], 0.5, (width, height), effects=scenes[0]["effects"])
    assert frame.getpixel((80, 80)) == (0, 0, 128)


@pytest.mark.parametrize("kind", [
    "rain", "snow", "smoke", "dust", "fire", "water", "electricity",
    "magic", "energy", "explosion", "speed_lines", "impact", "flash",
])
def test_each_visual_effect_type_renders(tmp_path: Path, kind: str):
    Image.new("RGB", (160, 160), "navy").save(tmp_path / "bg.png")
    data = {
        "schema_version": 1, "width": 160, "height": 160,
        "scenes": [{
            "duration": 2, "background": "bg.png", "layers": [],
            "effects": [{"type": kind, "at": 0, "duration": 1, "count": 12, "seed": 17}],
        }],
    }
    width, height, _, scenes = validate_manifest(data, tmp_path)
    frame = compose_frame(
        scenes[0]["background"], [], 0.5, (width, height),
        effects=scenes[0]["effects"],
    )
    assert frame.tobytes() != Image.new("RGB", (width, height), "navy").tobytes()


def test_keyframes_support_quadratic_character_trajectories():
    frames = [
        {
            "at": 0, "x": 0.0, "y": 0.0, "scale": 1, "rotation": 0,
            "path": {"type": "quadratic", "control": [0.5, 0.0]},
        },
        {"at": 1, "x": 1.0, "y": 1.0, "scale": 1, "rotation": 0},
    ]
    pose = _pose(frames, 0.5)
    assert pose["x"] == pytest.approx(0.5)
    assert pose["y"] == pytest.approx(0.25)
    assert _pose(frames, 1.0)["x"] == pytest.approx(1.0)
    assert _pose(frames, 1.0)["y"] == pytest.approx(1.0)


def test_manifest_accepts_quadratic_character_trajectory(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (32, 48), "red").save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "keyframes": [
                    {
                        "at": 0, "x": 0.1, "y": 0.8,
                        "path": {"type": "quadratic", "control": [0.5, 0.2]},
                    },
                    {"at": 1, "x": 0.9, "y": 0.8},
                ],
            }],
        }],
    }
    _, _, _, scenes = validate_manifest(data, tmp_path)
    pose = _pose(scenes[0]["layers"][0]["keyframes"], 0.5)
    assert pose["x"] == pytest.approx(0.5)
    assert pose["y"] == pytest.approx(0.5)


@pytest.mark.parametrize(
    "path",
    [
        {"type": "cubic", "control": [0.5, 0.2]},
        {"type": "quadratic", "control": [0.5]},
        {"type": "quadratic", "control": [3.0, 0.2]},
    ],
)
def test_manifest_rejects_invalid_quadratic_trajectory(tmp_path: Path, path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (32, 48), "red").save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "keyframes": [
                    {"at": 0, "x": 0.1, "y": 0.8, "path": path},
                    {"at": 1, "x": 0.9, "y": 0.8},
                ],
            }],
        }],
    }
    with pytest.raises(MotionRenderError, match="path"):
        validate_manifest(data, tmp_path)


def test_manifest_rejects_path_on_last_keyframe(tmp_path: Path):
    Image.new("RGB", (320, 320), "navy").save(tmp_path / "bg.png")
    Image.new("RGBA", (32, 48), "red").save(tmp_path / "hero.png")
    data = {
        "schema_version": 1,
        "scenes": [{
            "duration": 2,
            "background": "bg.png",
            "layers": [{
                "sprite": "hero.png",
                "keyframes": [
                    {"at": 0, "x": 0.1, "y": 0.8},
                    {
                        "at": 1, "x": 0.9, "y": 0.8,
                        "path": {"type": "quadratic", "control": [0.5, 0.2]},
                    },
                ],
            }],
        }],
    }
    with pytest.raises(MotionRenderError, match="último keyframe"):
        validate_manifest(data, tmp_path)


def test_background_parallax_scales_and_rolls_independently_of_foreground(tmp_path: Path):
    background = Image.new("RGB", (160, 160), "navy")
    draw = ImageDraw.Draw(background)
    draw.rectangle((20, 20, 60, 60), fill="red")
    background.save(tmp_path / "bg.png")
    Image.new("RGBA", (24, 24), "lime").save(tmp_path / "hero.png")
    manifest = {
        "schema_version": 1, "width": 160, "height": 160, "fps": 12,
        "scenes": [{
            "duration": 2, "background": "bg.png",
            "camera": {"keyframes": [
                {"at": 0, "zoom": 1, "rotation": 0},
                {"at": 1, "zoom": 2, "rotation": 10},
            ]},
            "background_parallax": 0,
            "layers": [{
                "sprite": "hero.png", "parallax": 1,
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5},
                    {"at": 1, "x": 0.5, "y": 0.5},
                ],
            }],
        }],
    }
    width, height, _, scenes = validate_manifest(manifest, tmp_path)
    scene = scenes[0]
    static_depth = compose_frame(
        scene["background"], scene["layers"], 1, (width, height),
        camera=scene["camera"], background_parallax=0,
    )
    global_depth = compose_frame(
        scene["background"], scene["layers"], 1, (width, height),
        camera=scene["camera"], background_parallax=1,
    )
    assert static_depth.size == global_depth.size == (160, 160)
    assert static_depth.tobytes() != global_depth.tobytes()
    # The foreground retains its ordinary global camera response at p=1.
    assert static_depth.getpixel((80, 80)) != (0, 255, 0)


def test_default_background_parallax_remains_pixel_identical(tmp_path: Path):
    Image.new("RGB", (160, 160), "navy").save(tmp_path / "bg.png")
    data = {"schema_version": 1, "width": 160, "height": 160, "scenes": [{
        "duration": 2, "background": "bg.png", "layers": [],
        "camera": {"keyframes": [
            {"at": 0, "zoom": 1, "rotation": 0},
            {"at": 1, "zoom": 1.8, "rotation": 8},
        ]},
    }]}
    width, height, _, scenes = validate_manifest(data, tmp_path)
    scene = scenes[0]
    implicit = compose_frame(
        scene["background"], [], 0.7, (width, height), camera=scene["camera"]
    )
    explicit = compose_frame(
        scene["background"], [], 0.7, (width, height), camera=scene["camera"],
        background_parallax=1,
    )
    assert implicit.tobytes() == explicit.tobytes()


