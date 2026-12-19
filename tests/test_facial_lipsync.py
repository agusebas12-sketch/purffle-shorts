import pytest

from purffle_shorts.facial_lipsync import (
    FacialLipSyncError,
    build_spanish_viseme_timeline,
)


def test_builds_spanish_visemes_for_real_audio_duration():
    cues = build_spanish_viseme_timeline("Hola, mundo. Me llamo Sophia.", 8.0)
    assert cues
    assert {cue["viseme"] for cue in cues} >= {"O", "A", "M", "L"}
    assert cues[0]["start"] >= 0
    assert cues[-1]["end"] <= 8.0
    assert all(cue["start"] < cue["end"] for cue in cues)
    assert all(cues[index]["start"] >= cues[index - 1]["end"] for index in range(1, len(cues)))


def test_measured_word_timestamps_anchor_visemes_to_speech():
    cues = build_spanish_viseme_timeline(
        "Hola mundo",
        3.0,
        word_timings=[
            {"word": "Hola", "start": 0.4, "end": 1.1},
            {"word": "mundo", "start": 1.45, "end": 2.3},
        ],
    )
    assert cues[0]["start"] == 0.4
    assert cues[-1]["end"] == 2.3
    assert any(cue["start"] >= 1.45 and cue["viseme"] == "M" for cue in cues)


@pytest.mark.parametrize(
    ("text", "duration", "timings"),
    [
        ("", 2.0, None),
        ("Hola", 0.0, None),
        ("Hola mundo", 2.0, [{"word": "Hola", "start": 0.2, "end": 0.8}]),
        ("Hola mundo", 2.0, [
            {"word": "Hola", "start": 0.9, "end": 1.2},
            {"word": "mundo", "start": 0.4, "end": 0.8},
        ]),
        ("Hola mundo", 2.0, [
            {"word": "Adios", "start": 0.2, "end": 0.8},
            {"word": "mundo", "start": 0.9, "end": 1.2},
        ]),
    ],
)
def test_rejects_invalid_transcript_or_word_alignment(text, duration, timings):
    with pytest.raises(FacialLipSyncError):
        build_spanish_viseme_timeline(text, duration, word_timings=timings)


def test_punctuation_and_silent_h_are_handled():
    cues = build_spanish_viseme_timeline("Ah, hola.", 2.5)
    assert all(cue["viseme"] != "H" for cue in cues)
    assert cues[-1]["end"] <= 2.5
