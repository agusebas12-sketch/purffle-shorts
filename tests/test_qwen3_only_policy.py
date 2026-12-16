"""Guardrails for Purffle's Qwen3-only production voice policy."""

import json
import wave

import pytest

from purffle_shorts.audio import AudioProductionError, render_dialogue_audio


def _manifest(path, engine=None, reference=None):
    data = {
        "schema_version": 1,
        "characters": {"mara": "purffle-mara"},
        "scenes": [{"duration": 5, "dialogue": [
            {"character_id": "mara", "text": "No voy a rendirme."}
        ]}],
    }
    if engine is not None:
        config = {"engine": engine}
        if reference is not None:
            config.update({
                "reference_audio": reference,
                "reference_text": "Una referencia de voz aprobada.",
                "seed": 42,
            })
        data["voice_configs"] = {"mara": config}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("engine", [None, "edge_tts"])
def test_production_refuses_legacy_or_unspecified_engines_before_render(tmp_path, engine):
    manifest = _manifest(tmp_path / "audio-manifest.json", engine=engine)

    with pytest.raises(AudioProductionError, match="solo utiliza Qwen3-TTS local"):
        render_dialogue_audio(manifest, tmp_path / "episode.mp3")

    assert not (tmp_path / "episode.mp3").exists()
    assert not (tmp_path / "episode-audio-work").exists()


def test_qwen3_failure_is_not_replaced_by_another_tts_engine(tmp_path, monkeypatch):
    import purffle_shorts.audio as audio

    reference = tmp_path / "reference.wav"
    with wave.open(str(reference), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\\x00\\x00" * 240)

    manifest = _manifest(
        tmp_path / "audio-manifest.json",
        engine="qwen3_tts_cpp",
        reference="reference.wav",
    )
    fallback_calls = []

    def fail_qwen(*args, **kwargs):
        raise AudioProductionError("Qwen3 falló deliberadamente en esta prueba.")

    async def forbidden_fallback(*args, **kwargs):
        fallback_calls.append(args)

    monkeypatch.setattr(audio, "_synthesize_qwen3_tts", fail_qwen)
    monkeypatch.setattr(audio, "_synthesize_edge", forbidden_fallback)

    with pytest.raises(AudioProductionError, match="falló deliberadamente"):
        render_dialogue_audio(
            manifest, tmp_path / "episode.mp3", ffmpeg="ffmpeg", ffprobe="ffprobe"
        )

    assert fallback_calls == []
    assert not (tmp_path / "episode.mp3").exists()
