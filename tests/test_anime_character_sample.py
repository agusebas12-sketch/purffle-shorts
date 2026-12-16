from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.rigging import prepare_rig, render_rig_frame
from scripts.create_anime_character_sample import build_sample_package
from scripts.render_character_rig_review import build_character_review


def test_anime_sample_generates_separate_transparent_parts_and_expression_variants(tmp_path: Path):
    root = build_sample_package(tmp_path / "anime-sample", render=False)
    rig = json.loads((root / "rig.json").read_text(encoding="utf-8"))
    assert len(rig["nodes"]) >= 12
    assert sum(node["parent"] is None for node in rig["nodes"]) == 1
    eyes = next(node for node in rig["nodes"] if node["id"] == "eyes")
    mouth = next(node for node in rig["nodes"] if node["id"] == "mouth")
    assert set(eyes["variants"]) == {"neutral", "happy", "surprised", "angry"}
    assert set(mouth["variants"]) == {"neutral", "smile", "open"}
    for node in rig["nodes"]:
        with Image.open(root / node["image"]) as image:
            assert image.mode == "RGBA"
            assert image.getchannel("A").getextrema()[0] == 0
    rendered = render_rig_frame(prepare_rig(rig, root), 0.5)
    bounds = rendered.getchannel("A").getbbox()
    assert bounds is not None
    left, top, right, bottom = bounds
    assert 0 <= left < right <= 360
    assert 0 <= top < bottom <= 640
    assert bottom > 500, "The complete lower body should be visible in frame."


def test_anime_sample_renders_a_real_review_video_when_ffmpeg_is_available(tmp_path: Path):
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg is required for the local MP4 integration test.")
    root = build_sample_package(tmp_path / "anime-sample", render=False)
    output = build_character_review(
        root / "rig.json", "background.png", root / "review", duration=1.0, fps=12
    )
    video = output / "character-review.mp4"
    report = json.loads((output / "review-report.json").read_text(encoding="utf-8"))
    assert video.is_file() and video.stat().st_size > 0
    assert (output / "contact-sheet.png").is_file()
    assert report["motion_detected"] is True
    assert report["quality_assessment"] == "requires_human_review"
