import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from purffle_shorts import ffmpeg as media_ffmpeg
from purffle_shorts.series_production import (
    SeriesProductionError,
    build_audio_manifest,
    produce_episode,
)


def _package(root: Path):
    (root / "asset-manifest.json").write_text(json.dumps({"characters": [], "scenes": []}), encoding="utf-8")
    (root / "audio-plan.json").write_text(json.dumps({
        "voices": [
            {"character_id": "lira", "character_name": "Lira", "status": "unassigned"},
            {"character_id": "noah", "character_name": "Noah", "status": "unassigned"},
        ],
        "scene_cues": [
            {"scene_number": 1, "dialogue": [
                {"character_id": "lira", "text": "No te vayas."},
                {"character_id": "noah", "text": "Volveré."},
            ]},
        ],
    }), encoding="utf-8")
    (root / "motion-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "width": 720,
        "height": 1280,
        "fps": 24,
        "scenes": [{"scene_number": 1, "duration": 30, "background": "assets/scenes/scene.png", "layers": []}],
    }), encoding="utf-8")
    background = root / "assets" / "scenes" / "scene.png"
    background.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), "navy").save(background)


def test_build_audio_manifest_assigns_free_voices_and_matches_scene_timing(tmp_path: Path):
    _package(tmp_path)
    output = build_audio_manifest(tmp_path / "audio-plan.json", tmp_path / "motion-manifest.json",
                                  tmp_path / "audio-manifest.json")
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["characters"] == {
        "lira": "es-MX-DaliaNeural",
        "noah": "es-MX-JorgeNeural",
    }
    assert data["scenes"] == [{
        "duration": 30.0,
        "dialogue": [
            {"character_id": "lira", "text": "No te vayas."},
            {"character_id": "noah", "text": "Volveré."},
        ],
    }]


def test_build_audio_manifest_preserves_character_prosody(tmp_path: Path):
    _package(tmp_path)
    plan = json.loads((tmp_path / "audio-plan.json").read_text(encoding="utf-8"))
    plan["voices"][0]["prosody"] = {"rate": "-4%", "pitch": "+1Hz", "volume": "+0%"}
    (tmp_path / "audio-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    output = build_audio_manifest(tmp_path / "audio-plan.json", tmp_path / "motion-manifest.json",
                                  tmp_path / "audio-manifest.json")
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["voice_profiles"]["lira"] == {"rate": "-4%", "pitch": "+1Hz", "volume": "+0%"}


def test_build_audio_manifest_rejects_unknown_speaker(tmp_path: Path):
    _package(tmp_path)
    plan = json.loads((tmp_path / "audio-plan.json").read_text(encoding="utf-8"))
    plan["scene_cues"][0]["dialogue"][0]["character_id"] = "missing"
    (tmp_path / "audio-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(SeriesProductionError, match="sin voz"):
        build_audio_manifest(tmp_path / "audio-plan.json", tmp_path / "motion-manifest.json",
                             tmp_path / "audio-manifest.json")


def test_produce_episode_connects_animation_audio_and_final_mux_in_vertical_format(tmp_path: Path, monkeypatch):
    _package(tmp_path)
    motion_path = tmp_path / "motion-manifest.json"
    motion_data = json.loads(motion_path.read_text(encoding="utf-8"))
    character_dir = tmp_path / "assets" / "characters"
    character_dir.mkdir(parents=True)
    for name in ("lira.png", "lira-neutral.png", "lira-talk.png"):
        Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(character_dir / name)
    motion_data["scenes"][0]["layers"] = [{
        "character_id": "lira",
        "sprite": "assets/characters/lira.png",
        "variants": {
            "neutral": "assets/characters/lira-neutral.png",
            "talk": "assets/characters/lira-talk.png",
        },
    }]
    motion_path.write_text(json.dumps(motion_data), encoding="utf-8")
    import purffle_shorts.audio as audio
    import purffle_shorts.motion as motion
    import purffle_shorts.series_production as production

    rendered_motion = {}
    rendered_audio = {}

    def fake_motion(manifest, output):
        Path(output).write_bytes(b"silent-video")
        data = json.loads(Path(manifest).read_text(encoding="utf-8"))
        assert (data["width"], data["height"]) == (720, 1280)
        rendered_motion["scene"] = data["scenes"][0]
        return Path(output)

    def fake_audio(manifest, output, *, timing_output=None, max_duration=None):
        rendered_audio.update(json.loads(Path(manifest).read_text(encoding="utf-8")))
        Path(output).write_bytes(b"audio")
        assert max_duration == 60.0
        Path(timing_output).write_text(json.dumps({
            "duration": 30.5,
            "scenes": [{
                "scene_index": 0.0, "original_duration": 30.0,
                "duration": 30.5, "start": 0.0,
            }],
            "dialogue": [{
                "scene_index": 0, "character_id": "lira",
                "start": 1.0, "end": 3.0,
            }],
        }), encoding="utf-8")
        return Path(output)

    def fake_mux(command, **kwargs):
        Path(command[-1]).write_bytes(b"final-mp4")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(motion, "render_motion_manifest", fake_motion)
    monkeypatch.setattr(audio, "render_dialogue_audio", fake_audio)
    monkeypatch.setattr(production.shutil, "which", lambda _: "ffmpeg")
    monkeypatch.setattr(production.subprocess, "run", fake_mux)
    import purffle_shorts.ffmpeg as media_ffmpeg
    monkeypatch.setattr(media_ffmpeg, "probe", lambda _: {
        "duration": 30.5, "video_duration": 30.5, "audio_duration": 30.5,
        "width": 720, "height": 1280, "has_audio": True, "has_video": True,
    })

    result = produce_episode(tmp_path, tmp_path / "renders" / "episode-short.mp4", format="short")
    assert result.read_bytes() == b"final-mp4"
    assert rendered_motion["scene"]["duration"] == 30.5
    assert rendered_motion["scene"]["animation_duration"] == 30.0
    facial_states = rendered_motion["scene"]["layers"][0]["state_keyframes"]
    assert [row["state"] for row in facial_states] == [
        "neutral", "talk", "neutral",
    ]
    assert [row["at"] for row in facial_states] == pytest.approx([
        0.0, 1.0 / 30.5, 3.0 / 30.5,
    ])
    assert rendered_audio["characters"] == {
        "lira": "es-MX-DaliaNeural",
        "noah": "es-MX-JorgeNeural",
    }
    assert not list(tmp_path.glob(".motion-render-*.json"))
    assert not list(tmp_path.glob(".audio-render-*.json"))


def test_produce_episode_requires_production_pack_files(tmp_path: Path):
    with pytest.raises(SeriesProductionError, match="Faltan archivos"):
        produce_episode(tmp_path, tmp_path / "episode.mp4")


def test_produce_episode_rejects_out_of_range_duration_before_cloudflare(tmp_path: Path, monkeypatch):
    _package(tmp_path)
    motion_path = tmp_path / "motion-manifest.json"
    motion = json.loads(motion_path.read_text(encoding="utf-8"))
    motion["scenes"][0]["duration"] = 29
    motion_path.write_text(json.dumps(motion), encoding="utf-8")
    import purffle_shorts.visuals as visuals

    def unexpected_generation(*args, **kwargs):
        raise AssertionError("La generación visual no debe comenzar con duración inválida.")

    monkeypatch.setattr(visuals, "generate_cloudflare_visual_assets", unexpected_generation)
    with pytest.raises(SeriesProductionError, match="duración planificada.*30 y 60"):
        produce_episode(tmp_path, tmp_path / "episode.mp4", cloudflare=True)


def test_build_audio_manifest_preserves_local_music_and_effects(tmp_path: Path):
    _package(tmp_path)
    plan = json.loads((tmp_path / "audio-plan.json").read_text(encoding="utf-8"))
    plan["music"] = "audio/theme.mp3"
    plan["effects"] = [{"file": "audio/impact.wav", "at": 2.5, "volume": 0.4}]
    (tmp_path / "audio-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    output = build_audio_manifest(tmp_path / "audio-plan.json", tmp_path / "motion-manifest.json",
                                  tmp_path / "audio-manifest.json")
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["music"] == "audio/theme.mp3"
    assert data["effects"] == [{"file": "audio/impact.wav", "at": 2.5, "volume": 0.4}]


def test_required_scene_duration_extends_only_when_dialogue_needs_more_time():
    from purffle_shorts.audio import _required_scene_duration

    assert _required_scene_duration(15.0, [3.29, 6.86, 3.53]) == pytest.approx(15.0)
    assert _required_scene_duration(15.0, [4.32, 6.43, 3.84]) == pytest.approx(15.64)
    assert _required_scene_duration(15.0, []) == pytest.approx(15.0)


def test_dialogue_scheduler_uses_measured_clip_durations_and_natural_pauses():
    from purffle_shorts.audio import _schedule_scene_offsets

    starts = _schedule_scene_offsets(15.0, [2.0, 4.0, 3.0])
    assert starts == pytest.approx([1.325, 5.0, 10.675])
    assert starts[1] >= starts[0] + 2.0 + 0.35
    assert starts[2] >= starts[1] + 4.0 + 0.35


def test_dialogue_scheduler_rejects_speech_that_exceeds_scene_duration():
    from purffle_shorts.audio import AudioProductionError, _schedule_scene_offsets

    with pytest.raises(AudioProductionError, match="superan la duración"):
        _schedule_scene_offsets(5.0, [3.0, 3.0])





def test_build_audio_manifest_defaults_to_mexican_spanish_when_voice_is_unassigned(tmp_path: Path):
    _package(tmp_path)
    plan_path = tmp_path / "audio-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    for row in plan["voices"]:
        row.pop("voice", None)
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    output = build_audio_manifest(
        plan_path, tmp_path / "motion-manifest.json", tmp_path / "audio-manifest.json",
    )
    manifest = json.loads(output.read_text(encoding="utf-8"))
    assert manifest["characters"] == {
        "lira": "es-MX-DaliaNeural",
        "noah": "es-MX-JorgeNeural",
    }


def test_build_audio_manifest_uses_series_wide_chatterbox_cast(tmp_path: Path):
    episode = tmp_path / "episodes" / "episode-001" / "production"
    episode.mkdir(parents=True)
    _package(episode)
    (tmp_path / "voice-registry.json").write_text(json.dumps({
        "schema_version": 1,
        "characters": {
            "lira": {
                "engine": "chatterbox", "voice_id": "lira-v1",
                "model": "multilingual-v3", "locale": "es-MX",
                "reference_audio": "voice-references/lira.wav",
                "exaggeration": 0.7, "cfg_weight": 0.4,
            },
            "noah": {
                "engine": "chatterbox", "voice_id": "noah-v1",
                "model": "multilingual-v3", "locale": "es-MX",
                "reference_audio": "voice-references/noah.wav",
            },
        },
    }), encoding="utf-8")
    output = build_audio_manifest(
        episode / "audio-plan.json", episode / "motion-manifest.json",
        episode / "audio-manifest.json",
    )
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["characters"]["lira"] == "lira-v1"
    assert data["voice_configs"]["lira"]["engine"] == "chatterbox"
    assert data["voice_configs"]["lira"]["reference_audio"] == "voice-references/lira.wav"
    assert data["voice_reference_root"] == str(tmp_path.resolve())


def test_produce_episode_fails_early_when_scene_artwork_is_missing(tmp_path: Path):
    _package(tmp_path)
    (tmp_path / "assets" / "scenes" / "scene.png").unlink()
    with pytest.raises(SeriesProductionError, match="Faltan 1 imágenes.*--workflow"):
        produce_episode(tmp_path, tmp_path / "renders" / "episode-short.mp4")


def test_build_audio_manifest_rejects_audio_cues_for_missing_motion_scenes(tmp_path: Path):
    _package(tmp_path)
    plan = json.loads((tmp_path / "audio-plan.json").read_text(encoding="utf-8"))
    plan["scene_cues"].append({
        "scene_number": 2,
        "dialogue": [{"character_id": "lira", "text": "¿Dónde estás?"}],
    })
    (tmp_path / "audio-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(SeriesProductionError, match="no existen en motion-manifest"):
        build_audio_manifest(
            tmp_path / "audio-plan.json",
            tmp_path / "motion-manifest.json",
            tmp_path / "audio-manifest.json",
        )


def test_build_audio_manifest_rejects_boolean_scene_numbers(tmp_path: Path):
    _package(tmp_path)
    plan = json.loads((tmp_path / "audio-plan.json").read_text(encoding="utf-8"))
    plan["scene_cues"][0]["scene_number"] = True
    (tmp_path / "audio-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(SeriesProductionError, match="Referencia de escena no válida"):
        build_audio_manifest(
            tmp_path / "audio-plan.json",
            tmp_path / "motion-manifest.json",
            tmp_path / "audio-manifest.json",
        )


@pytest.mark.parametrize(
    ("info", "expected", "message"),
    [
        ({"duration": 30.5, "video_duration": 30.5, "audio_duration": 30.5,
          "width": 720, "height": 1280, "has_audio": True, "has_video": False},
         30.5, "pistas de vídeo y audio"),
        ({"duration": 30.5, "video_duration": 30.5, "audio_duration": 30.5,
          "width": 1920, "height": 1080, "has_audio": True, "has_video": True},
         30.5, "resolución vertical"),
        ({"duration": 0, "video_duration": 0, "audio_duration": 0,
          "width": 720, "height": 1280, "has_audio": True, "has_video": True},
         30.5, "entre 30 y 60"),
        ({"duration": 42.0, "video_duration": 42.0, "audio_duration": 42.0,
          "width": 720, "height": 1280, "has_audio": True, "has_video": True},
         30.5, "no coincide con el calendario"),
        ({"duration": 30.5, "video_duration": 30.5, "audio_duration": 35.0,
          "width": 720, "height": 1280, "has_audio": True, "has_video": True},
         30.5, "pista de audio"),
        ({"duration": 30.5, "video_duration": 35.0, "audio_duration": 30.5,
          "width": 720, "height": 1280, "has_audio": True, "has_video": True},
         30.5, "pista de vídeo"),
    ],
)
def test_final_mp4_validation_rejects_incomplete_or_misaligned_video(info, expected, message):
    from purffle_shorts.series_production import _validate_rendered_episode

    with pytest.raises(SeriesProductionError, match=message):
        _validate_rendered_episode(info, expected)


def test_final_mp4_validation_accepts_vertical_video_with_synced_audio():
    from purffle_shorts.series_production import _validate_rendered_episode

    _validate_rendered_episode({
        "duration": 30.5, "video_duration": 30.5, "audio_duration": 30.5,
        "width": 720, "height": 1280, "has_audio": True, "has_video": True,
    }, 30.5)

@pytest.mark.parametrize("duration", [29.99, 60.01])
def test_final_mp4_validation_rejects_duration_outside_short_range(duration):
    from purffle_shorts.series_production import _validate_rendered_episode

    with pytest.raises(SeriesProductionError, match="entre 30 y 60"):
        _validate_rendered_episode({
            "duration": duration, "video_duration": duration, "audio_duration": duration,
            "width": 720, "height": 1280, "has_audio": True, "has_video": True,
        }, duration)

def test_produce_episode_rejects_missing_facial_variant_before_audio(tmp_path: Path, monkeypatch):
    _package(tmp_path)
    import purffle_shorts.audio as audio

    characters = tmp_path / "assets" / "characters"
    characters.mkdir(parents=True)
    sprite = characters / "lira.png"
    Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(sprite)
    motion_path = tmp_path / "motion-manifest.json"
    motion = json.loads(motion_path.read_text(encoding="utf-8"))
    motion["scenes"][0]["layers"] = [{
        "sprite": "assets/characters/lira.png",
        "variants": {"talk": "assets/characters/lira-talk.png"},
    }]
    motion_path.write_text(json.dumps(motion), encoding="utf-8")

    def unexpected_audio(*args, **kwargs):
        raise AssertionError("El doblaje no debe comenzar si falta una variante facial.")

    monkeypatch.setattr(audio, "render_dialogue_audio", unexpected_audio)
    with pytest.raises(SeriesProductionError, match="Faltan 1 imágenes"):
        produce_episode(tmp_path, tmp_path / "renders" / "episode-short.mp4")

def test_dialogue_timing_drives_only_the_speaking_characters_facial_variants():
    from purffle_shorts.series_production import _apply_dialogue_facial_states

    motion = {"scenes": [{
        "layers": [
            {"character_id": "mara", "variants": {"neutral": "mara.png", "talk": "mara-talk.png"}},
            {"character_id": "teo", "variants": {"neutral": "teo.png", "talk": "teo-talk.png"}},
            {"character_id": "ines", "variants": {"neutral": "ines.png", "talk": "ines-talk.png"},
             "state_keyframes": [{"at": 0, "state": "neutral"}, {"at": 1, "state": "neutral"}]},
        ]
    }]}
    timing = {
        "scenes": [{"start": 0.0, "duration": 10.0}],
        "dialogue": [{"scene_index": 0, "character_id": "mara", "start": 2.0, "end": 4.0}],
    }

    _apply_dialogue_facial_states(motion, timing)

    layers = {layer["character_id"]: layer for layer in motion["scenes"][0]["layers"]}
    assert layers["mara"]["state_keyframes"] == [
        {"at": 0.0, "state": "neutral"},
        {"at": 0.2, "state": "talk"},
        {"at": 0.4, "state": "neutral"},
        {"at": 1.0, "state": "neutral"},
    ]
    assert layers["teo"]["state_keyframes"] == [
        {"at": 0.0, "state": "neutral"}, {"at": 1.0, "state": "neutral"},
    ]
    assert len(layers["ines"]["state_keyframes"]) == 2


def test_dialogue_facial_states_handle_speech_at_scene_boundaries():
    from purffle_shorts.series_production import _apply_dialogue_facial_states

    motion = {"scenes": [{"layers": [{
        "character_id": "mara", "variants": {"neutral": "mara.png", "talk": "mara-talk.png"},
    }]}]}
    timing = {
        "scenes": [{"start": 5.0, "duration": 4.0}],
        "dialogue": [{"scene_index": 0, "character_id": "mara", "start": 5.0, "end": 9.0}],
    }
    _apply_dialogue_facial_states(motion, timing)
    assert motion["scenes"][0]["layers"][0]["state_keyframes"] == [
        {"at": 0.0, "state": "talk"}, {"at": 1.0, "state": "neutral"},
    ]



def test_ffprobe_stream_durations_fall_back_to_duration_ticks(monkeypatch):
    payload = {
        "format": {"duration": "45.000"},
        "streams": [
            {"codec_type": "video", "width": 720, "height": 1280,
             "duration_ts": 4050000, "time_base": "1/90000"},
            {"codec_type": "audio", "duration": "44.960"},
        ],
    }
    monkeypatch.setattr(media_ffmpeg, "ffprobe_bin", lambda: "ffprobe")
    monkeypatch.setattr(
        media_ffmpeg.subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps(payload), stderr="",
        ),
    )

    info = media_ffmpeg.probe("episode.mp4")

    assert info["duration"] == 45.0
    assert info["video_duration"] == 45.0
    assert info["audio_duration"] == 44.96


def test_ffprobe_rejects_unusable_stream_duration_metadata(monkeypatch):
    payload = {
        "format": {"duration": "45.000"},
        "streams": [
            {"codec_type": "video", "width": 720, "height": 1280,
             "duration_ts": 0, "time_base": "1/90000"},
            {"codec_type": "audio", "duration": "N/A"},
        ],
    }
    monkeypatch.setattr(media_ffmpeg, "ffprobe_bin", lambda: "ffprobe")
    monkeypatch.setattr(
        media_ffmpeg.subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps(payload), stderr="",
        ),
    )

    info = media_ffmpeg.probe("episode.mp4")

    assert info["video_duration"] == 0.0
    assert info["audio_duration"] == 0.0


def test_build_audio_manifest_carries_qwen3_base_icl_voice_identity(tmp_path: Path):
    import wave

    _package(tmp_path)
    references = tmp_path / "voices" / "qwen3-tts" / "references"
    references.mkdir(parents=True)
    reference = references / "lira.wav"
    with wave.open(str(reference), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\\x00\\x00" * 2400)
    registry = {
        "schema_version": 1,
        "characters": {
            "lira": {
                "voice_id": "purffle-lira-qwen3-base-v1",
                "engine": "qwen3_tts_cpp",
                "locale": "es-419",
                "reference_audio": "voices/qwen3-tts/references/lira.wav",
                "reference_text": "Texto exacto de la referencia sintética.",
                "seed": 42,
            }
        },
    }
    (tmp_path / "voice-registry.json").write_text(json.dumps(registry), encoding="utf-8")
    output = build_audio_manifest(
        tmp_path / "audio-plan.json", tmp_path / "motion-manifest.json",
        tmp_path / "audio-manifest.json",
    )
    manifest = json.loads(output.read_text(encoding="utf-8"))
    identity = manifest["voice_configs"]["lira"]
    assert identity["engine"] == "qwen3_tts_cpp"
    assert identity["reference_text"] == "Texto exacto de la referencia sintética."
    assert identity["seed"] == 42
    assert manifest["voice_reference_root"] == str(tmp_path.resolve())


def test_qwen3_production_guard_preserves_episode_001_approved_audio_v2(tmp_path: Path):
    series = tmp_path / "series"
    production_dir = series / "episodes" / "episode-001" / "production"
    production_dir.mkdir(parents=True)
    _package(production_dir)
    registry = {
        "schema_version": 1,
        "characters": {
            "mara": {
                "voice_id": "purffle-mara-qwen3-base-v1",
                "engine": "qwen3_tts_cpp",
                "reference_audio": "voices/qwen3-tts/references/mara.wav",
                "reference_text": "Referencia sintética.",
                "seed": 42,
            }
        },
    }
    (series / "voice-registry.json").write_text(json.dumps(registry), encoding="utf-8")
    output = production_dir / "renders" / "episode-001.mp4"
    with pytest.raises(SeriesProductionError, match="E001 está protegido"):
        produce_episode(production_dir, output)
    assert not output.exists()



@pytest.mark.parametrize("episode_number", [2, 3, 4, 5])
def test_real_series_audio_plans_resolve_all_approved_qwen3_voices(episode_number, tmp_path: Path):
    """Exercise the real E002-E005 plans against the series-wide Qwen3 registry."""
    series = (
        Path(__file__).resolve().parents[1]
        / "production"
        / "series"
        / "el-ultimo-color-del-cielo"
    )
    episode = series / "episodes" / f"episode-{episode_number:03d}" / "production"
    audio_plan = episode / "audio-plan.json"
    motion_manifest = episode / "motion-manifest.json"
    assert audio_plan.is_file()
    assert motion_manifest.is_file()

    output = build_audio_manifest(
        audio_plan,
        motion_manifest,
        tmp_path / f"episode-{episode_number:03d}-audio-manifest.json",
    )
    manifest = json.loads(output.read_text(encoding="utf-8"))

    expected = {
        "mara": {
            "reference_audio": "voices/qwen3-tts/references/purffle-mara-qwen-test.wav",
            "reference_text": "¿Por eso aparecen símbolos cuando llueve? Nunca había visto algo así.",
            "seed": 42,
        },
        "teo": {
            "reference_audio": "voices/qwen3-tts/references/purffle-teo-qwen-test.wav",
            "reference_text": "Entonces, ¿quién está recordando algo que aún no ha ocurrido?",
            "seed": 73,
        },
        "ines": {
            "reference_audio": "voices/qwen3-tts/references/purffle-ines-qwen-test.wav",
            "reference_text": "Son fragmentos de recuerdos. Seguid las marcas, pero no las toquéis.",
            "seed": 91,
        },
        "madre": {
            "reference_audio": "voices/qwen3-tts/references/purffle-madre-qwen-test.wav",
            "reference_text": "No confíes en la primera luz.",
            "seed": 117,
        },
    }
    assert set(manifest["characters"]) == set(expected)
    assert manifest["voice_reference_root"] == str(series.resolve())
    for character_id, expected_identity in expected.items():
        identity = manifest["voice_configs"][character_id]
        assert identity["engine"] == "qwen3_tts_cpp"
        assert identity["reference_audio"] == expected_identity["reference_audio"]
        assert identity["reference_text"] == expected_identity["reference_text"]
        assert identity["seed"] == expected_identity["seed"]
    assert manifest["scenes"]
    assert sum(len(scene["dialogue"]) for scene in manifest["scenes"]) > 0
