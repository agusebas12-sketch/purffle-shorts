from pathlib import Path

import pytest

from purffle_shorts.series import (
    Character, Episode, SeriesProject, SeriesValidationError, load_project, save_project, slugify,
)


def project():
    return SeriesProject(
        title="Los herederos del vacío",
        genre=["fantasy", "action", "mystery"],
        visual_style="anime",
        formats=["short", "long"],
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
    assert restored.formats == ["short", "long"]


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


def test_load_rejects_invalid_project(tmp_path: Path):
    path = tmp_path / "series.json"
    path.write_text('{"title":"Test","genre":["invalid"],"visual_style":"anime"}', encoding="utf-8")
    with pytest.raises((SeriesValidationError, TypeError)):
        load_project(path)
