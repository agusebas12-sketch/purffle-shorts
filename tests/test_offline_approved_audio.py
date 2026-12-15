from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from purffle_shorts.series_production import SeriesProductionError, produce_episode


def _package(root: Path) -> None:
    (root / "asset-manifest.json").write_text(
        json.dumps({"schema_version": 1, "characters": [], "scenes": []}), encoding="utf-8",
    )
    (root / "audio-plan.json").write_text(json.dumps({
        "voices": [{"character_id": "mara", "status": "unassigned"}],
        "scene_cues": [{"scene_number": 1, "dialogue": [
            {"character_id": "mara", "text": "No voy a rendirme."},
        ]}],
    }), encoding="utf-8")
    (root / "motion-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "width": 720,
        "height": 1280,
        "fps": 24,
        "scenes": [{
            "scene_number": 1,
            "duration": 30,
            "background": "assets/scenes/scene.png",
            "layers": [],
        }],
    }), encoding="utf-8")
    background = root / "assets" / "scenes" / "scene.png"
    background.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), "navy").save(background)


def test_reuses_approved_audio_and_timing_without_synthesis_or_mutation(tmp_path: Path, monkeypatch):
    _package(tmp_path)
    audio_file = tmp_path / "approved-v2.mp3"
    audio_bytes = b"approved-v2-audio"
    audio_file.write_bytes(audio_bytes)
    timing_file = tmp_path / "approved-v2-timing.json"
    timing_data = {
        "duration": 30.5,
        "scenes": [{"scene_index": 0, "original_duration": 30.0, "duration": 30.5, "start": 0.0}],
        "dialogue": [{"scene_index": 0, "character_id": "mara", "start": 1.0, "end": 3.0}],
    }
    timing_bytes = (json.dumps(timing_data) + "\n").encode()
    timing_file.write_bytes(timing_bytes)

    import purffle_shorts.audio as audio
    import purffle_shorts.ffmpeg as media_ffmpeg
    import purffle_shorts.motion as motion
    import purffle_shorts.series_production as production

    muxed = {}

    def fake_motion(manifest, output):
        data = json.loads(Path(manifest).read_text(encoding="utf-8"))
        assert data["scenes"][0]["duration"] == 30.5
        Path(output).write_bytes(b"silent-video")
        return Path(output)

    def unexpected_synthesis(*args, **kwargs):
        raise AssertionError("El audio aprobado no debe sintetizarse otra vez.")

    def fake_mux(command, **kwargs):
        muxed["command"] = command
        Path(command[-1]).write_bytes(b"final-mp4")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(motion, "render_motion_manifest", fake_motion)
    monkeypatch.setattr(audio, "render_dialogue_audio", unexpected_synthesis)
    monkeypatch.setattr(production.shutil, "which", lambda _: "ffmpeg")
    monkeypatch.setattr(production.subprocess, "run", fake_mux)
    monkeypatch.setattr(media_ffmpeg, "probe", lambda _: {
        "duration": 30.5, "video_duration": 30.5, "audio_duration": 30.5,
        "width": 720, "height": 1280, "has_audio": True, "has_video": True,
    })

    output = tmp_path / "renders" / "episode-short.mp4"
    result = produce_episode(
        tmp_path, output, audio_file=audio_file, timing_file=timing_file,
    )

    assert result.read_bytes() == b"final-mp4"
    assert str(audio_file) in muxed["command"]
    assert audio_file.read_bytes() == audio_bytes
    assert timing_file.read_bytes() == timing_bytes
    assert not list(tmp_path.glob(".audio-render-*.json"))
    assert not list(tmp_path.glob(".audio-timing-*.json"))
    assert not list((tmp_path / "renders").glob("*.mp3"))


def test_approved_audio_requires_its_timing_file(tmp_path: Path):
    _package(tmp_path)
    audio_file = tmp_path / "approved.mp3"
    audio_file.write_bytes(b"audio")
    with pytest.raises(SeriesProductionError, match="indicar juntos"):
        produce_episode(tmp_path, tmp_path / "out.mp4", audio_file=audio_file)


def test_approved_audio_must_exist_and_is_never_created_by_preflight(tmp_path: Path):
    _package(tmp_path)
    missing_audio = tmp_path / "missing.mp3"
    timing_file = tmp_path / "timing.json"
    timing_file.write_text(json.dumps({"duration": 30, "scenes": [{}], "dialogue": []}), encoding="utf-8")
    with pytest.raises(SeriesProductionError, match="no existe o está vacío"):
        produce_episode(
            tmp_path, tmp_path / "out.mp4",
            audio_file=missing_audio, timing_file=timing_file,
        )
    assert not missing_audio.exists()
