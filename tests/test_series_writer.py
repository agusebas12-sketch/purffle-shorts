import pytest

from purffle_shorts.series import Character, Episode, SeriesProject, SeriesValidationError
from purffle_shorts.series_writer import SCREENPLAY_SCHEMA, generate_screenplay, screenplay_prompt


class FakeLLM:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def complete_json(self, system, user, schema, **kwargs):
        self.calls.append((system, user, schema, kwargs))
        return self.data


def make_project():
    episode = Episode(number=1, title="La señal")
    project = SeriesProject(
        title="Los herederos del vacío",
        genre=["fantasy", "mystery", "drama"],
        visual_style="anime",
        formats=["short"],
        premise="Una joven descubre que su ciudad olvida a quienes desaparecen.",
        characters=[
            Character(id="lira", name="Lira", role="protagonist", voice_description="Joven, cálida y decidida"),
            Character(id="nox", name="Nox", role="antagonist"),
        ],
        episodes=[episode],
    )
    return project, episode


def valid_script():
    return {
        "synopsis": "Lira encuentra una señal que revela una desaparición.",
        "cliffhanger": "La voz de Nox responde desde una habitación sellada.",
        "canon_facts": ["La señal aparece antes de cada desaparición."],
        "scenes": [
            {
                "number": i,
                "location": f"Estación {i}",
                "time": "Noche",
                "characters": ["lira"] if i < 4 else ["lira", "nox"],
                "action": f"Lira investiga la pista {i} y descubre una nueva consecuencia.",
                "dialogue": ([{"character_id": "lira", "text": f"No puede ser la pista {i}."}]
                             if i < 4 else [{"character_id": "nox", "text": "Ya es demasiado tarde."}]),
                "shot": "Plano medio con travelling lento",
                "visual_prompt": "Diseño visual original, luz azul, composición cinematográfica y continuidad de Lira.",
                "audio_notes": "Ambiente nocturno, tensión creciente y golpe musical al final.",
                "estimated_seconds": 11 if i == 1 else 12,
            }
            for i in range(1, 5)
        ],
    }


def test_full_screenplay_is_generated_and_persisted_in_project_model():
    project, episode = make_project()
    llm = FakeLLM(valid_script())
    result = generate_screenplay(project, episode, llm, "short")
    assert result["status"] == "scripted"
    assert result["scene_count"] == 4
    assert episode.status == "scripted"
    assert episode.scenes[0].dialogue[0]["character_id"] == "lira"
    assert episode.canon_facts == ["La señal aparece antes de cada desaparición."]
    assert llm.calls[0][2] is SCREENPLAY_SCHEMA
    assert llm.calls[0][3]["max_tokens"] == 12000


def test_screenplay_rejects_dialogue_from_absent_or_unknown_character():
    project, episode = make_project()
    data = valid_script()
    data["scenes"][0]["dialogue"] = [{"character_id": "nox", "text": "Estoy aquí."}]
    with pytest.raises(SeriesValidationError, match="habla sin estar presente"):
        generate_screenplay(project, episode, FakeLLM(data), "short")


def test_screenplay_rejects_bad_runtime_and_scene_numbering():
    project, episode = make_project()
    data = valid_script()
    data["scenes"][0]["estimated_seconds"] = 60
    with pytest.raises(SeriesValidationError, match="Duración del guion"):
        generate_screenplay(project, episode, FakeLLM(data), "short")
    data = valid_script()
    data["scenes"][2]["number"] = 8
    with pytest.raises(SeriesValidationError, match="numeradas consecutivamente"):
        generate_screenplay(project, episode, FakeLLM(data), "short")


def test_screenplay_prompt_is_medium_neutral_and_includes_acting_schema():
    project, episode = make_project()
    system, user = screenplay_prompt(project, episode, "short")
    assert "anime" in user
    assert "continuidad" in system
    assert "no presupongas que la serie es anime" in system
    assert "vocal_delivery" in str(SCREENPLAY_SCHEMA)
    assert "director audiovisual" in system


def test_screenplay_accepts_scene_performance_cues_for_two_speakers():
    project, episode = make_project()
    data = valid_script()
    data["scenes"][0]["performance"] = {
        "lira": {"emotion": "fear held beneath a calm voice", "gaze": "fixed on the door"},
    }
    result = generate_screenplay(project, episode, FakeLLM(data), "short")
    assert result["screenplay"][0]["performance"]["lira"]["emotion"] == "fear held beneath a calm voice"

 
def test_screenplay_prompt_requires_character_spoken_dialogue_not_default_narration():
    project, episode = make_project()
    system, user = screenplay_prompt(project, episode, "short")
    assert "diégetico" in user
    assert "no uses narrador externo" in user
    assert "solo el personaje asignado habla y mueve la boca" in user
    assert "solo si el usuario lo solicita explícitamente" in user
