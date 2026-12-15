from __future__ import annotations

import json
from pathlib import Path

from scripts.preflight_series_production import inspect_series


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _episode(root: Path, number: int = 1) -> Path:
    production = root / "episodes" / f"episode-{number:03d}" / "production"
    _write(production / "production.json", {
        "production_status": "planning",
        "publishing_enabled": False,
    })
    _write(production / "asset-manifest.json", {"assets": []})
    _write(production / "motion-manifest.json", {
        "scenes": [
            {
                "scene_number": 1,
                "duration": 15,
                "background": "assets/bg.png",
                "layers": [{"character_id": "mara", "sprite": "assets/mara.png",
                            "variants": {"neutral": "assets/mara-neutral.png",
                                         "talk": "assets/mara-talk.png"}}],
            },
            {"scene_number": 2, "duration": 15, "layers": []},
            {"scene_number": 3, "duration": 15, "layers": []},
        ],
    })
    _write(production / "audio-plan.json", {
        "voices": [{"character_id": "mara", "voice": "voice-1", "status": "unassigned"}],
        "scene_cues": [
            {"scene_number": 1, "dialogue": [{"character_id": "mara", "text": "Hola."}]},
            {"scene_number": 2, "dialogue": []},
            {"scene_number": 3, "dialogue": []},
        ],
    })
    return production


def test_season_audit_reports_missing_real_deliverables_without_side_effects(tmp_path: Path):
    root = tmp_path / "serie"
    _write(root / "voice-registry.json", {
        "schema_version": 1, "characters": {"mara": {"voice_id": "voice-1"}},
    })
    production = _episode(root)
    report = inspect_series(root)
    episode = report["episodes"][0]

    assert report["required_files_present"] is False
    assert episode["package_valid"] is True
    assert episode["duration_seconds"] == 45
    assert episode["dialogue_lines"] == 1
    assert episode["voice_audition_pending"] == ["mara"]
    assert episode["visual_references"] == 4
    assert len(episode["visual_files_missing"]) == 4
    assert episode["audio_manifest_present"] is False
    assert episode["final_video_present"] is False
    assert "no generation" in report["side_effects"]


def test_season_audit_reports_required_files_present_without_claiming_technical_qa(tmp_path: Path):
    root = tmp_path / "serie"
    _write(root / "voice-registry.json", {
        "schema_version": 1, "characters": {"mara": {"voice_id": "voice-1"}},
    })
    production = _episode(root)
    for relative in (
        "assets/bg.png", "assets/mara.png", "assets/mara-neutral.png", "assets/mara-talk.png",
    ):
        path = production / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test-artifact")
    _write(production / "audio-manifest.json", {"schema_version": 1})
    timing = production / "audio-timing.json"
    timing.write_text("{}", encoding="utf-8")
    render = production / "renders" / "episode-short.mp4"
    render.parent.mkdir(parents=True, exist_ok=True)
    render.write_bytes(b"test-video")
    audio = json.loads((production / "audio-plan.json").read_text(encoding="utf-8"))
    audio["voices"][0]["status"] = "approved"
    _write(production / "audio-plan.json", audio)

    report = inspect_series(root)
    assert report["required_files_present"] is True\n    assert report["technical_video_validation"].startswith("not_performed")


def test_season_audit_rejects_unknown_speaker(tmp_path: Path):
    root = tmp_path / "serie"
    _write(root / "voice-registry.json", {
        "schema_version": 1, "characters": {"mara": {"voice_id": "voice-1"}},
    })
    production = _episode(root)
    motion = json.loads((production / "motion-manifest.json").read_text(encoding="utf-8"))
    motion["scenes"][0]["background"] = "../../outside.png"
    _write(production / "motion-manifest.json", motion)
    audio = json.loads((production / "audio-plan.json").read_text(encoding="utf-8"))
    audio["scene_cues"][0]["dialogue"][0]["character_id"] = "unknown"
    _write(production / "audio-plan.json", audio)

    report = inspect_series(root)
    assert report["required_files_present"] is False
    assert report["episodes"][0]["errors"]

\n\ndef test_season_audit_rejects_unsafe_visual_path(tmp_path: Path):
    root = tmp_path / "serie"
    _write(root / "voice-registry.json", {
        "schema_version": 1, "characters": {"mara": {"voice_id": "voice-1"}},
    })
    production = _episode(root)
    motion = json.loads((production / "motion-manifest.json").read_text(encoding="utf-8"))
    motion["scenes"][0]["background"] = "../../outside.png"
    _write(production / "motion-manifest.json", motion)

    report = inspect_series(root)
    assert report["required_files_present"] is False
    assert any("fuera del episodio" in error for error in report["episodes"][0]["errors"])

\n\ndef test_committed_el_ultimo_color_season_packages_are_structurally_ready():
    series_root = (
        Path(__file__).resolve().parents[1]
        / "production"
        / "series"
        / "el-ultimo-color-del-cielo"
    )
    report = inspect_series(series_root)

    assert report["episode_count"] == 5
    assert all(episode["package_valid"] for episode in report["episodes"])
    assert all(episode["duration_seconds"] == 45 for episode in report["episodes"])
    assert all(episode["dialogue_lines"] > 0 for episode in report["episodes"])
    assert all(episode["publishing_enabled"] is False for episode in report["episodes"])
