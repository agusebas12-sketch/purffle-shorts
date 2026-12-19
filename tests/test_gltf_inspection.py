import json
import struct

import pytest

from purffle_shorts.gltf_inspection import GLBInspectionError, inspect_glb


def _write_glb(path, document):
    payload = json.dumps(document, separators=(",", ":")).encode("utf-8")
    payload += b" " * ((4 - len(payload) % 4) % 4)
    chunk = struct.pack("<II", len(payload), 0x4E4F534A) + payload
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + len(chunk)) + chunk)


def test_inspects_skin_morph_targets_and_face_animation(tmp_path):
    model = tmp_path / "character.glb"
    _write_glb(model, {
        "nodes": [{"name": "Root"}, {"name": "Head"}, {"name": "Jaw"}],
        "meshes": [{
            "name": "Face",
            "primitives": [{"targets": [{}, {}, {}]}],
            "extras": {"targetNames": ["mouthOpen", "viseme_A", "blink"]},
        }],
        "skins": [{"name": "Body", "joints": [0, 1, 2]}],
        "animations": [{
            "name": "Talk",
            "samplers": [{"input": 0, "output": 1}],
            "channels": [
                {"sampler": 0, "target": {"node": 1, "path": "rotation"}},
                {"sampler": 0, "target": {"node": 1, "path": "weights"}},
            ],
        }],
    })

    report = inspect_glb(model)

    assert report["assessment"]["body_rig_present"] is True
    assert report["assessment"]["body_animation_present"] is True
    assert report["assessment"]["lip_sync_ready"] is True
    assert report["assessment"]["phoneme_alignment_present"] is False
    assert report["facial_controls"]["has_jaw_bone_candidate"] is True
    assert report["facial_controls"]["has_face_animation_channel"] is True
    assert report["meshes"][0]["morph_target_count"] == 3
    assert report["facial_controls"]["weights_animation_channels"] == [
        {"node": "Head", "path": "weights"}
    ]


def test_reports_missing_facial_controls_without_claiming_lip_sync(tmp_path):
    model = tmp_path / "plain.glb"
    _write_glb(model, {
        "nodes": [{"name": "Root"}, {"name": "Spine"}],
        "meshes": [{"primitives": [{"attributes": {}}]}],
        "skins": [{"joints": [0, 1]}],
        "animations": [{"name": "Idle", "channels": [], "samplers": []}],
    })

    report = inspect_glb(model)

    assert report["assessment"]["body_rig_present"] is True
    assert report["assessment"]["body_animation_present"] is True
    assert report["assessment"]["lip_sync_ready"] is False
    assert report["facial_controls"]["has_morph_targets"] is False


def test_generic_morph_targets_are_not_mistaken_for_lip_sync(tmp_path):
    model = tmp_path / "generic-morphs.glb"
    _write_glb(model, {
        "nodes": [{"name": "Root"}],
        "meshes": [{
            "primitives": [{"targets": [{}, {}]}],
            "extras": {"targetNames": ["muscleFlex", "bodyShape"]},
        }],
        "skins": [],
        "animations": [],
    })

    report = inspect_glb(model)

    assert report["facial_controls"]["has_morph_targets"] is True
    assert report["facial_controls"]["mouth_morph_candidates"] == []
    assert report["assessment"]["lip_sync_ready"] is False


@pytest.mark.parametrize("data", [b"", b"not a glb", b"glTF" + struct.pack("<II", 1, 12)])
def test_rejects_invalid_glb(tmp_path, data):
    model = tmp_path / "bad.glb"
    model.write_bytes(data)
    with pytest.raises(GLBInspectionError):
        inspect_glb(model)
