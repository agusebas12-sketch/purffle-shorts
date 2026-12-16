import wave

import pytest

from purffle_shorts.original_score import DURATION, SAMPLE_RATE, generate_e001_soundtrack


def test_e001_score_generator_creates_original_stereo_pcm_assets(tmp_path):
    assets = generate_e001_soundtrack(tmp_path / "score-v1")
    assert set(assets) == {
        "music", "radio_tuning", "radio_lock", "photo_reveal",
        "coordinate_pulse", "threshold_whoosh",
    }
    with wave.open(str(assets["music"]), "rb") as audio:
        assert audio.getnchannels() == 2
        assert audio.getsampwidth() == 2
        assert audio.getframerate() == SAMPLE_RATE
        assert audio.getnframes() == round(SAMPLE_RATE * DURATION)
    for key, path in assets.items():
        assert path.stat().st_size > 44
        with wave.open(str(path), "rb") as audio:
            assert audio.getnchannels() == 2
            assert audio.getsampwidth() == 2
            assert audio.getframerate() == SAMPLE_RATE


def test_e001_score_generator_never_overwrites_existing_directory(tmp_path):
    target = tmp_path / "existing"
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("preserve")
    with pytest.raises(FileExistsError, match="Refusing to reuse"):
        generate_e001_soundtrack(target)
    assert sentinel.read_text() == "preserve"
