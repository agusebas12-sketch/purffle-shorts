import json
from pathlib import Path


SERIES = Path(__file__).parents[1] / "production/series/el-ultimo-color-del-cielo"
IDENTITY_MARKERS = {
    "mara": ("short black hair", "blue streak", "amber eyes", "dark navy technical repair jacket"),
    "teo": ("chestnut-brown hair", "green eyes", "burgundy hoodie"),
    "ines": ("silver hair", "round glasses", "olive-green coat"),
    "madre": ("long dark hair", "silver streak"),
}


def test_facial_variants_preserve_canonical_character_identity():
    manifests = sorted(SERIES.glob("episodes/episode-*/production/asset-manifest.json"))
    assert len(manifests) == 5

    checked = 0
    for manifest_path in manifests:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = data.get("characters", [])
        for item in entries:
            state = item.get("facial_state")
            if state not in {"neutral", "talk"}:
                continue
            character_id = item.get("character_id")
            prompt = item.get("prompt", "").casefold()
            assert character_id in IDENTITY_MARKERS, (
                f"{manifest_path}: unexpected facial-variant character {character_id}"
            )
            for marker in IDENTITY_MARKERS[character_id]:
                assert marker in prompt, (
                    f"{manifest_path}: {character_id}/{state} is missing canonical marker {marker!r}"
                )
            checked += 1

    assert checked > 0
