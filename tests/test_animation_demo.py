from pathlib import Path

import pytest

from purffle_shorts.animation_demo import build_demo_package
from purffle_shorts.motion import validate_manifest
import json


def test_synthetic_animation_demo_builds_valid_moving_rig(tmp_path: Path):
    package = build_demo_package(tmp_path / "demo", render=False)
    manifest = json.loads((package / "motion.json").read_text(encoding="utf-8"))
    width, height, fps, scenes = validate_manifest(manifest, package)

    assert (width, height, fps) == (320, 480, 12)
    assert len(scenes) == 1
    assert len(scenes[0]["layers"][0]["rig"]["nodes"]) == 9
    assert all((package / name).is_file() for name in (
        "background.png", "torso.png", "head.png", "upper_arm.png",
        "forearm.png", "leg.png", "hair.png",
    ))


def test_demo_never_overwrites_existing_assets(tmp_path: Path):
    package = tmp_path / "demo"
    package.mkdir()
    existing = package / "motion.json"
    existing.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError, match="no se sobrescribirá"):
        build_demo_package(package, render=False)
    assert existing.read_text(encoding="utf-8") == "keep"
