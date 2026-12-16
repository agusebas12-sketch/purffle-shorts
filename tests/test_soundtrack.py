 # isort: skip_file
import json
import shutil
import subprocess

import pytest

from purffle_shorts.soundtrack import mix_approved_dialogue


FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG or not FFPROBE, reason="FFmpeg/FFprobe required")


@needs_ffmpeg
def test_mix_approved_dialogue_preserves_master_duration_and_does_not_mutate_inputs(tmp_path):
        voice = tmp_path / "approved-dialogue.wav"
    music = tmp_path / "score.wav"
    effect = tmp_path / "effect.wav"
    for path, frequency, duration in (
        (voice, 330, 4.0), (music, 110, 4.0), (effect, 880, 0.5),
    ):
        subprocess.run(
            [FFMPEG, "-v", "error", "-f", "lavfi", "-i",
             f"sine=frequency={frequency}:sample_rate=48000:duration={duration}",
             "-c:a", "pcm_s16le", str(path)],
            check=True,
        )
    timing = tmp_path / "timing.json"
    timing.write_text(json.dumps({
        "duration": 4.0,
        "scenes": [{"scene_index": 0, "start": 0.0, "duration": 4.0}],
        "dialogue": [{"scene_index": 0, "character_id": "mara", "start": 0.5, "end": 2.5}],
    }))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": {"mara": "approved-qwen3"},
        "scenes": [{"duration": 4.0, "dialogue": [
            {"character_id": "mara", "text": "No respondas."}
        ]}],
        "music": "score.wav",
        "music_volume": 0.12,
        "music_ducking": True,
        "effects": [{"file": "effect.wav", "at": 2.8, "volume": 0.3}],
    }))
    voice_before = voice.read_bytes()
    output = tmp_path / "fullmix.mp3"
    result = mix_approved_dialogue(voice, timing, manifest, output)
    assert result.is_file() and result.stat().st_size > 0
    assert voice.read_bytes() == voice_before
    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(output)],
        capture_output=True, text=True, check=True,
    )
    assert abs(float(probe.stdout.strip()) - 4.0) < 0.08
    with pytest.raises(Exception, match="no se sobrescribirá"):
        mix_approved_dialogue(voice, timing, manifest, output)
