import json
from pathlib import Path


SERIES = (
    Path(__file__).resolve().parents[1]
    / "production"
    / "series"
    / "el-ultimo-color-del-cielo"
)
CHARACTERS = ("mara", "teo", "ines", "madre")


def test_season_voice_registry_assigns_a_distinct_voice_to_every_character():
    registry = json.loads((SERIES / "voice-registry.json").read_text(encoding="utf-8"))
    voices = {
        character: registry["characters"][character]["voice_id"]
        for character in CHARACTERS
    }

    assert len(set(voices.values())) == len(CHARACTERS)


def test_all_five_episode_audio_plans_match_the_stable_voice_registry():
    registry = json.loads((SERIES / "voice-registry.json").read_text(encoding="utf-8"))
    expected = {
        character: registry["characters"][character]["voice_id"]
        for character in CHARACTERS
    }

    for episode_number in range(1, 6):
        plan_path = (
            SERIES
            / "episodes"
            / f"episode-{episode_number:03d}"
            / "production"
            / "audio-plan.json"
        )
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        actual = {
            voice["character_id"]: voice["voice"]
            for voice in plan["voices"]
            if voice["character_id"] in CHARACTERS
        }
        assert actual == expected
