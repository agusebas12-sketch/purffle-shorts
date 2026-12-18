from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.animation_actions import (
    AnimationActionError,
    build_action_keyframes,
    build_blink_keyframes,
    build_facial_expression_tracks,
    build_spanish_viseme_keyframes,
)
from purffle_shorts.rigging import RiggingError, prepare_rig, render_rig_frame


def test_reusable_actions_produce_normalized_keyframes():
    for name in ("breathing", "head_nod", "look_left", "look_right", "wave", "idle_sway", "walk", "run", "gesture"):
        frames = build_action_keyframes(name, cycles=2, amplitude=0.8)
        assert frames[0]["at"] == 0
        assert frames[-1]["at"] == 1
        assert all(a["at"] < b["at"] for a, b in zip(frames, frames[1:]))
    with pytest.raises(AnimationActionError):
        build_action_keyframes("unknown")


def test_blink_track_returns_to_open_eyes():
    frames = build_blink_keyframes([0.2, 0.7])
    assert frames[0] == {"at": 0.0, "state": "open"}
    assert frames[1]["state"] == "closed"
    assert frames[-1] == {"at": 1.0, "state": "open"}


def test_spanish_visemes_are_clipped_and_cover_scene():
    frames = build_spanish_viseme_keyframes(
        [{"text": "Mara mira la radio", "start": 2.0, "end": 3.5}],
        scene_start=1.0,
        scene_duration=4.0,
    )
    assert frames[0] == {"at": 0.0, "state": "closed"}
    assert frames[-1] == {"at": 1.0, "state": "closed"}
    assert any(frame["state"] == "wide" for frame in frames)
    assert any(frame["state"] == "round" for frame in frames)
    assert all(a["at"] < b["at"] for a, b in zip(frames, frames[1:]))


def test_viseme_builder_rejects_bad_dialogue_intervals():
    with pytest.raises(AnimationActionError):
        build_spanish_viseme_keyframes(
            [{"text": "hola", "start": 2, "end": 1}],
            scene_start=0, scene_duration=3,
        )


def test_rig_supports_reusable_action_without_manual_keyframes(tmp_path: Path):
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "torso.png")
    data = {
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "torso", "parent": None, "image": "torso.png",
            "pivot": [20, 40], "action": {"name": "breathing", "cycles": 2},
        }],
    }
    rig = prepare_rig(data, tmp_path)
    assert len(rig["nodes"]["torso"]["keyframes"]) > 2
    assert render_rig_frame(rig, 0.5).getbbox() is not None


def test_rig_viseme_variants_render_the_selected_mouth_state(tmp_path: Path):
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "mouth-closed.png")
    Image.new("RGBA", (40, 80), "blue").save(tmp_path / "mouth-open.png")
    data = {
        "schema_version": 1, "width": 100, "height": 120,
        "nodes": [{
            "id": "mouth", "parent": None, "image": "mouth-closed.png",
            "pivot": [20, 40], "z": 0,
            "variants": {"closed": "mouth-closed.png", "open": "mouth-open.png"},
            "state_keyframes": [
                {"at": 0, "state": "closed"}, {"at": 0.5, "state": "open"},
                {"at": 1, "state": "closed"},
            ],
            "keyframes": [{"at": 0}, {"at": 1}],
        }],
    }
    rig = prepare_rig(data, tmp_path)
    closed = render_rig_frame(rig, 0.2)
    opened = render_rig_frame(rig, 0.7)
    assert closed.getpixel((50, 86)) == (255, 0, 0, 255)
    assert opened.getpixel((50, 86)) == (0, 0, 255, 255)


def test_rig_rejects_variant_with_mismatched_dimensions(tmp_path: Path):
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "base.png")
    Image.new("RGBA", (41, 80), "blue").save(tmp_path / "variant.png")
    data = {
        "schema_version": 1, "width": 100, "height": 120,
        "nodes": [{
            "id": "mouth", "parent": None, "image": "base.png",
            "pivot": [20, 40], "variants": {"open": "variant.png"},
            "state_keyframes": [{"at": 0, "state": "open"}, {"at": 1, "state": "open"}],
            "keyframes": [{"at": 0}, {"at": 1}],
        }],
    }
    with pytest.raises(RiggingError, match="mismo tamaño"):
        prepare_rig(data, tmp_path)



def test_breathing_and_locomotion_actions_have_expected_motion():
    breathing = build_action_keyframes("breathing")
    assert all(frame["rotation"] == 0 for frame in breathing)
    assert min(frame["y"] for frame in breathing) < 0
    walk = build_action_keyframes("walk")
    run = build_action_keyframes("run")
    assert max(abs(frame["rotation"]) for frame in run) > max(
        abs(frame["rotation"]) for frame in walk
    )


def test_viseme_builder_rejects_excessive_dialogue_payloads():
    with pytest.raises(AnimationActionError, match="500 intervenciones"):
        build_spanish_viseme_keyframes(
            [{"text": "hola", "start": 0, "end": 0.1}] * 501,
            scene_start=0, scene_duration=1,
        )
    with pytest.raises(AnimationActionError, match="2000 caracteres"):
        build_spanish_viseme_keyframes(
            [{"text": "a" * 2001, "start": 0, "end": 0.1}],
            scene_start=0, scene_duration=1,
        )



def test_negative_action_amplitude_mirrors_opposite_limb_motion():
    left = build_action_keyframes("walk", amplitude=1.0)
    right = build_action_keyframes("walk", amplitude=-1.0)
    assert [frame["rotation"] for frame in right] == [
        -frame["rotation"] for frame in left
    ]
    with pytest.raises(AnimationActionError, match="al menos 0.05"):
        build_action_keyframes("walk", amplitude=0)


def test_expanded_actions_cover_story_and_physical_performance_beats():
    expected = {
        "crouch", "jump", "land", "recoil", "flinch", "reach",
        "point", "shrug", "turn", "stumble", "fall", "cheer",
    }
    for name in expected:
        frames = build_action_keyframes(name)
        assert frames[0]["at"] == 0
        assert frames[-1]["at"] == 1
        assert all(
            left["at"] < right["at"]
            for left, right in zip(frames, frames[1:])
        )
        assert all(
            set(frame) == {"at", "rotation", "x", "y"}
            for frame in frames
        )


def test_translational_actions_produce_local_offsets_and_mirror():
    recoil = build_action_keyframes("recoil", amplitude=1)
    mirrored = build_action_keyframes("recoil", amplitude=-1)
    assert any(frame["x"] != 0 for frame in recoil)
    assert [frame["x"] for frame in mirrored] == [
        -frame["x"] for frame in recoil
    ]
    assert [frame["y"] for frame in mirrored] == [
        -frame["y"] for frame in recoil
    ]


def test_new_action_names_reject_invalid_cycles_and_amplitude():
    with pytest.raises(AnimationActionError):
        build_action_keyframes("jump", cycles=0)
    with pytest.raises(AnimationActionError):
        build_action_keyframes("fall", amplitude=3)


def test_rig_composes_multiple_actions_additively_on_one_body_part(tmp_path: Path):
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "torso.png")
    data = {
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "torso", "parent": None, "image": "torso.png",
            "pivot": [20, 40],
            "actions": [
                {"name": "breathing", "amplitude": 1.0},
                {"name": "idle_sway", "amplitude": 0.5},
            ],
        }],
    }
    rig = prepare_rig(data, tmp_path)
    frames = rig["nodes"]["torso"]["keyframes"]
    assert frames[0]["at"] == 0
    assert frames[-1]["at"] == 1
    assert all(a["at"] < b["at"] for a, b in zip(frames, frames[1:]))
    breathing_only = prepare_rig({
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "torso", "parent": None, "image": "torso.png",
            "pivot": [20, 40], "action": {"name": "breathing"},
        }],
    }, tmp_path)["nodes"]["torso"]["keyframes"]
    combined_mid = next(frame for frame in frames if frame["at"] == 0.5)
    breathing_mid = next(frame for frame in breathing_only if frame["at"] == 0.5)
    assert combined_mid["y"] == pytest.approx(breathing_mid["y"])
    assert combined_mid["rotation"] != breathing_mid["rotation"]
    assert render_rig_frame(rig, 0.5).getbbox() is not None


def test_rig_rejects_ambiguous_or_excessive_action_composition(tmp_path: Path):
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "torso.png")
    node = {
        "id": "torso", "parent": None, "image": "torso.png",
        "pivot": [20, 40], "keyframes": [{"at": 0}, {"at": 1}],
        "action": {"name": "breathing"},
        "actions": [{"name": "idle_sway"}],
    }
    with pytest.raises(RiggingError, match="action y actions"):
        prepare_rig({"schema_version": 1, "nodes": [node]}, tmp_path)
    node.pop("action")
    node.pop("keyframes")
    node["actions"] = [{"name": "breathing"}] * 9
    with pytest.raises(RiggingError, match="entre 1 y 8"):
        prepare_rig({"schema_version": 1, "nodes": [node]}, tmp_path)



def test_facial_expression_tracks_coordinate_independent_parts_and_hold_states():
    tracks = build_facial_expression_tracks(
        [
            {"at": 0.25, "states": {"eyes": "wide", "brows": "raised"}},
            {"at": 0.55, "states": {"mouth": "open", "eyes": "soft"}},
            {"at": 0.8, "states": {"brows": "furrowed"}},
        ],
        neutral_states={"eyes": "neutral", "mouth": "closed"},
    )
    assert tracks["eyes"] == [
        {"at": 0.0, "state": "neutral"},
        {"at": 0.25, "state": "wide"},
        {"at": 0.55, "state": "soft"},
        {"at": 1.0, "state": "soft"},
    ]
    assert tracks["brows"] == [
        {"at": 0.0, "state": "neutral"},
        {"at": 0.25, "state": "raised"},
        {"at": 0.8, "state": "furrowed"},
        {"at": 1.0, "state": "furrowed"},
    ]
    assert tracks["mouth"] == [
        {"at": 0.0, "state": "closed"},
        {"at": 0.55, "state": "open"},
        {"at": 1.0, "state": "open"},
    ]


def test_facial_expression_tracks_accept_scene_boundary_beats():
    tracks = build_facial_expression_tracks([
        {"at": 0.0, "states": {"eyes": "blink"}},
        {"at": 1.0, "states": {"eyes": "open"}},
    ])
    assert tracks["eyes"] == [
        {"at": 0.0, "state": "blink"},
        {"at": 1.0, "state": "open"},
    ]


@pytest.mark.parametrize("beats", [
    [],
    [{"at": 0.5, "states": {}}],
    [{"at": 0.7, "states": {"eyes": "wide"}}, {"at": 0.6, "states": {"eyes": "soft"}}],
    [{"at": 0.5, "states": {"eyes": "wide"}}, {"at": 0.5, "states": {"eyes": "soft"}}],
    [{"at": 1.1, "states": {"eyes": "wide"}}],
    [{"at": 0.5, "states": {"eyes": ""}}],
])
def test_facial_expression_tracks_reject_invalid_beats(beats):
    with pytest.raises(AnimationActionError):
        build_facial_expression_tracks(beats)



def test_natural_everyday_actions_are_available_and_subtle():
    for name in (
        "natural_idle", "natural_breathing", "natural_conversation",
        "natural_walk", "natural_turn", "natural_reach",
    ):
        frames = build_action_keyframes(name)
        assert frames[0]["at"] == 0
        assert frames[-1]["at"] == 1
        assert all(a["at"] < b["at"] for a, b in zip(frames, frames[1:]))
        assert max(abs(frame["rotation"]) for frame in frames) <= 4.5
        assert max(abs(frame["x"]) for frame in frames) <= 0.5
        assert max(abs(frame["y"]) for frame in frames) <= 0.65


def test_natural_rig_action_uses_spline_interpolation(tmp_path: Path):
    Image.new("RGBA", (40, 80), "red").save(tmp_path / "torso.png")
    rig = prepare_rig({
        "schema_version": 1, "width": 200, "height": 240,
        "nodes": [{
            "id": "torso", "parent": None, "image": "torso.png",
            "pivot": [20, 40],
            "actions": [{
                "name": "natural_idle", "motion_quality": "natural",
            }],
        }],
    }, tmp_path)
    frames = rig["nodes"]["torso"]["keyframes"]
    assert all(frame["easing"] == "spline" for frame in frames)
    assert render_rig_frame(rig, 0.37).getbbox() is not None


def test_spline_interpolation_has_continuous_velocity_at_keyframes():
    from purffle_shorts.motion_easing import sample_spline

    frames = [
        {"at": 0.0, "x": 0.0},
        {"at": 0.3, "x": 0.4},
        {"at": 0.7, "x": 0.8},
        {"at": 1.0, "x": 1.0},
    ]
    epsilon = 1e-5
    left_velocity = (
        sample_spline(frames, 0.3, ("x",))["x"]
        - sample_spline(frames, 0.3 - epsilon, ("x",))["x"]
    ) / epsilon
    right_velocity = (
        sample_spline(frames, 0.3 + epsilon, ("x",))["x"]
        - sample_spline(frames, 0.3, ("x",))["x"]
    ) / epsilon
    assert left_velocity == pytest.approx(right_velocity, rel=0.02)
