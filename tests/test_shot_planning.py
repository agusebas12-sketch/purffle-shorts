from purffle_shorts.series import Character, Episode, Scene, SeriesProject
from purffle_shorts.shot_planning import build_episode_shot_plan, build_shot_brief


def test_shot_brief_preserves_character_appearance_and_scene_direction():
    mara = Character(
        id="mara",
        name="Mara",
        role="protagonist",
        visual_description="Short black hair with a blue streak, amber eyes, navy mechanic jacket.",
        traits=["observant", "determined"],
    )
    scene = Scene(
        number=1,
        location="radio repair shop",
        time="rainy night",
        characters=["mara"],
        action="Mara turns sharply toward the radio and reaches for the tuning dial.",
        shot="medium close-up, slight low angle, slow push-in",
        visual_prompt="Blue radio light illuminates her face; rain streaks the window behind her.",
        estimated_seconds=8,
    )
    brief = build_shot_brief(
        scene,
        [mara],
        {"medium": "original 2D anime illustration", "rendering": "expressive ink and cel shading"},
    )

    assert brief["characters"][0]["character_id"] == "mara"
    assert "amber eyes" in brief["image_prompt"]
    assert "slow push-in" in brief["image_prompt"]
    assert "turns sharply" in brief["image_prompt"]
    assert brief["motion_intent"]["requires_motion_design"] is True
    assert brief["status"] == "direction_ready_media_not_generated"


def test_episode_shot_plan_is_provider_neutral_and_keeps_each_scene():
    mara = Character(id="mara", name="Mara", role="protagonist", visual_description="Black hair, blue jacket.")
    first = Scene(number=1, location="shop", characters=["mara"], action="She looks up.", estimated_seconds=7)
    second = Scene(number=2, location="roof", characters=[], action="Clouds cross the moon.", estimated_seconds=6)
    episode = Episode(number=1, title="Night Signal", scenes=[first, second])
    project = SeriesProject(title="Test Series", genre=["drama"], visual_style="anime", characters=[mara])

    plan = build_episode_shot_plan(
        project, episode, {"medium": "2D anime", "rendering": "cel shaded"},
    )

    assert [shot["scene_number"] for shot in plan["shots"]] == [1, 2]
    assert plan["aspect_ratio"] == "9:16"
    assert plan["provider_policy"]["remote_generation"] == "disabled_until_explicitly_configured"
    assert plan["shots"][1]["characters"] == []


def test_two_person_novel_scene_carries_distinct_acting_and_lip_sync_requirements():
    elena = Character(
        id="elena", name="Elena", role="protagonist",
        visual_description="Adult woman with dark wavy hair, brown eyes and a cream coat.",
        voice_description="Low, warm voice; controlled when upset.",
    )
    daniel = Character(
        id="daniel", name="Daniel", role="supporting",
        visual_description="Adult man with short chestnut hair and a charcoal jacket.",
        voice_description="Quiet baritone; hesitant and breathy under stress.",
    )
    scene = Scene(
        number=1,
        location="small apartment kitchen",
        time="late evening",
        characters=["elena", "daniel"],
        action="Elena places a letter on the table; Daniel avoids her eyes before answering.",
        dialogue=[
            {"character_id": "elena", "text": "¿Cuánto tiempo pensabas ocultármelo?"},
            {"character_id": "daniel", "text": "Quería encontrar la forma de decírtelo."},
        ],
        performance={
            "elena": {
                "emotion": "hurt turning into restrained anger",
                "facial_expression": "tight jaw, eyes glistening, brows drawn together",
                "gaze": "holds Daniel's gaze after placing the letter down",
                "vocal_delivery": "quiet, controlled, with a slight break on the final word",
            },
            "daniel": {
                "emotion": "shame and fear",
                "body_language": "shoulders drawn in, hands clasped, weight shifting",
                "gaze": "looks down at the letter, then briefly meets her eyes",
                "vocal_delivery": "soft, hesitant, with a short pause before speaking",
            },
        },
        shot="alternating medium close-ups, restrained over-the-shoulder coverage",
        visual_prompt="Natural practical kitchen lighting, lived-in apartment, intimate dramatic blocking.",
        audio_notes="Low room tone, distant traffic, sparse piano entering after the second line.",
        estimated_seconds=12,
    )
    project = SeriesProject(
        title="La última carta", genre=["drama", "romance"], visual_style="photorealistic",
        characters=[elena, daniel], episodes=[Episode(number=1, title="La verdad", scenes=[scene])],
    )

    plan = build_episode_shot_plan(
        project, project.episodes[0], {"medium": "photorealistic live-action drama", "rendering": "natural skin texture and practical lighting"},
    )
    shot = plan["shots"][0]

    assert plan["visual_style"] == "photorealistic"
    assert "photorealistic live-action drama" in shot["image_prompt"]
    assert "anime" not in shot["image_prompt"].lower()
    assert len(shot["performance_direction"]) == 2
    assert shot["performance_direction"][0]["character_id"] == "elena"
    assert "restrained anger" in shot["image_prompt"]
    assert shot["motion_intent"]["requires_lip_sync"] is True
    assert shot["motion_intent"]["movement_quality"] == "natural_grounded_continuous"
    assert "grounded_weight_and_balance" in shot["motion_intent"]["motion_principles"]
    assert shot["motion_intent"]["lip_sync_status"] == "approximate_text_timed_visemes_available_not_phoneme_aligned"
    assert shot["motion_intent"]["dialogue"][1]["character_id"] == "daniel"
    assert plan["capability_boundary"]["lip_sync"] == "approximate_text_timed_viseme_renderer_available_requires_authored_mouth_variants"


def test_dialogue_policy_assigns_each_voice_and_mouth_turn_to_its_character():
    elena = Character(id="elena", name="Elena", role="protagonist", voice_description="Warm alto, restrained.")
    daniel = Character(id="daniel", name="Daniel", role="supporting", voice_description="Low baritone, hesitant.")
    scene = Scene(
        number=1, location="kitchen", characters=["elena", "daniel"],
        dialogue=[
            {"character_id": "elena", "text": "Tenemos que hablar."},
            {"character_id": "daniel", "text": "Lo sé."},
        ], estimated_seconds=8,
    )
    project = SeriesProject(title="Test", genre=["drama"], visual_style="realistic", characters=[elena, daniel])
    plan = build_episode_shot_plan(project, Episode(number=1, title="Test", scenes=[scene]), {"medium": "live action"})
    shot = plan["shots"][0]
    assert plan["dialogue_policy"]["default_mode"] == "in_scene_character_performance"
    assert plan["dialogue_policy"]["external_narration"] == "opt_in_only"
    assert [turn["mouth_actor"] for turn in shot["motion_intent"]["speaker_turns"]] == ["elena", "daniel"]
    assert [turn["voice_identity"] for turn in shot["motion_intent"]["speaker_turns"]] == ["Warm alto, restrained.", "Low baritone, hesitant."]
    assert shot["motion_intent"]["listening_characters"] == []
    assert shot["motion_intent"]["lip_sync_status"] == "approximate_text_timed_visemes_available_not_phoneme_aligned"


def test_non_speaking_cast_are_marked_as_silent_listeners():
    elena = Character(id="elena", name="Elena", role="protagonist")
    daniel = Character(id="daniel", name="Daniel", role="supporting")
    lucia = Character(id="lucia", name="Lucia", role="supporting")
    scene = Scene(number=1, location="room", characters=["elena", "daniel", "lucia"],
                  dialogue=[{"character_id": "elena", "text": "Hola."}], estimated_seconds=5)
    brief = build_shot_brief(scene, [elena, daniel, lucia], {"medium": "realistic"})
    assert brief["motion_intent"]["listening_characters"] == ["daniel", "lucia"]
