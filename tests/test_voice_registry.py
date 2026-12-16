import pytest

from purffle_shorts.voice_registry import (
    VoiceRegistryError,
    apply_voice_registry,
    find_voice_registry,
    validate_voice_registry,
)


def _identity(character="mara"):
    return {
        "voice_id": f"purffle-{character}-qwen3-base-v1",
        "engine": "qwen3_tts_cpp",
        "locale": "es-419",
        "reference_audio": f"voices/qwen3-tts/references/{character}.wav",
        "reference_text": "Referencia sintética exacta.",
        "seed": 42,
    }


def test_registry_applies_creator_approved_qwen3_identity_without_mutating_plan():
    plan = {"voices": [{"character_id": "mara", "voice": "old-voice"}]}
    registry = {"schema_version": 1, "characters": {"mara": _identity()}}
    result = apply_voice_registry(plan, registry)
    identity = result["voices"][0]["voice_identity"]
    assert identity["engine"] == "qwen3_tts_cpp"
    assert identity["reference_audio"] == _identity()["reference_audio"]
    assert identity["reference_text"] == "Referencia sintética exacta."
    assert identity["seed"] == 42
    assert plan["voices"][0]["voice"] == "old-voice"


def test_registry_rejects_every_non_qwen_engine():
    for engine in ("edge_tts", "chatterbox", None):
        row = _identity()
        row["engine"] = engine
        with pytest.raises(VoiceRegistryError, match="solo admite Qwen3-TTS local"):
            validate_voice_registry({"schema_version": 1, "characters": {"mara": row}})


def test_registry_rejects_unsafe_reference_audio_path():
    row = _identity()
    row["reference_audio"] = "../outside.wav"
    with pytest.raises(VoiceRegistryError, match="ruta relativa segura"):
        validate_voice_registry({"schema_version": 1, "characters": {"mara": row}})


def test_qwen3_registry_requires_reference_text_and_fixed_seed():
    for key in ("reference_text", "seed"):
        row = _identity()
        row.pop(key)
        with pytest.raises(VoiceRegistryError):
            validate_voice_registry({"schema_version": 1, "characters": {"mara": row}})


def test_registry_is_found_at_series_root_only_for_qwen3(tmp_path):
    series = tmp_path / "series" / "sample"
    episode = series / "episodes" / "episode-001" / "production"
    episode.mkdir(parents=True)
    (series / "voice-registry.json").write_text(
        '{"schema_version":1,"characters":{"mara":{"voice_id":"legacy"}}}',
        encoding="utf-8",
    )
    assert find_voice_registry(episode / "audio-plan.json") is None
    qwen = series / "qwen3-voice-registry.json"
    qwen.write_text(
        '{"schema_version":1,"characters":{"mara":'
        '{"voice_id":"qwen3","engine":"qwen3_tts_cpp",'
        '"reference_audio":"voices/mara.wav","reference_text":"Referencia exacta.","seed":42}}}',
        encoding="utf-8",
    )
    assert find_voice_registry(episode / "audio-plan.json") == qwen
