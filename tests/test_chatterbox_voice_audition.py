import json
from pathlib import Path

import pytest

from scripts import audition_chatterbox_series_voices as audition


def _registry(root: Path) -> dict:
    characters = {}
    for character_id in audition.CHARACTER_LINES:
        reference = root / "voice-references" / f"{character_id}.wav"
        reference.parent.mkdir(parents=True, exist_ok=True)
        reference.write_bytes(b"reference-audio")
        characters[character_id] = {
            "engine": "chatterbox",
            "voice_id": f"{character_id}-latam-v1",
            "model": "multilingual-v3",
            "locale": "es-MX",
            "reference_audio": f"voice-references/{character_id}.wav",
            "exaggeration": 0.55,
            "cfg_weight": 0.45,
        }
    return {"schema_version": 1, "approval_status": "configured_not_auditioned",
            "characters": characters}


def test_load_registry_requires_a_distinct_reference_for_every_character(tmp_path):
    registry = _registry(tmp_path)
    registry["characters"]["madre"]["reference_audio"] = "voice-references/mara.wav"
    path = tmp_path / "voice-registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")

    with pytest.raises(ValueError, match="comparten la misma referencia"):
        audition.load_registry(path)


def test_load_registry_rejects_missing_reference_file(tmp_path):
    registry = _registry(tmp_path)
    (tmp_path / "voice-references" / "ines.wav").unlink()
    path = tmp_path / "voice-registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")

    with pytest.raises(ValueError, match="No existe una referencia"):
        audition.load_registry(path)


def test_chatterbox_auditions_use_each_characters_own_reference(tmp_path, monkeypatch):
    registry = _registry(tmp_path)
    path = tmp_path / "voice-registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")
    loaded, references = audition.load_registry(path)
    calls = []

    def fake_synthesize(text, destination, *, reference_audio, exaggeration, cfg_weight):
        calls.append((text, reference_audio, exaggeration, cfg_weight))
        destination.write_bytes(b"mock-mp3")

    monkeypatch.setattr(audition, "_synthesize_chatterbox", fake_synthesize)
    output = tmp_path / "auditions"
    report = audition.create_auditions(loaded, references, output)

    assert len(report["samples"]) == 8
    assert len(calls) == 8
    assert {call[1] for call in calls} == set(references.values())
    assert len({call[1] for call in calls}) == 4
    assert report["side_effects"]["approved_audio_modified"] is False
    assert report["side_effects"]["uploads_or_publishing"] is False
    assert (output / "audition-report.json").is_file()


def test_audition_refuses_to_overwrite_existing_output(tmp_path):
    registry = _registry(tmp_path)
    path = tmp_path / "voice-registry.json"
    path.write_text(json.dumps(registry), encoding="utf-8")
    loaded, references = audition.load_registry(path)
    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError, match="ya existe"):
        audition.create_auditions(loaded, references, output)

    assert marker.read_text(encoding="utf-8") == "keep"
