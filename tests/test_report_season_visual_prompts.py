import json
from pathlib import Path

import pytest

from scripts.report_season_visual_prompts import ReportError, build_report


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _asset(asset_id: str, path: str, *, kind: str, character_id: str | None = None) -> dict:
    return {
        "asset_id": asset_id,
        "suggested_path": path,
        "kind": kind,
        "character_id": character_id,
        "status": "needed",
        "provenance": "prompt_only_no_image_generated",
        "prompt": "A sufficiently detailed original visual prompt. " * 4,
    }


def test_report_selects_motion_background_and_canonical_speakers_only(tmp_path):
    production = tmp_path / "episodes/episode-001/production"
    _write(production / "asset-manifest.json", {
        "characters": [
            _asset("character-mara-sprite", "assets/mara.png", kind="transparent_character_sprite", character_id="mara"),
            _asset("character-mara-neutral-sprite", "assets/mara-neutral.png", kind="transparent_character_sprite", character_id="mara"),
            _asset("character-teo-sprite", "assets/teo.png", kind="transparent_character_sprite", character_id="teo"),
        ],
        "scenes": [_asset("bg-1", "assets/bg.png", kind="background")],
    })
    _write(production / "screenplay.json", {"scenes": [{"dialogue": [
        {"character_id": "mara", "text": "Hola"}, {"character_id": "mara", "text": "Adiós"}
    ]}]})
    _write(production / "motion-manifest.json", {"scenes": [
        {"background": "assets/bg.png", "layers": []}
    ]})

    report = build_report(tmp_path)
    assert report["selected_asset_count"] == 2
    selected = report["episodes"][0]["assets"]
    assert [item["asset_id"] for item in selected] == ["bg-1", "character-mara-sprite"]
    assert all(item["prompt"] for item in selected)
    assert "read-only" in report["side_effects"]


def test_report_fails_closed_when_canonical_speaker_sprite_is_missing(tmp_path):
    production = tmp_path / "episodes/episode-001/production"
    _write(production / "asset-manifest.json", {
        "characters": [],
        "scenes": [_asset("bg-1", "assets/bg.png", kind="background")],
    })
    _write(production / "screenplay.json", {"scenes": [{"dialogue": [
        {"character_id": "mara", "text": "Hola"}
    ]}]})
    _write(production / "motion-manifest.json", {"scenes": [
        {"background": "assets/bg.png", "layers": []}
    ]})

    with pytest.raises(ReportError, match="sprite canónico"):
        build_report(tmp_path)


def test_report_rejects_duplicate_asset_paths(tmp_path):
    production = tmp_path / "episodes/episode-001/production"
    duplicate = _asset("bg-2", "assets/bg.png", kind="background")
    _write(production / "asset-manifest.json", {
        "characters": [],
        "scenes": [
            _asset("bg-1", "assets/bg.png", kind="background"),
            duplicate,
        ],
    })
    _write(production / "screenplay.json", {"scenes": []})
    _write(production / "motion-manifest.json", {"scenes": []})

    with pytest.raises(ReportError, match="suggested_path"):
        build_report(tmp_path)


SERIES = Path(__file__).parents[1] / "production/series/el-ultimo-color-del-cielo"


def test_real_season_has_exact_minimum_visual_prompt_coverage():
    report = build_report(SERIES)
    assert report["episode_count"] == 5
    assert [episode["selected_count"] for episode in report["episodes"]] == [5, 6, 7, 7, 6]
    assert report["selected_asset_count"] == 31
    assert all(asset["prompt"] for episode in report["episodes"] for asset in episode["assets"])
