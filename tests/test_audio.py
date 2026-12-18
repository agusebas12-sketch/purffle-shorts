"""The soundtrack pass: two-pass loudness normalisation, exact length, music ducking, silence."""

import json
import subprocess
from pathlib import Path

import pytest

from purffle_shorts import ffmpeg
from purffle_shorts.audio import AudioProductionError, validate_audio_manifest
from purffle_shorts.render import mix_audio

from .conftest import needs_ffmpeg

SPEECHLIKE = "{a}*sin(2*PI*210*t)*(0.5+0.5*sin(2*PI*3*t))*gt(sin(2*PI*0.4*t),-0.3)"


def _tone(path, amplitude: float, seconds: float = 12.0):
    expr = SPEECHLIKE.format(a=amplitude)
    subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"aevalsrc='{expr}':s=48000:d={seconds}", str(path)], check=True)
    return path


@needs_ffmpeg
def test_soundtrack_hits_the_loudness_target(settings, tmp_path):
    for amp in (0.03, 0.6):  # a very quiet and a loud voice both end at the target
        voice = _tone(tmp_path / f"v{amp}.wav", amp)
        out = mix_audio(settings.with_overrides(music_volume=0.0), voice, 12.0, None, tmp_path)
        assert abs(ffmpeg.loudness(out) - settings.loudness_lufs) < 0.5
        assert abs(ffmpeg.duration(out) - 12.0) < 0.02


@needs_ffmpeg
def test_soundtrack_with_music_is_padded_and_normalised(settings, tmp_path):
    voice = _tone(tmp_path / "v.wav", 0.2, seconds=8.0)
    music = tmp_path / "m.wav"
    subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=4:c=pink:a=0.2",
                    str(music)], check=True)
    out = mix_audio(settings.with_overrides(music_volume=0.2, loudness_lufs=-16.0), voice, 10.0, music, tmp_path)
    assert abs(ffmpeg.duration(out) - 10.0) < 0.02  # voice padded, short music looped and trimmed
    assert abs(ffmpeg.loudness(out) + 16.0) < 0.5


@needs_ffmpeg
def test_silent_voice_is_left_alone(settings, tmp_path):
    voice = tmp_path / "silent.wav"
    subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                    "-t", "3", str(voice)], check=True)
    out = mix_audio(settings.with_overrides(music_volume=0.0), voice, 4.0, None, tmp_path)
    assert out.name == "mix.wav" and ffmpeg.loudness(out) is None
    assert abs(ffmpeg.duration(out) - 4.0) < 0.02


@needs_ffmpeg
def test_pauses_are_found_where_they_are(tmp_path):
    spans = [(0.3, 2.1), (2.55, 4.9), (5.3, 6.0)]
    expr = "+".join(f"between(t,{a},{b})" for a, b in spans)
    audio = tmp_path / "v.wav"
    subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"aevalsrc='0.3*sin(2*PI*200*t)*({expr})':s=24000:d=7", str(audio)], check=True)
    found = ffmpeg.silences(audio)
    expected = [(0.0, 0.3), (2.1, 2.55), (4.9, 5.3), (6.0, 7.0)]
    assert len(found) == len(expected)
    assert all(abs(a - x) < 0.02 and abs(b - y) < 0.02 for (a, b), (x, y) in zip(found, expected))


@needs_ffmpeg
def test_ffmpeg_reports_progress_while_it_works(tmp_path):
    seen = []
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=6", "-c:v", "libx264", "-preset", "ultrafast",
                str(tmp_path / "p.mp4")], progress=seen.append, duration=6.0)
    assert seen and seen == sorted(seen) and seen[-1] > 0.9


@needs_ffmpeg
def test_cancel_stops_a_running_ffmpeg_at_once(tmp_path):
    import threading
    import time

    import pytest

    from purffle_shorts.utils import CANCEL, Cancelled
    err = []

    def long_job():
        try:
            ffmpeg.run(["-re", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=60", "-f", "null", "-"])
        except Exception as e:
            err.append(e)
    t = threading.Thread(target=long_job)
    t.start()
    time.sleep(0.5)
    t0 = time.time()
    CANCEL.set()
    try:
        t.join(5)
        assert not t.is_alive() and time.time() - t0 < 2
        assert err and isinstance(err[0], Cancelled)
        with pytest.raises(Cancelled):
            ffmpeg.run(["-version"])  # nothing new starts while cancelled
    finally:
        CANCEL.clear()


@needs_ffmpeg
def test_cover_is_the_sharpest_frame_not_a_dark_or_blended_one(tmp_path):
    from purffle_shorts.render import pick_cover
    video = tmp_path / "v.mp4"
    # 0-1.3 s: black; 1.3-3 s: a sharp, colourful test pattern
    subprocess.run([ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x568:r=25:d=3",
                    "-vf", "drawbox=enable='lt(t,1.3)':c=black:t=fill", "-pix_fmt", "yuv420p", str(video)], check=True)
    t = pick_cover(video, tmp_path / "cover.jpg", tmp_path, total=3.0, until=2.8, avoid=[2.0])
    assert 1.3 < t < 2.8 and abs(t - 2.0) >= 0.3
    assert (tmp_path / "cover.jpg").stat().st_size > 1000


@needs_ffmpeg
def test_voice_cache_only_voices_what_changed(settings, tmp_path, monkeypatch):
    from purffle_shorts import tts
    calls = []

    def fake_edge(text, out, s):
        calls.append(text)
        path = out / "voice.wav"
        _tone(path, 0.2, seconds=1.5)
        return path, [tts.Word(w, 0.1 + 0.3 * i, 0.35 + 0.3 * i) for i, w in enumerate(text.split())], "fake-voice"
    monkeypatch.setitem(tts._ENGINE_FUNCS, "edge", fake_edge)
    s = settings.with_overrides(tts_engine="edge")
    lines = [("A", "First line here."), ("B", "Second line here.")]
    a = tts.synthesize_lines(lines, tmp_path / "one", s)
    assert len(calls) == 2
    edited = [("A", "First line here."), ("B", "A brand new second line.")]
    b = tts.synthesize_lines(edited, tmp_path / "two", s)
    assert calls[2:] == ["A brand new second line."]  # the unchanged line came from the cache
    assert [w.text for w in b.words][:3] == [w.text for w in a.words][:3]
    tts.synthesize_lines(lines, tmp_path / "three", s.with_overrides(voice_cache=False))
    assert len(calls) == 5


# Character audio production manifest validation


def test_series_audio_manifest_validates_character_voice_and_dialogue(tmp_path):
    data = {
        "schema_version": 1,
        "characters": {"lira": "es-ES-ElviraNeural"},
        "scenes": [{"duration": 12, "dialogue": [{"character_id": "lira", "text": "No te vayas."}]}],
    }
    prepared = validate_audio_manifest(data, tmp_path)[0]
    assert prepared["duration"] == 12
    assert prepared["scenes"][0]["dialogue"][0]["character_id"] == "lira"


def test_series_audio_manifest_rejects_unknown_speaker(tmp_path):
    data = {"schema_version": 1, "characters": {"lira": "voice"},
            "scenes": [{"duration": 5, "dialogue": [{"character_id": "unknown", "text": "Hola"}]}]}
    with pytest.raises(AudioProductionError, match="sin voz"):
        validate_audio_manifest(data, tmp_path)


def test_series_audio_manifest_rejects_music_path_traversal(tmp_path):
    data = {"schema_version": 1, "characters": {"lira": "voice"},
            "scenes": [{"duration": 5, "dialogue": []}], "music": "../outside.mp3"}
    with pytest.raises(AudioProductionError, match="escapa"):
        validate_audio_manifest(data, tmp_path)


def test_series_audio_manifest_accepts_timed_effects(tmp_path):
    effect = tmp_path / "impact.wav"
    effect.write_bytes(b"audio")
    data = {"schema_version": 1, "characters": {"lira": "voice"},
            "scenes": [{"duration": 5, "dialogue": []}],
            "effects": [{"file": "impact.wav", "at": 2, "volume": 0.5}]}
    assert validate_audio_manifest(data, tmp_path)[0]["effects"][0]["at"] == 2



def test_chatterbox_manifest_accepts_series_root_reference_audio(tmp_path):
    series = tmp_path / "series"
    episode = series / "episodes" / "episode-001" / "production"
    references = series / "voice-references"
    episode.mkdir(parents=True)
    references.mkdir()
    (references / "mara.wav").write_bytes(b"reference")
    data = {
        "schema_version": 1,
        "characters": {"mara": "mara-v1"},
        "voice_reference_root": str(series),
        "voice_configs": {
            "mara": {
                "engine": "chatterbox",
                "model": "multilingual-v3",
                "reference_audio": "voice-references/mara.wav",
                "exaggeration": 0.7,
                "cfg_weight": 0.45,
            }
        },
        "scenes": [{"duration": 5, "dialogue": [{"character_id": "mara", "text": "¡Vamos!"}]}],
    }
    prepared = validate_audio_manifest(data, episode)[0]
    assert prepared["voice_configs"]["mara"]["reference_audio"] == references / "mara.wav"
    assert prepared["voice_configs"]["mara"]["exaggeration"] == 0.7


def test_chatterbox_manifest_rejects_reference_root_outside_series(tmp_path):
    outside = tmp_path.parent / "outside"
    outside.mkdir(exist_ok=True)
    data = {
        "schema_version": 1,
        "characters": {"mara": "mara-v1"},
        "voice_reference_root": str(outside),
        "voice_configs": {"mara": {"engine": "chatterbox", "reference_audio": "mara.wav"}},
        "scenes": [{"duration": 5, "dialogue": [{"character_id": "mara", "text": "¡Vamos!"}]}],
    }
    with pytest.raises(AudioProductionError, match="raíz de la serie"):
        validate_audio_manifest(data, tmp_path)


def test_render_dialogue_audio_writes_measured_per_character_timeline(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from purffle_shorts.audio import render_dialogue_audio

    manifest = tmp_path / "audio-manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": {"mara": "voice-a", "teo": "voice-b"},
        "scenes": [{
            "duration": 8,
            "dialogue": [
                {"character_id": "mara", "text": "Primera frase."},
                {"character_id": "teo", "text": "Segunda frase."},
            ],
        }],
    }), encoding="utf-8")

    async def fake_synthesize(text, voice, destination):
        Path(destination).write_bytes(b"speech-clip")

    def fake_run(command, **kwargs):
        if "-show_entries" in command:
            return SimpleNamespace(returncode=0, stdout="1.5", stderr="")
        Path(command[-1]).write_bytes(b"mixed-audio")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("purffle_shorts.audio.subprocess.run", fake_run)
    timing_path = tmp_path / "audio-timing.json"
    render_dialogue_audio(
        manifest, tmp_path / "episode.mp3", synthesize=fake_synthesize,
        ffmpeg="ffmpeg", ffprobe="ffprobe", timing_output=timing_path,
    )

    timing = json.loads(timing_path.read_text(encoding="utf-8"))
    assert [row["character_id"] for row in timing["dialogue"]] == ["mara", "teo"]
    assert [row["scene_index"] for row in timing["dialogue"]] == [0, 0]
    assert timing["dialogue"][0]["start"] == pytest.approx(1.55)
    assert timing["dialogue"][0]["end"] == pytest.approx(3.05)
    assert timing["dialogue"][1]["start"] == pytest.approx(4.95)
    assert timing["dialogue"][1]["end"] == pytest.approx(6.45)



def test_qwen3_manifest_validates_synthetic_reference_text_seed_and_series_root(tmp_path):
    import wave

    series = tmp_path / "series"
    episode = series / "episodes" / "episode-002" / "production"
    references = series / "voices" / "qwen3-tts" / "references"
    references.mkdir(parents=True)
    episode.mkdir(parents=True)
    reference = references / "mara.wav"
    with wave.open(str(reference), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x00\x00" * 2400)
    data = {
        "schema_version": 1,
        "characters": {"mara": "purffle-mara-qwen3-base-v1"},
        "voice_reference_root": str(series),
        "voice_configs": {
            "mara": {
                "engine": "qwen3_tts_cpp",
                "reference_audio": "voices/qwen3-tts/references/mara.wav",
                "reference_text": "Una referencia sintética aprobada.",
                "seed": 42,
            }
        },
        "scenes": [{"duration": 5, "dialogue": [{"character_id": "mara", "text": "¡Vamos!"}]}],
    }
    prepared = validate_audio_manifest(data, episode)[0]
    config = prepared["voice_configs"]["mara"]
    assert config["reference_audio"] == reference
    assert config["reference_text"] == "Una referencia sintética aprobada."
    assert config["seed"] == 42


def test_qwen3_synthesis_uses_base_icl_without_design_instructions(tmp_path, monkeypatch):
    import wave
    from types import SimpleNamespace

    from purffle_shorts import audio

    binary = tmp_path / "qwen-tts"
    binary.write_text("#!/bin/sh\\nexit 0\\n", encoding="utf-8")
    binary.chmod(0o755)
    model = tmp_path / "base.gguf"
    codec = tmp_path / "codec.gguf"
    model.write_bytes(b"model")
    codec.write_bytes(b"codec")
    reference = tmp_path / "reference.wav"
    with wave.open(str(reference), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\\x00\\x00" * 2400)
    destination = tmp_path / "dialogue.mp3"
    commands = []
    reference_text_seen = []

    monkeypatch.setenv("PURFFLE_QWEN3_TTS_BIN", str(binary))
    monkeypatch.setenv("PURFFLE_QWEN3_TTS_MODEL", str(model))
    monkeypatch.setenv("PURFFLE_QWEN3_TTS_CODEC", str(codec))
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)

    def fake_run(command, **kwargs):
        commands.append((command, kwargs))
        if "--model" in command:
            ref_text_path = Path(command[command.index("--ref-text") + 1])
            reference_text_seen.append(ref_text_path.read_text(encoding="utf-8"))
            wav_path = Path(command[command.index("-o") + 1])
            with wave.open(str(wav_path), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(24000)
                wav.writeframes(b"\\x01\\x00" * 2400)
        else:
            Path(command[-1]).write_bytes(b"mock-mp3")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(audio.subprocess, "run", fake_run)
    audio._synthesize_qwen3_tts(
        "Diálogo nuevo.", destination, reference_audio=reference,
        reference_text="Texto exacto de referencia.", seed=73,
    )
    qwen_command, qwen_kwargs = commands[0]
    assert qwen_kwargs["input"] == "Diálogo nuevo."
    assert "--ref-wav" in qwen_command and "--ref-text" in qwen_command
    assert Path(qwen_command[qwen_command.index("--ref-text") + 1]).name == "dialogue.qwen3-ref.txt"
    assert reference_text_seen == ["Texto exacto de referencia."]
    assert not Path(qwen_command[qwen_command.index("--ref-text") + 1]).exists()
    assert "--instruct" not in qwen_command
    assert qwen_command[qwen_command.index("--seed") + 1] == "73"
    assert destination.read_bytes() == b"mock-mp3"


def test_audio_manifest_validates_music_mix_controls(tmp_path):
    music = tmp_path / "score.wav"
    music.write_bytes(b"original-score")
    data = {
        "schema_version": 1,
        "characters": {"mara": "mara-qwen3"},
        "scenes": [{"duration": 5, "dialogue": []}],
        "music": "score.wav",
        "music_volume": 0.12,
        "music_ducking": True,
    }
    prepared = validate_audio_manifest(data, tmp_path)[0]
    assert prepared["music"] == music
    assert prepared["music_volume"] == pytest.approx(0.12)
    assert prepared["music_ducking"] is True


@pytest.mark.parametrize("value", [-0.1, 1.01, True, "quiet"])
def test_audio_manifest_rejects_invalid_music_volume(tmp_path, value):
    data = {
        "schema_version": 1,
        "characters": {"mara": "mara-qwen3"},
        "scenes": [{"duration": 5, "dialogue": []}],
        "music_volume": value,
    }
    with pytest.raises(AudioProductionError, match="music_volume"):
        validate_audio_manifest(data, tmp_path)[0]


def test_audio_manifest_rejects_non_boolean_music_ducking(tmp_path):
    data = {
        "schema_version": 1,
        "characters": {"mara": "mara-qwen3"},
        "scenes": [{"duration": 5, "dialogue": []}],
        "music_ducking": "yes",
    }
    with pytest.raises(AudioProductionError, match="music_ducking"):
        validate_audio_manifest(data, tmp_path)[0]


@needs_ffmpeg
def test_dialogue_mixes_with_ducked_music_and_preserves_exact_duration(tmp_path):
    from purffle_shorts.audio import render_dialogue_audio

    voice = _tone(tmp_path / "voice-source.wav", 0.2, seconds=2.0)
    music = tmp_path / "score.wav"
    subprocess.run(
        [ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "sine=frequency=110:sample_rate=48000:duration=2", str(music)],
        check=True,
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": {"mara": "mara-qwen3"},
        "scenes": [{"duration": 4, "dialogue": [{"character_id": "mara", "text": "No respondas."}]}],
        "music": "score.wav",
        "music_volume": 0.12,
        "music_ducking": True,
    }), encoding="utf-8")

    async def fake_synthesize(text, voice_id, destination):
        subprocess.run(
            [ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-i", str(voice),
             "-codec:a", "libmp3lame", str(destination)],
            check=True,
        )

    output = render_dialogue_audio(
        manifest, tmp_path / "mixed.mp3", synthesize=fake_synthesize,
        timing_output=tmp_path / "timing.json",
    )
    assert output.is_file() and output.stat().st_size > 0
    assert abs(ffmpeg.duration(output) - 4.0) < 0.03



@needs_ffmpeg
def test_music_ducking_reduces_score_only_during_measured_dialogue(tmp_path):
    import math
    from array import array

    from purffle_shorts.audio import render_dialogue_audio

    silent_voice = tmp_path / "silent-voice.wav"
    subprocess.run(
        [ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "anullsrc=r=48000:cl=mono", "-t", "2", str(silent_voice)],
        check=True,
    )
    music = tmp_path / "continuous-score.wav"
    subprocess.run(
        [ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=48000:duration=4", str(music)],
        check=True,
    )
    manifest = tmp_path / "ducking-manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": {"mara": "mara-qwen3"},
        "scenes": [{
            "duration": 4,
            "dialogue": [{"character_id": "mara", "text": "No respondas."}],
        }],
        "music": music.name,
        "music_volume": 0.5,
        "music_ducking": True,
    }), encoding="utf-8")

    async def fake_synthesize(text, voice_id, destination):
        subprocess.run(
            [ffmpeg.ffmpeg_bin(), "-v", "error", "-y", "-i", str(silent_voice),
             "-codec:a", "libmp3lame", str(destination)],
            check=True,
        )

    output = render_dialogue_audio(
        manifest, tmp_path / "ducked-output.mp3",
        synthesize=fake_synthesize, timing_output=tmp_path / "ducking-timing.json",
    )
    timing = json.loads((tmp_path / "ducking-timing.json").read_text(encoding="utf-8"))
    line = timing["dialogue"][0]
    assert line["character_id"] == "mara"
    assert line["text"] == "No respondas."
    # A 2-second clip in a 4-second scene is centered by the scheduler:
    # one second of lead-in, then the complete spoken interval.
    assert 0.9 <= line["start"] <= 1.1
    assert 2.9 <= line["end"] <= 3.1

    def segment_rms(start, duration=0.25):
        decoded = subprocess.run(
            [ffmpeg.ffmpeg_bin(), "-v", "error", "-i", str(output),
             "-ss", str(start), "-t", str(duration), "-f", "s16le",
             "-acodec", "pcm_s16le", "-ac", "1", "-ar", "48000", "pipe:1"],
            check=True, capture_output=True,
        ).stdout
        samples = array("h")
        samples.frombytes(decoded[:len(decoded) - len(decoded) % samples.itemsize])
        assert samples
        return math.sqrt(sum(sample * sample for sample in samples) / len(samples))

    # Measure clearly outside and inside the actual interval rather than
    # assuming hard-coded offsets that can drift with encoder padding.
    before = segment_rms(max(0.0, line["start"] - 0.5))
    during = segment_rms((line["start"] + line["end"]) / 2 - 0.125)
    after = segment_rms(line["end"] + 0.2)
    assert before > 0 and after > 0
    assert during < before * 0.5
    assert during < after * 0.5

def test_renderer_refuses_to_overwrite_existing_outputs_or_workdir(tmp_path):
    from purffle_shorts.audio import render_dialogue_audio

    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": {"mara": "mara-qwen3"},
        "scenes": [{"duration": 5, "dialogue": []}],
    }), encoding="utf-8")
    output = tmp_path / "existing.mp3"
    output.write_bytes(b"approved")
    with pytest.raises(AudioProductionError, match="no se sobrescribirá"):
        render_dialogue_audio(manifest, output)
    assert output.read_bytes() == b"approved"

 
def test_series_audio_manifest_rejects_shared_character_voice_identity(tmp_path):
    data = {
        "schema_version": 1,
        "characters": {"mara": "same-voice", "teo": "same-voice"},
        "scenes": [{"duration": 5, "dialogue": [
            {"character_id": "mara", "text": "Hola."},
            {"character_id": "teo", "text": "Adiós."},
        ]}],
    }
    with pytest.raises(AudioProductionError, match="voz distinta"):
        validate_audio_manifest(data, tmp_path)


def test_qwen3_manifest_rejects_shared_reference_between_characters(tmp_path):
    import wave
    series = tmp_path / "series"
    episode = series / "episodes" / "episode-001" / "production"
    references = series / "voices"
    references.mkdir(parents=True)
    episode.mkdir(parents=True)
    reference = references / "shared.wav"
    with wave.open(str(reference), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x00\x00" * 2400)
    qwen = {
        "engine": "qwen3_tts_cpp", "reference_audio": "voices/shared.wav",
        "reference_text": "Referencia vocal.", "seed": 42,
    }
    data = {
        "schema_version": 1,
        "characters": {"mara": "mara-v1", "teo": "teo-v1"},
        "voice_reference_root": str(series),
        "voice_configs": {"mara": dict(qwen), "teo": dict(qwen)},
        "scenes": [{"duration": 5, "dialogue": [
            {"character_id": "mara", "text": "Hola."},
            {"character_id": "teo", "text": "Adiós."},
        ]}],
    }
    with pytest.raises(AudioProductionError, match="referencia vocal Qwen3 propia"):
        validate_audio_manifest(data, episode)
