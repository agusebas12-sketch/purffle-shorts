import json
from pathlib import Path

import pytest

from purffle_shorts.series import Character, Episode, Scene, SeasonPlan, SeriesProject
from purffle_shorts.series_studio import build_production_pack, continuity_report, quality_report, style_guide


def project():
    return SeriesProject(
        title="Los herederos del vacío",
        genre=["fantasy", "action", "mystery"],
        visual_style="anime",
        formats=["short"],
        premise="Una joven descubre un poder perdido.",
        characters=[Character(id="lira", name="Lira", role="protagonist")],
        episodes=[Episode(number=1, title="La señal")],
    )


def test_style_guide_is_selected_per_series():
    item = project()
    item.visual_style = "manhwa"
    guide = style_guide(item)
    assert "webtoon" in guide["medium"]
    assert guide["genre_mix"] == item.genre


def test_quality_report_blocks_empty_episode_scenes():
    item = project()
    report = quality_report(item, item.episodes[0])
    assert not report.passed
    assert "no-scenes" in {check.code for check in report.blockers}
    assert "season-under-five-episodes" in {check.code for check in report.blockers}


def test_continuity_report_flags_repeated_canon_fact():
    item = project()
    item.episodes[0].canon_facts = ["La llave siempre está rota."]
    later = Episode(number=2, title="La segunda señal", canon_facts=["La llave siempre está rota."])
    item.episodes.append(later)
    report = continuity_report(item, later)
    assert any(check["code"] == "repeated-canon-fact" for check in report["checks"])


def test_production_pack_blocks_seasons_with_fewer_than_five_episodes(tmp_path: Path):
    item = project()
    with pytest.raises(ValueError, match="al menos 5 capítulos cortos"):
        build_production_pack(item, item.episodes[0], tmp_path / "blocked")


def test_production_pack_exports_editable_manifests(tmp_path: Path):
    item = project()
    item.seasons.append(SeasonPlan(number=1, title="El despertar", episode_numbers=[1, 2, 3, 4, 5]))
    episode = item.episodes[0]
    episode.synopsis = "Lira encuentra una puerta que no debería existir."
    episode.cliffhanger = "Al otro lado alguien pronuncia su nombre."
    episode.scenes = [Scene(
        number=1, location="Estación abandonada", characters=["lira"],
        action="Lira encuentra una puerta luminosa.",
        dialogue=[{"character_id": "lira", "text": "¿Quién está ahí?"}],
        visual_prompt="Una estación vacía bajo lluvia azul.",
        estimated_seconds=30,
    )]
    item.characters[0].visual_description = "Joven de cabello negro, abrigo azul y ojos grises."
    output = build_production_pack(item, episode, tmp_path / "pack")
    assert (output / "storyboard.md").is_file()
    shot_plan = json.loads((output / "shot-plan.json").read_text(encoding="utf-8"))
    assert shot_plan["shots"][0]["characters"][0]["character_id"] == "lira"
    assert "cabello negro" in shot_plan["shots"][0]["image_prompt"]
    assert shot_plan["shots"][0]["motion_intent"]["requires_motion_design"] is True
    assets = json.loads((output / "asset-manifest.json").read_text(encoding="utf-8"))
    assert assets["schema_version"] == 1
    assert assets["scenes"][0]["provenance"] == "prompt_only_no_image_generated"
    assert assets["scenes"][0]["suggested_path"].endswith("scene-001-estacion-abandonada.png")
    sprite = next(item for item in assets["characters"] if item["kind"] == "transparent_character_sprite")
    assert sprite["suggested_path"] == "assets/characters/lira-sprite.png"
    assert sprite["reference_image"] == "assets/characters/lira-reference.png"
    assert sprite["denoise_strength"] == 0.58
    poses = [item for item in assets["characters"] if item["kind"] == "transparent_character_pose"]
    assert {item["pose_role"] for item in poses} == {"anticipation", "action"}
    assert all(item["reference_image"] == sprite["suggested_path"] for item in poses)
    assert all(item["denoise_strength"] == 0.58 for item in poses)
    assert all(item["prompt"].startswith("Lira:") for item in poses)
    assert all(len(item["prompt"].split()) < 35 for item in poses)
    motion = json.loads((output / "motion-manifest.json").read_text(encoding="utf-8"))
    assert motion["schema_version"] == 1
    assert motion["scenes"][0]["background"] == assets["scenes"][0]["suggested_path"]
    assert motion["scenes"][0]["layers"][0]["sprite"] == sprite["suggested_path"]
    layer = motion["scenes"][0]["layers"][0]
    assert set(layer["variants"]) == {"base", "anticipation", "action"}
    assert layer["variants"]["anticipation"] == next(p["suggested_path"] for p in poses if p["pose_role"] == "anticipation")
    assert layer["variants"]["action"] == next(p["suggested_path"] for p in poses if p["pose_role"] == "action")
    assert [frame["state"] for frame in layer["state_keyframes"]] == ["base", "anticipation", "action", "base", "base"]
    assert layer["keyframes"][0]["at"] == 0
    assert motion["scenes"][0]["layers"][0]["keyframes"][-1]["at"] == 1
    production = json.loads((output / "production.json").read_text(encoding="utf-8"))
    assert production["human_approval_required"] is True
    assert production["publishing_enabled"] is False



@pytest.mark.parametrize(("duration", "passed"), [(29, False), (30, True), (60, True), (61, False)])
def test_quality_report_enforces_short_episode_duration(duration, passed):
    item = project()
    item.seasons.append(SeasonPlan(number=1, title="El despertar", episode_numbers=[1, 2, 3, 4, 5]))
    episode = item.episodes[0]
    episode.scenes = [Scene(
        number=1, location="Estación", characters=["lira"], action="Lira avanza.",
        visual_prompt="Una estación bajo la lluvia.", estimated_seconds=duration,
    )]
    report = quality_report(item, episode)
    assert report.passed is passed
    assert ("episode-duration-out-of-range" in {check.code for check in report.blockers}) is (not passed)
