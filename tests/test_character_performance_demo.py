import json
from pathlib import Path

import pytest

from purffle_shorts.motion import validate_manifest
from scripts.create_character_performance_demo import build_character_performance_demo


def test_performance_demo_builds_multibeat_scene(tmp_path: Path):
    package = build_character_performance_demo(tmp_path / "performance", render=False)
    rig = json.loads((package / "rig.json").read_text(encoding="utf-8"))
    manifest = json.loads((package / "performance-motion.json").read_text(encoding="utf-8"))
    width, height, fps, scenes = validate_manifest(manifest, package)
    nodes = {node["id"]: node for node in rig["nodes"]}

    assert (width, height, fps) == (360, 640, 12)
    assert len(scenes) == 1
    assert len(nodes["legs"]["actions"]) == 2
    assert nodes["head"]["actions"]
    assert nodes["hair_front"]["follow_through"]["strength"] == 0.8
    assert nodes["eyes"]["state_keyframes"][1]["state"] == "surprised"
    assert len(manifest["scenes"][0]["camera"]["keyframes"]) >= 4
    report = json.loads((package / "review" / "review-report.json").read_text(encoding="utf-8"))
    assert report["motion_detected"] is True
    assert report["quality_assessment"] == "requires_human_review"
    assert (package / "review" / "contact-sheet.png").is_file()


def test_performance_demo_refuses_nonempty_output(tmp_path: Path):
    package = tmp_path / "performance"
    package.mkdir()
    marker = package / "keep.txt"
    marker.write_text("untouched", encoding="utf-8")
    with pytest.raises(FileExistsError, match="no se sobrescriben"):
        build_character_performance_demo(package, render=False)
    assert marker.read_text(encoding="utf-8") == "untouched"
