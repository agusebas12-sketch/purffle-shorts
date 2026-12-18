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
    motion = json.loads((output / "motion-manifest.json").read_text(encoding="utf-8"))
    assert motion["schema_version"] == 1
    assert motion["scenes"][0]["background"] == assets["scenes"][0]["suggested_path"]
    assert motion["scenes"][0]["layers"][0]["sprite"] == sprite["suggested_path"]
    assert motion["scenes"][0]["layers"][0]["keyframes"][0]["at"] == 0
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



def test_photorealistic_production_pack_exports_acting_and_voice_cues(tmp_path: Path):
    item = project()
    item.visual_style = "photorealistic"
    item.seasons.append(SeasonPlan(number=1, title="La verdad", episode_numbers=[1, 2, 3, 4, 5]))
    episode = item.episodes[0]
    episode.synopsis = "Lira descubre que su hermano le ha ocultado una verdad."
    episode.cliffhanger = "La llamada vuelve a sonar."
    episode.scenes = [Scene(
        number=1,
        location="Cocina familiar",
        characters=["lira"],
        action="Lira deja una carta sobre la mesa y contiene las lágrimas.",
        dialogue=[{"character_id": "lira", "text": "Necesito que me digas la verdad."}],
        performance={"lira": {"emotion": "hurt but determined", "vocal_delivery": "quiet and controlled"}},
        shot="intimate medium close-up",
        visual_prompt="Photorealistic live-action drama, natural kitchen lighting.",
        audio_notes="Room tone with restrained piano under the dialogue.",
        estimated_seconds=30,
    )]
    item.characters[0].visual_description = "Adult woman with dark wavy hair and a cream coat."
    output = build_production_pack(item, episode, tmp_path / "photorealistic-pack")

    guide = json.loads((output / "style-guide.json").read_text(encoding="utf-8"))
    shot_plan = json.loads((output / "shot-plan.json").read_text(encoding="utf-8"))
    audio_plan = json.loads((output / "audio-plan.json").read_text(encoding="utf-8"))

    assert "photorealistic" in guide["medium"]
    assert shot_plan["shots"][0]["motion_intent"]["requires_lip_sync"] is True
    assert shot_plan["shots"][0]["performance_direction"][0]["cues"]["emotion"] == "hurt but determined"
    assert audio_plan["scene_cues"][0]["performance"]["lira"]["vocal_delivery"] == "quiet and controlled"
