from pathlib import Path

import pytest

from purffle_shorts.series import (
    Character,
    Episode,
    Scene,
    SeasonPlan,
    SeriesProject,
    SeriesValidationError,
    add_episode,
    add_season,
    episode_manifest,
    load_project,
    save_project,
    slugify,
)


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


def test_project_round_trip(tmp_path: Path):
    original = project()
    path = save_project(original, tmp_path)
    restored = load_project(path)
    assert restored.title == original.title
    assert restored.slug == "los-herederos-del-vacio"
    assert restored.characters[0].name == "Lira"
    assert restored.episodes[0].number == 1
    assert restored.formats == ["short"]


def test_rejects_unknown_genre():
    item = project()
    item.genre = ["roblox"]
    with pytest.raises(SeriesValidationError):
        item.validate()


def test_rejects_duplicate_character_ids():
    item = project()
    item.characters.append(Character(id="lira", name="Other", role="rival"))
    with pytest.raises(SeriesValidationError, match="duplicado"):
        item.validate()


def test_rejects_duplicate_episode_numbers():
    item = project()
    item.episodes.append(Episode(number=1, title="Otra señal"))
    with pytest.raises(SeriesValidationError, match="duplicado"):
        item.validate()


def test_slug_rejects_empty_title():
    with pytest.raises(SeriesValidationError):
        slugify(" !!! ")


def test_slugify_transliterates_spanish_accents_and_enye():
    assert slugify("Los herederos del vacío") == "los-herederos-del-vacio"
    assert slugify("Estación y corazón") == "estacion-y-corazon"
    assert slugify("Año de sueños") == "ano-de-suenos"


def test_load_rejects_invalid_project(tmp_path: Path):
    path = tmp_path / "series.json"
    path.write_text('{"title":"Test","genre":["invalid"],"visual_style":"anime"}', encoding="utf-8")
    with pytest.raises((SeriesValidationError, TypeError)):
        load_project(path)


def test_season_rejects_fewer_than_five_planned_episodes():
    with pytest.raises(SeriesValidationError, match="al menos 5"):
        SeasonPlan(number=1, title="Temporada corta", episode_numbers=[1, 2, 3, 4]).validate()


def test_project_rejects_long_form_deliverables():
    item = project()
    item.formats = ["long"]
    with pytest.raises(SeriesValidationError, match="solo admite episodios cortos"):
        item.validate()


def test_season_can_plan_episodes_before_they_are_written():
    item = project()
    add_season(item, SeasonPlan(number=1, title="El despertar", episode_numbers=[1, 2, 3, 4, 5]))
    assert item.seasons[0].episode_numbers == [1, 2, 3, 4, 5]
    add_episode(item, Episode(number=2, title="La puerta"), season_number=1)
    assert item.seasons[0].episode_numbers == [1, 2, 3, 4, 5]


def test_add_episode_and_build_screenplay_manifest():
    item = project()
    episode = Episode(
        number=2,
        title="La primera puerta",
        scenes=[Scene(
            number=1, location="Estación abandonada", characters=["lira"],
            action="Lira encuentra una puerta luminosa.",
            dialogue=[{"character_id": "lira", "text": "¿Qué es esto?"}],
            estimated_seconds=12,
        )],
        cliffhanger="La puerta responde con su voz.",
    )
    add_episode(item, episode)
    manifest = episode_manifest(item, episode)
    assert manifest["scenes"][0]["location"] == "Estación abandonada"
    assert manifest["characters"][0]["id"] == "lira"
    assert manifest["deliverable"]["aspect_ratio"] == "9:16"
    assert manifest["deliverable"]["format"] == "short"


def test_scene_rejects_unknown_character():
    item = project()
    item.episodes[0].scenes = [Scene(number=1, location="Calle", characters=["unknown"])]
    with pytest.raises(SeriesValidationError, match="desconocidos"):
        item.validate()


def test_dialogue_must_reference_known_character():
    item = project()
    item.episodes[0].scenes = [Scene(
        number=1, location="Calle",
        dialogue=[{"character_id": "ghost", "text": "Hola"}],
    )]
    with pytest.raises(SeriesValidationError, match="desconocido"):
        item.validate()


def test_duplicate_scene_numbers_rejected():
    item = project()
    item.episodes[0].scenes = [
        Scene(number=1, location="Casa"),
        Scene(number=1, location="Bosque"),
    ]
    with pytest.raises(SeriesValidationError, match="escena duplicado"):
        item.validate()


def test_dialogue_character_must_be_in_scene():
    item = project()
    item.characters.append(Character(id="nox", name="Nox", role="rival"))
    item.episodes[0].scenes = [Scene(
        number=1,
        location="Calle",
        characters=["lira"],
        dialogue=[{"character_id": "nox", "text": "Te encontré."}],
    )]
    with pytest.raises(SeriesValidationError, match="sin estar presente"):
        item.validate()
