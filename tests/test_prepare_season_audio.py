import json
from pathlib import Path

from scripts.prepare_season_audio import prepare_episode


def _episode(tmp_path: Path, name: str = "episode-002") -> Path:
    series = tmp_path / "series"
    production = series / "episodes" / name / "production"
    production.mkdir(parents=True)
    (series / "voice-registry.json").write_text(json.dumps({
        "schema_version": 1,
        "locale": "es-MX",
        "characters": {
            "mara": {
                "voice_id": "es-MX-DaliaNeural",
                "engine": "edge_tts",
                "locale": "es-MX",
                "prosody": {"rate": "-4%", "pitch": "+0Hz", "volume": "+0%"},
            }
        },
    }), encoding="utf-8")
    (production / "audio-plan.json").write_text(json.dumps({
        "voices": [{"character_id": "mara", "voice": "es-MX-DaliaNeural"}],
        "scene_cues": [{
            "scene_number": 1,
            "dialogue": [{"character_id": "mara", "text": "Prueba de diálogo."}],
        }],
    }), encoding="utf-8")
    (production / "motion-manifest.json").write_text(json.dumps({
        "scenes": [{"scene_number": 1, "duration": 45}],
    }), encoding="utf-8")
    return production.parent


def test_dry_run_prepares_manifest_without_writing(tmp_path):
    episode = _episode(tmp_path)
    result = prepare_episode(episode)
    assert result["status"] == "ready_dry_run"
    assert result["dialogue_lines"] == 1
    assert result["characters"]["mara"] == "es-MX-DaliaNeural"
    assert result["synthesis_performed"] is False
    assert not (episode / "production" / "audio-manifest.json").exists()


def test_write_creates_only_audio_manifest(tmp_path):
    episode = _episode(tmp_path)
    result = prepare_episode(episode, write=True)
    output = episode / "production" / "audio-manifest.json"
    assert result["status"] == "created"
    assert output.is_file()
    assert result["synthesis_performed"] is False


def test_episode_001_is_always_protected(tmp_path):
    episode = _episode(tmp_path, "episode-001")
    output = episode / "production" / "audio-manifest.json"
    output.write_text('{"approved": true}', encoding="utf-8")
    result = prepare_episode(episode, write=True)
    assert result["status"] == "protected"
    assert json.loads(output.read_text(encoding="utf-8")) == {"approved": True}
