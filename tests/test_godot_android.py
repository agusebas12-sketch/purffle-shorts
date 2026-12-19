import json
import shutil
import socket
import struct
import threading
from io import BytesIO

import pytest
from PIL import Image

from purffle_shorts.godot_android import (
    GodotAndroidRenderError,
    _validate_facial_timeline,
    render_android_scene,
)


def _make_glb(path):
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12))
    return path


def _png(width, height):
    buffer = BytesIO()
    Image.new("RGB", (width, height), (24, 38, 58)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_rejects_non_glb_and_existing_output(tmp_path):
    wrong = tmp_path / "model.gltf"
    wrong.write_text("{}", encoding="utf-8")
    with pytest.raises(GodotAndroidRenderError, match="GLB"):
        render_android_scene(wrong, tmp_path / "out.mp4", launch_app=False)

    model = _make_glb(tmp_path / "model.glb")
    existing = tmp_path / "existing.mp4"
    existing.write_bytes(b"keep")
    with pytest.raises(GodotAndroidRenderError, match="sobrescribirá"):
        render_android_scene(model, existing, launch_app=False)


@pytest.mark.parametrize(
    ("width", "height"),
    [(720, 720), (1280, 720), (100, 178), (1200, 2133)],
)
def test_rejects_non_portrait_or_unsupported_resolution(tmp_path, width, height):
    model = _make_glb(tmp_path / "model.glb")
    with pytest.raises(GodotAndroidRenderError):
        render_android_scene(
            model,
            tmp_path / "out.mp4",
            width=width,
            height=height,
            launch_app=False,
        )


def test_local_protocol_streams_png_frames_into_mp4(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and FFprobe are required for the local integration test.")

    model = _make_glb(tmp_path / "model.glb")
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    failures = []

    def fake_godot():
        try:
            connection, _ = server.accept()
            with connection:
                reader = connection.makefile("rb")
                request = json.loads(reader.readline().decode("utf-8"))
                assert request["protocol_version"] == 1
                assert request["asset_name"] == "model.glb"
                connection.sendall(
                    json.dumps(
                        {
                            "type": "ready",
                            "protocol_version": 1,
                            "gpu_vendor": "Test GPU",
                            "gpu_name": "Test Adapter",
                            "renderer": "mobile",
                            "selected_animation": "Walk",
                        }
                    ).encode("utf-8")
                    + b"\n"
                )
                frame = _png(180, 320)
                for _ in range(2):
                    connection.sendall(struct.pack("!I", len(frame)) + frame)
                connection.sendall(
                    struct.pack("!I", 0)
                    + json.dumps({"type": "complete", "frames_rendered": 2}).encode("utf-8")
                    + b"\n"
                )
                reader.close()
        except Exception as exc:  # surfaced in the test thread
            failures.append(exc)
        finally:
            server.close()

    thread = threading.Thread(target=fake_godot, daemon=True)
    thread.start()
    output = tmp_path / "rendered.mp4"
    result = render_android_scene(
        model,
        output,
        animation="Walk",
        duration=2,
        fps=1,
        width=180,
        height=320,
        port=port,
        timeout=60,
        launch_app=False,
    )
    thread.join(timeout=10)

    assert not failures
    assert output.is_file() and output.stat().st_size > 0
    assert result.frames_rendered == 2
    assert result.animation == "Walk"
    assert result.gpu_name == "Test Adapter"



def test_facial_timeline_accepts_ordered_viseme_cues():
    cues = _validate_facial_timeline(
        [
            {"start": 0.0, "end": 0.12, "viseme": "M"},
            {"start": 0.12, "end": 0.3, "viseme": "A", "weight": 0.8},
        ],
        1.0,
    )
    assert cues[0]["viseme"] == "M"
    assert cues[1]["weight"] == 0.8


@pytest.mark.parametrize(
    "cues",
    [
        [{"start": -0.1, "end": 0.2, "viseme": "A"}],
        [{"start": 0.2, "end": 0.1, "viseme": "A"}],
        [{"start": 0.0, "end": 1.1, "viseme": "A"}],
        [{"start": 0.0, "end": 0.2, "viseme": "UNKNOWN"}],
        [{"start": 0.0, "end": 0.2, "viseme": "A", "weight": 1.1}],
        [{"start": 0.2, "end": 0.4, "viseme": "A"}, {"start": 0.1, "end": 0.3, "viseme": "E"}],
    ],
)
def test_facial_timeline_rejects_invalid_cues(cues):
    with pytest.raises(GodotAndroidRenderError):
        _validate_facial_timeline(cues, 1.0)
