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
