import json
import pathlib

SERIES = pathlib.Path(__file__).parents[1] / "production/series/el-ultimo-color-del-cielo"


def _read(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_season_visual_manifests_cover_dialogue_and_motion_assets():
    manifests = sorted(SERIES.glob("episodes/episode-*/production/asset-manifest.json"))
    assert len(manifests) == 5

    for asset_manifest_path in manifests:
        production = asset_manifest_path.parent
        episode = production.parent.name
        assets = _read(asset_manifest_path)
        screenplay = _read(production / "screenplay.json")
        motion = _read(production / "motion-manifest.json")

        character_assets = assets.get("characters", [])
        scene_assets = assets.get("scenes", [])
        declared = character_assets + scene_assets
        declared_by_path = {item.get("suggested_path"): item for item in declared}

        assert len(declared_by_path) == len(declared), f"{episode}: duplicate or empty asset path"
        assert len({item.get("asset_id") for item in declared}) == len(declared), (
            f"{episode}: duplicate or empty asset_id"
        )
        for item in declared:
            assert item.get("asset_id"), f"{episode}: asset without asset_id"
            assert item.get("suggested_path"), f"{episode}/{item['asset_id']}: missing path"
            assert isinstance(item.get("prompt"), str) and len(item["prompt"].strip()) >= 100, (
                f"{episode}/{item['asset_id']}: missing or incomplete prompt"
            )

        dialogue_speakers = {
            line.get("character_id")
            for scene in screenplay.get("scenes", [])
            for line in scene.get("dialogue", [])
            if line.get("character_id")
        }
        motion_layers = [
            layer
            for scene in motion.get("scenes", [])
            for layer in scene.get("layers", [])
        ]
        motion_characters = {layer.get("character_id") for layer in motion_layers}
        assert dialogue_speakers <= motion_characters, (
            f"{episode}: dialogue speakers absent from motion layers: "
            f"{sorted(dialogue_speakers - motion_characters)}"
        )

        referenced_paths = set()
        for scene in motion.get("scenes", []):
            background = scene.get("background")
            if background:
                referenced_paths.add(background)
            for layer in scene.get("layers", []):
                sprite = layer.get("sprite")
                if sprite:
                    referenced_paths.add(sprite)
                variants = layer.get("variants", {})
                assert isinstance(variants, dict), f"{episode}: invalid facial variants"
                assert {"neutral", "talk"} <= set(variants), (
                    f"{episode}/{layer.get('character_id')}: missing neutral/talk variant"
                )
                referenced_paths.update(path for path in variants.values() if path)

        missing = referenced_paths - set(declared_by_path)
        assert not missing, f"{episode}: motion references undeclared visual assets: {sorted(missing)}"

        for speaker in dialogue_speakers:
            speaker_assets = [
                item for item in character_assets if item.get("character_id") == speaker
            ]
            assert any(item.get("asset_id") == f"character-{speaker}-sprite" for item in speaker_assets), (
                f"{episode}/{speaker}: missing canonical sprite"
            )
            assert {item.get("facial_state") for item in speaker_assets} >= {"neutral", "talk"}, (
                f"{episode}/{speaker}: missing facial-state prompts"
            )

        declared_backgrounds = {
            item.get("suggested_path") for item in scene_assets
        }
        used_backgrounds = {
            scene.get("background") for scene in motion.get("scenes", [])
            if scene.get("background")
        }
        assert used_backgrounds <= declared_backgrounds, (
            f"{episode}: motion backgrounds lack matching scene prompts"
        )
