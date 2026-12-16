import pytest

from purffle_shorts.voice_registry import (
    VoiceRegistryError,
    apply_voice_registry,
    find_voice_registry,
    validate_voice_registry,
)


def test_registry_applies_stable_voice_and_prosody_by_character():
    plan = {"voices": [
        {"character_id": "mara", "voice": "old-voice"},
        {"character_id": "teo", "voice": "old-voice"},
        {"character_id": "extra", "voice": "keep-me"},
    ]}
    registry = {"schema_version": 1, "characters": {
        "mara": {"voice_id": "es-MX-DaliaNeural", "engine": "edge_tts",
                 "locale": "es-MX", "style": "juvenile", "prosody": {"rate": "-4%"}},
        "teo": {"voice_id": "es-MX-JorgeNeural", "engine": "edge_tts",
                "locale": "es-MX", "prosody": {"pitch": "+2Hz"}},
    }}

    result = apply_voice_registry(plan, registry)

    assert result["voices"][0]["voice"] == "es-MX-DaliaNeural"
    assert result["voices"][0]["prosody"] == {"rate": "-4%"}
    assert result["voices"][0]["voice_identity"]["locale"] == "es-MX"
    assert result["voices"][1]["voice"] == "es-MX-JorgeNeural"
    assert result["voices"][2]["voice"] == "keep-me"
    assert plan["voices"][0]["voice"] == "old-voice"


def test_registry_rejects_unsafe_reference_audio_path():
    with pytest.raises(VoiceRegistryError, match="ruta relativa segura"):
        validate_voice_registry({"schema_version": 1, "characters": {
            "mara": {"voice_id": "voice-1", "reference_audio": "../outside.wav"},
        }})


def test_registry_requires_reference_audio_for_chatterbox():
    registry = {"schema_version": 1, "characters": {
        "mara": {"voice_id": "mara-v1", "engine": "chatterbox"},
    }}
    with pytest.raises(VoiceRegistryError, match="no tiene reference_audio"):
        apply_voice_registry({"voices": [{"character_id": "mara"}]}, registry)


def test_registry_passes_chatterbox_voice_identity_and_emotion_settings():
    registry = {"schema_version": 1, "characters": {
        "mara": {"voice_id": "mara-v1", "engine": "chatterbox",
                 "reference_audio": "voice-references/mara.wav",
                 "locale": "es-MX", "exaggeration": 0.72, "cfg_weight": 0.4},
    }}
    result = apply_voice_registry({"voices": [{"character_id": "mara"}]}, registry)
    identity = result["voices"][0]["voice_identity"]
    assert identity["engine"] == "chatterbox"
    assert identity["reference_audio"] == "voice-references/mara.wav"
    assert identity["exaggeration"] == 0.72
    assert identity["cfg_weight"] == 0.4


def test_registry_is_found_at_series_root(tmp_path):
    series = tmp_path / "series" / "sample"
    episode = series / "episodes" / "episode-001" / "production"
    episode.mkdir(parents=True)
    (series / "voice-registry.json").write_text(
        '{"schema_version":1,"characters":{"mara":{"voice_id":"voice"}}}',
        encoding="utf-8",
    )
    assert find_voice_registry(episode / "audio-plan.json") == series / "voice-registry.json"


def test_registry_accepts_and_applies_creator_approved_qwen3_voice_identity():
    registry = {"schema_version": 1, "characters": {
        "mara": {
            "voice_id": "purffle-mara-qwen3-base-v1",
            "engine": "qwen3_tts_cpp",
            "locale": "es-419",
            "reference_audio": "voices/qwen3-tts/references/purffle-mara-qwen-test.wav",
            "reference_text": "¿Por eso aparecen símbolos cuando llueve? Nunca había visto algo así.",
            "seed": 42,
        },
    }}
    result = apply_voice_registry({"voices": [{"character_id": "mara"}]}, registry)
    identity = result["voices"][0]["voice_identity"]
    assert identity["engine"] == "qwen3_tts_cpp"
    assert identity["reference_audio"] == registry["characters"]["mara"]["reference_audio"]
    assert identity["reference_text"] == registry["characters"]["mara"]["reference_text"]
    assert identity["seed"] == 42


def test_qwen3_registry_requires_reference_text_and_fixed_seed():
    base = {
        "voice_id": "mara-v1",
        "engine": "qwen3_tts_cpp",
        "reference_audio": "voices/mara.wav",
        "reference_text": "Una referencia sintética.",
        "seed": 42,
    }
    for key in ("reference_text", "seed"):
        invalid = dict(base)
        invalid.pop(key)
        with pytest.raises(VoiceRegistryError):
            validate_voice_registry({"schema_version": 1, "characters": {"mara": invalid}})


def test_qwen3_registry_takes_precedence_over_legacy_registry(tmp_path):
    series = tmp_path / "series"
    episode = series / "episodes" / "episode-002" / "production"
    episode.mkdir(parents=True)
    legacy = series / "voice-registry.json"
    qwen = series / "qwen3-voice-registry.json"
    legacy.write_text(
        '{"schema_version":1,"characters":{"mara":{"voice_id":"legacy"}}}',
        encoding="utf-8",
    )
    qwen.write_text(
        '{"schema_version":1,"characters":{"mara":{"voice_id":"qwen3","engine":"qwen3_tts_cpp",'
        '"reference_audio":"voices/mara.wav","reference_text":"Referencia exacta.","seed":42}}}',
        encoding="utf-8",
    )
    assert find_voice_registry(episode / "audio-plan.json") == qwen
