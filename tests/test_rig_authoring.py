from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.rig_authoring import RigAuthoringError, build_rig_from_inventory


def package(tmp_path: Path, *, visible: bool = True, opacity: float = 1.0, composite: str = "svg:src-over"):
    (tmp_path / "parts").mkdir()
    Image.new("RGBA", (20, 30), "red").save(tmp_path / "parts/torso.png")
    Image.new("RGBA", (8, 8), "blue").save(tmp_path / "parts/head.png")
    inventory = {
        "format": "purffle-character-artwork-inventory",
        "schema_version": 1,
        "canvas": {"width": 256, "height": 384},
        "layer_count": 2,
        "layers": [
            {"id": "torso", "image": "parts/torso.png", "visible": visible,
             "effective_opacity": opacity, "composite_op": composite},
            {"id": "head", "image": "parts/head.png", "visible": True,
             "effective_opacity": 1.0, "composite_op": "svg:src-over"},
        ],
    }
    (tmp_path / "artwork-inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
    authoring = {
        "schema_version": 1,
        "width": 360,
        "height": 640,
        "root_position": [0.5, 0.72],
        "nodes": [
            {"id": "torso", "layer_id": "torso", "parent": None, "pivot": [10, 15],
             "z": 0, "keyframes": [{"at": 0}, {"at": 1}]},
            {"id": "head", "layer_id": "head", "parent": "torso", "pivot": [4, 4],
             "attach": [10, 3], "z": 1, "keyframes": [{"at": 0}, {"at": 1}]},
        ],
    }
    (tmp_path / "rig-authoring.json").write_text(json.dumps(authoring), encoding="utf-8")
    return inventory, authoring


def test_builds_render_ready_rig_from_explicit_mapping(tmp_path: Path):
    package(tmp_path)
    output = build_rig_from_inventory(
        tmp_path / "artwork-inventory.json", tmp_path / "rig-authoring.json", tmp_path / "rig.json"
    )
    rig = json.loads(output.read_text(encoding="utf-8"))
    assert rig["schema_version"] == 1
    assert rig["width"] == 360
    assert rig["nodes"][0]["image"] == "parts/torso.png"
    assert rig["nodes"][1]["parent"] == "torso"
    assert rig["nodes"][1]["attach"] == [10, 3]


def test_requires_explicit_pivots_and_parent_attachment(tmp_path: Path):
    _, authoring = package(tmp_path)
    authoring["nodes"][1].pop("attach")
    (tmp_path / "rig-authoring.json").write_text(json.dumps(authoring), encoding="utf-8")
    with pytest.raises(RigAuthoringError, match="attach"):
        build_rig_from_inventory(
            tmp_path / "artwork-inventory.json", tmp_path / "rig-authoring.json", tmp_path / "rig.json"
        )


def test_rejects_missing_parent_and_cycles(tmp_path: Path):
    _, authoring = package(tmp_path)
    authoring["nodes"][1]["parent"] = "missing"
    (tmp_path / "rig-authoring.json").write_text(json.dumps(authoring), encoding="utf-8")
    with pytest.raises(RigAuthoringError, match="padre inexistente"):
        build_rig_from_inventory(
            tmp_path / "artwork-inventory.json", tmp_path / "rig-authoring.json", tmp_path / "rig.json"
        )


def test_rejects_duplicate_layer_assignment(tmp_path: Path):
    _, authoring = package(tmp_path)
    authoring["nodes"][1]["layer_id"] = "torso"
    (tmp_path / "rig-authoring.json").write_text(json.dumps(authoring), encoding="utf-8")
    with pytest.raises(RigAuthoringError, match="más de un nodo"):
        build_rig_from_inventory(
            tmp_path / "artwork-inventory.json", tmp_path / "rig-authoring.json", tmp_path / "rig.json"
        )


@pytest.mark.parametrize("changes, message", [
    ({"visible": False}, "está oculta"),
    ({"effective_opacity": 0.5}, "opacidad distinta"),
    ({"composite_op": "svg:multiply"}, "modo de composición"),
])
def test_rejects_layer_metadata_that_renderer_cannot_reproduce(tmp_path: Path, changes, message):
    inventory, _ = package(tmp_path)
    inventory["layers"][0].update(changes)
    (tmp_path / "artwork-inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
    with pytest.raises(RigAuthoringError, match=message):
        build_rig_from_inventory(
            tmp_path / "artwork-inventory.json", tmp_path / "rig-authoring.json", tmp_path / "rig.json"
        )


def test_refuses_to_overwrite_existing_rig(tmp_path: Path):
    package(tmp_path)
    output = tmp_path / "rig.json"
    output.write_text("approved", encoding="utf-8")
    with pytest.raises(RigAuthoringError, match="ya existe"):
        build_rig_from_inventory(
            tmp_path / "artwork-inventory.json", tmp_path / "rig-authoring.json", output
        )
    assert output.read_text(encoding="utf-8") == "approved"


def test_rejects_asset_path_escape(tmp_path: Path):
    package(tmp_path)
    inventory_path = tmp_path / "artwork-inventory.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory["layers"][0]["image"] = "../outside.png"
    inventory_path.write_text(json.dumps(inventory), encoding="utf-8")
    with pytest.raises(RigAuthoringError, match="Ruta insegura"):
        build_rig_from_inventory(
            inventory_path, tmp_path / "rig-authoring.json", tmp_path / "rig.json"
        )


def test_rejects_output_outside_artwork_package(tmp_path: Path):
    package(tmp_path)
    outside = tmp_path.parent / "outside-rig.json"
    with pytest.raises(RigAuthoringError, match="junto al inventario"):
        build_rig_from_inventory(
            tmp_path / "artwork-inventory.json", tmp_path / "rig-authoring.json", outside
        )
