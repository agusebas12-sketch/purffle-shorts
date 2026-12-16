import json
from pathlib import Path

SERIES = (
    Path(__file__).resolve().parents[1]
    / "production"
    / "series"
    / "el-ultimo-color-del-cielo"
)
PROFILE = SERIES / "qwen3-tts-production-voice-profiles.json"
CHARACTERS = ("mara", "teo", "ines", "madre")


def test_qwen3_voice_profiles_cover_the_four_approved_characters():
    data = json.loads(PROFILE.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert set(CHARACTERS) <= set(data["characters"])
    assert data["status"] == "production_voices_approved_by_creator"
    assert data["consistency_audition_status"] == "rejected_not_used"
    assert data["production_engine"]["mode"] == "Base_ICL"
    assert data["production_engine"]["model_sha256"] == "ea393ebaf2167ea23ce9fc18b093822851358a950d7075cd47ab4f6ce23e887d"


def test_voice_profiles_use_distinct_fixed_seeds_and_two_consistency_lines():
    data = json.loads(PROFILE.read_text(encoding="utf-8"))
    characters = data["characters"]
    seeds = [characters[name]["seed"] for name in CHARACTERS]
    assert len(set(seeds)) == len(CHARACTERS)
    for name in CHARACTERS:
        assert characters[name]["prompt"].strip()
        assert len(characters[name]["consistency_lines"]) == 2


def test_model_and_codec_checksums_are_pinned():
    data = json.loads(PROFILE.read_text(encoding="utf-8"))
    engine = data["engine"]
    assert engine["model_sha256"] == "7605ed0cc5e72059f27468c27f70c070e05d1cc0c7b1c76bfb9cba717a59eee3"
    assert engine["codec_sha256"] == "cf3788b4d50aaa665fb6e57c170396aae03a3555fea52d2b5d0cda902d658039"
