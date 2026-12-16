from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from scripts.render_character_rig_review import build_character_review


def _package(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (160, 240), "#26364a").save(root / "background.png")
    Image.new("RGBA", (40, 90), (190, 80, 90, 255)).save(root / "torso.png")
    Image.new("RGBA", (30, 30), (230, 190, 150, 255)).save(root / "head.png")
    rig = {
        "schema_version": 1,
        "width": 160,
        "height": 240,
        "root_position": [0.5, 0.55],
        "nodes": [
            {
                "id": "torso", "parent": None, "image": "torso.png",
                "pivot": [20, 45], "z": 0,
                "keyframes": [{"at": 0, "rotation": -4}, {"at": 1, "rotation": 4}],
            },
            {
                "id": "head", "parent": "torso", "image": "head.png",
                "pivot": [15, 25], "attach": [20, 8], "z": 1,
                "keyframes": [{"at": 0, "rotation": -8}, {"at": 1, "rotation": 8}],
            },
        ],
    }
    path = root / "rig.json"
    path.write_text(json.dumps(rig), encoding="utf-8")
    return path


def test_character_review_exports_mp4_contact_sheet_and_report(tmp_path: Path):
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg is required for the local MP4 integration test.")
    rig = _package(tmp_path / "artwork")
    output = build_character_review(
        rig, "background.png", tmp_path / "artwork" / "review", duration=0.5, fps=12
    )
    assert (output / "character-review.mp4").stat().st_size > 0
    assert (output / "contact-sheet.png").stat().st_size > 0
    report = json.loads((output / "review-report.json").read_text(encoding="utf-8"))
    assert report["motion_detected"] is True
    assert report["quality_assessment"] == "requires_human_review"
    assert not (rig.parent / ".purffle-character-review.motion.json").exists()


def test_character_review_refuses_to_overwrite_results(tmp_path: Path):
    rig = _package(tmp_path / "artwork")
    output = rig.parent / "review"
    output.mkdir()
    (output / "contact-sheet.png").write_text("approved", encoding="utf-8")
    with pytest.raises(FileExistsError, match="vacía"):
        build_character_review(rig, "background.png", output)
    assert (output / "contact-sheet.png").read_text(encoding="utf-8") == "approved"


def test_character_review_rejects_background_path_escape(tmp_path: Path):
    rig = _package(tmp_path / "artwork")
    with pytest.raises(ValueError, match="Ruta insegura"):
        build_character_review(rig, "../outside.png", rig.parent / "review")


def test_character_review_rejects_static_artifact_as_motion_proof(tmp_path: Path):
    rig = _package(tmp_path / "artwork")
    data = json.loads(rig.read_text(encoding="utf-8"))
    for node in data["nodes"]:
        node["keyframes"] = [{"at": 0, "rotation": 0}, {"at": 1, "rotation": 0}]
    rig.write_text(json.dumps(data), encoding="utf-8")
    output = build_character_review(
        rig, "background.png", rig.parent / "review", duration=0.5, fps=12
    )
    report = json.loads((output / "review-report.json").read_text(encoding="utf-8"))
    assert report["motion_detected"] is False
    assert report["quality_assessment"] == "requires_human_review"
