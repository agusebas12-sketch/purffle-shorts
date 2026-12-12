from pathlib import Path

from PIL import Image

from purffle_shorts.series import (
    _alpha,
    _clean_character,
    _episode_script,
    render_scene,
)


def test_alpha_tokens_are_unique_and_stable():
    assert [_alpha(i) for i in range(1, 5)] == ["a", "b", "c", "d"]
    assert _alpha(27) == "aa"


def test_character_profile_uses_safe_visual_palette():
    character = _clean_character({
        "name": "Luna", "skin": "warm", "hair": "pink", "shirt": "purple",
        "pants": "black", "accessory": "glasses",
    }, 1)
    assert character["name"] == "Luna"
    assert character["skin"] == "warm"
    assert character["hair"] == "pink"
    assert character["shirt"] == "purple"
    assert character["accessory"] == "glasses"
    invalid = _clean_character({"name": "Test", "shirt": "javascript"}, 2)
    assert invalid["shirt"] == "blue"


def test_procedural_scene_renders_consistent_blocky_avatar(tmp_path):
    character = {
        "name": "Luna", "role": "protagonista", "skin": "warm", "hair": "pink",
        "shirt": "purple", "pants": "black", "accessory": "glasses",
    }
    scene = {
        "location": "instituto", "emotion": "surprised",
        "characters": ["Luna"], "action": "descubre una carta secreta",
    }
    target = tmp_path / "frame.png"
    render_scene(target, [character], scene, 1)
    assert target.exists()
    with Image.open(target) as image:
        assert image.size == (720, 1280)
        assert image.mode == "RGB"


def test_episode_script_assigns_one_distinct_local_visual_per_scene(tmp_path):
    characters = [
        {"name": "Luna", "role": "protagonista", "skin": "warm", "hair": "pink",
         "shirt": "purple", "pants": "black", "accessory": "glasses"},
        {"name": "Leo", "role": "protagonista", "skin": "tan", "hair": "black",
         "shirt": "blue", "pants": "white", "accessory": "none"},
    ]
    state = {
        "title": "El secreto", "episodes": [{}, {}], "characters": characters,
        "_media_dir": str(tmp_path / "media"),
    }
    episode = {
        "number": 1, "title": "La carta", "description": "Una carta cambia todo.",
        "scenes": [
            {"speaker": "A", "narration": "¿Qué es esta carta?", "action": "mira una carta",
             "location": "instituto", "emotion": "surprised", "characters": ["Luna", "Leo"]},
            {"speaker": "B", "narration": "No debías encontrarla.", "action": "oculta un secreto",
             "location": "pasillo", "emotion": "scared", "characters": ["Leo"]},
        ],
    }
    script = _episode_script(state, episode, 55)
    assert script.style == "dialogue"
    assert script.cast == ["Luna", "Leo"]
    assert script.scenes[0].search_query != script.scenes[1].search_query
    assert (tmp_path / "media" / "visualframea.png").exists()
    assert (tmp_path / "media" / "visualframeb.png").exists()
