from pathlib import Path

import pytest

from purffle_shorts.series import Character, Episode, SeriesProject, SeriesValidationError
from purffle_shorts.story_engine import build_episode_blueprint, export_episode_blueprint


def project():
    episode = Episode(number=1, title="La señal")
    return SeriesProject(
        title="Los herederos del vacío",
        genre=["fantasy", "mystery", "drama"],
        visual_style="anime",
        formats=["short", "long"],
        premise="Una joven descubre que su ciudad olvida a quienes desaparecen.",
        characters=[
            Character(id="lira", name="Lira", role="protagonist"),
            Character(id="nox", name="Nox", role="antagonist"),
        ],
        episodes=[episode],
    )


def test_short_blueprint_has_timed_genre_aware_beats():
    item = project()
    result = build_episode_blueprint(item, item.episodes[0], "short", 45)
    assert result["finished_script"] is False
    assert result["external_ai_used"] is False
    assert result["target_aspect_ratio"] == "9:16"
    assert len(result["beats"]) == 8
    assert sum(beat["target_seconds"] for beat in result["beats"]) == 45
    assert all("mágica" not in beat["genre_focus"] for beat in result["beats"])
    assert "a rule of the world demonstrated through action" in result["beats"][0]["genre_focus"]
    assert result["cast"][0]["id"] == "lira"


def test_long_blueprint_uses_chapter_structure_and_wide_format():
    item = project()
    result = build_episode_blueprint(item, item.episodes[0], "long", 600)
    assert result["target_aspect_ratio"] == "16:9"
    assert len(result["beats"]) == 12
    assert sum(beat["target_seconds"] for beat in result["beats"]) == 600
    assert result["beats"][6]["beat"] == "midpoint"


def test_blueprint_includes_prior_canon_context():
    item = project()
    item.episodes.append(Episode(number=2, title="La ciudad vacía"))
    item.episodes[0].canon_facts = ["La torre no aparece en los mapas."]
    result = build_episode_blueprint(item, item.episodes[1], "short")
    assert result["continuity_context"]["previous_episode_titles"] == ["La señal"]
    assert result["continuity_context"]["previous_canon_facts"] == ["La torre no aparece en los mapas."]


def test_blueprint_rejects_disabled_format_and_bad_duration():
    item = project()
    item.formats = ["short"]
    with pytest.raises(SeriesValidationError, match="no está habilitado"):
        build_episode_blueprint(item, item.episodes[0], "long")
    with pytest.raises(SeriesValidationError, match="Duración fuera de rango"):
        build_episode_blueprint(item, item.episodes[0], "short", 120)


def test_export_writes_valid_editable_json(tmp_path: Path):
    item = project()
    output = export_episode_blueprint(item, item.episodes[0], tmp_path / "outline.json", "short")
    data = output.read_text(encoding="utf-8")
    assert data.endswith("\n")
    assert '"engine": "purffle_offline_story_blueprint"' in data
