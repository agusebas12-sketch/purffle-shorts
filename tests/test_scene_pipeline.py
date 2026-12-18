import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.motion import apply_audio_timing, validate_manifest
from purffle_shorts.scene_pipeline import render_narrative_scene

pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="La integración audiovisual requiere FFmpeg y FFprobe.",
)


def _write_rig_assets(root: Path, prefix: str) -> dict:
    variants = {
        "closed": (20, 20, 20, 255),
        "open": (240, 40, 40, 255),
        "wide": (40, 220, 40, 255),
        "round": (40, 80, 240, 255),
        "teeth": (240, 240, 240, 255),
    }
    paths = {}
    for state, color in variants.items():
        name = f"{prefix}-{state}.png"
        Image.new("RGBA", (30, 18), color).save(root / name)
        paths[state] = name
    return {
        "schema_version": 1,
        "width": 120,
        "height": 160,
        "root_position": [0.5, 0.5],
        "nodes": [{
            "id": "mouth",
            "parent": None,
            "image": paths["closed"],
            "pivot": [15, 9],
            "variants": paths,
            "keyframes": [{"at": 0}, {"at": 1}],
        }],
    }


def test_two_character_dialogue_renders_video_audio_and_independent_mouth_tracks(tmp_path, monkeypatch):
    from purffle_shorts import scene_pipeline

    background = tmp_path / "kitchen.png"
    Image.new("RGB", (180, 320), (35, 42, 48)).save(background)
    elena_rig = _write_rig_assets(tmp_path, "elena")
    daniel_rig = _write_rig_assets(tmp_path, "daniel")

    audio_manifest = tmp_path / "audio-manifest.json"
    audio_manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": {"elena": "voice-elena", "daniel": "voice-daniel"},
        "scenes": [{
            "duration": 2,
            "dialogue": [
                {"character_id": "elena", "text": "Hola, Daniel."},
                {"character_id": "daniel", "text": "Sí, te escucho."},
            ],
        }],
    }), encoding="utf-8")

    motion_manifest = tmp_path / "motion-manifest.json"
    motion_manifest.write_text(json.dumps({
        "schema_version": 1,
        "width": 180,
        "height": 320,
        "fps": 12,
        "scenes": [{
            "duration": 2,
            "background": background.name,
            "layers": [
                {
                    "character_id": "elena",
                    "lip_sync_node": "mouth",
                    "lip_sync_speaker": "elena",
                    "rig": elena_rig,
                    "keyframes": [
                        {"at": 0, "x": 0.3, "y": 0.62, "easing": "spline"},
                        {"at": 1, "x": 0.32, "y": 0.62, "easing": "spline"},
                    ],
                },
                {
                    "character_id": "daniel",
                    "lip_sync_node": "mouth",
                    "lip_sync_speaker": "daniel",
                    "rig": daniel_rig,
                    "keyframes": [
                        {"at": 0, "x": 0.7, "y": 0.62, "easing": "spline"},
                        {"at": 1, "x": 0.68, "y": 0.62, "easing": "spline"},
                    ],
                },
            ],
        }],
    }), encoding="utf-8")

    def fake_render_dialogue_audio(
        manifest_path, output_path, *, synthesize=None, ffmpeg=None,
        ffprobe=None, timing_output=None,
    ):
        # Audio-pipeline behavior has dedicated tests. This orchestration test
        # supplies a measured two-speaker soundtrack without invoking loudnorm,
        # whose runtime is independently covered by the audio tests.
        subprocess.run([
            shutil.which("ffmpeg"), "-y", "-v", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=0.8",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=0.7",
            "-filter_complex",
            "[0:a]adelay=100|100[a0];[1:a]adelay=1000|1000[a1];"
            "[a0][a1]amix=inputs=2:duration=longest[out]",
            "-map", "[out]", "-t", "2", "-codec:a", "libmp3lame",
            "-b:a", "64k", str(output_path),
        ], check=True)
        Path(timing_output).write_text(json.dumps({
            "duration": 2.0,
            "scenes": [{"scene_index": 0, "start": 0.0, "duration": 2.0}],
            "dialogue": [
                {"scene_index": 0, "character_id": "elena", "text": "Hola, Daniel.", "start": 0.1, "end": 0.9},
                {"scene_index": 0, "character_id": "daniel", "text": "Sí, te escucho.", "start": 1.0, "end": 1.7},
            ],
        }), encoding="utf-8")

    monkeypatch.setattr(scene_pipeline, "render_dialogue_audio", fake_render_dialogue_audio)
    observed = {}
    original_render = scene_pipeline.render_motion_manifest

    def capture_render(manifest_path, output_path, *, audio_timing_path=None):
        timing = json.loads(Path(audio_timing_path).read_text(encoding="utf-8"))
        motion = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        aligned = apply_audio_timing(motion, timing)
        _, _, _, scenes = validate_manifest(aligned, Path(manifest_path).parent)
        observed["timing"] = timing
        observed["scenes"] = scenes
        return original_render(manifest_path, output_path, audio_timing_path=audio_timing_path)

    monkeypatch.setattr(scene_pipeline, "render_motion_manifest", capture_render)
    output = render_narrative_scene(
        audio_manifest, motion_manifest, tmp_path / "two-character-scene.mp4",
    )

    assert output.is_file() and output.stat().st_size > 0
    timing = observed["timing"]
    lines = timing["dialogue"]
    assert [line["character_id"] for line in lines] == ["elena", "daniel"]
    assert lines[0]["end"] <= lines[1]["start"]

    layers = observed["scenes"][0]["layers"]
    # validate_manifest returns normalized render layers and drops source-only routing fields.
    by_speaker = {
        speaker: layer["rig"]["nodes"]["mouth"]["state_keyframes"]
        for speaker, layer in zip(("elena", "daniel"), layers, strict=True)
    }

    def state_at(frames, seconds):
        progress = seconds / timing["scenes"][0]["duration"]
        state = frames[0]["state"]
        for frame in frames:
            if frame["at"] > progress:
                break
            state = frame["state"]
        return state

    # While Elena speaks, her mouth moves and Daniel stays closed as a listener.
    first_sample = lines[0]["start"] + 0.01
    assert state_at(by_speaker["elena"], first_sample) != "closed"
    assert state_at(by_speaker["daniel"], first_sample) == "closed"
    # The roles reverse for Daniel's turn.
    second_sample = lines[1]["start"] + 0.01
    assert state_at(by_speaker["daniel"], second_sample) != "closed"
    assert state_at(by_speaker["elena"], second_sample) == "closed"

    probe = subprocess.run([
        shutil.which("ffprobe"), "-v", "error", "-show_entries",
        "stream=codec_type", "-of", "json", str(output),
    ], capture_output=True, text=True, check=True)
    stream_types = {item["codec_type"] for item in json.loads(probe.stdout)["streams"]}
    assert {"video", "audio"}.issubset(stream_types)


def test_pipeline_refuses_a_speaker_without_its_own_rigged_mouth(tmp_path):
    from purffle_shorts.scene_pipeline import ScenePipelineError, _validate_speaker_rigs

    motion = {"scenes": [{"layers": []}]}
    timing = {
        "scenes": [{"scene_index": 0, "start": 0, "duration": 2}],
        "dialogue": [{"scene_index": 0, "character_id": "elena", "text": "Hola", "start": 0.2, "end": 1}],
    }
    with pytest.raises(ScenePipelineError, match="elena"):
        _validate_speaker_rigs(motion, timing)


def test_pipeline_rejects_mouth_rig_assigned_to_another_character():
    from purffle_shorts.scene_pipeline import ScenePipelineError, _validate_speaker_rigs

    motion = {"scenes": [{"layers": [{
        "character_id": "daniel",
        "lip_sync_speaker": "elena",
        "lip_sync_node": "mouth",
        "rig": {"nodes": [{"id": "mouth"}]},
    }]}]}
    timing = {
        "scenes": [{"scene_index": 0, "start": 0, "duration": 2}],
        "dialogue": [{"scene_index": 0, "character_id": "elena", "text": "Hola", "start": 0.2, "end": 1}],
    }
    with pytest.raises(ScenePipelineError, match="pertenece a character_id"):
        _validate_speaker_rigs(motion, timing)


def test_pipeline_rejects_missing_mouth_node_before_rendering():
    from purffle_shorts.scene_pipeline import ScenePipelineError, _validate_speaker_rigs

    motion = {"scenes": [{"layers": [{
        "character_id": "elena",
        "lip_sync_speaker": "elena",
        "lip_sync_node": "mouth",
        "rig": {"nodes": [{"id": "eye"}]},
    }]}]}
    timing = {
        "scenes": [{"scene_index": 0, "start": 0, "duration": 2}],
        "dialogue": [{"scene_index": 0, "character_id": "elena", "text": "Hola", "start": 0.2, "end": 1}],
    }
    with pytest.raises(ScenePipelineError, match="nodo de boca"):
        _validate_speaker_rigs(motion, timing)
