import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from purffle_shorts import benchmark


def test_benchmark_records_verified_video_metrics_and_motion(tmp_path, monkeypatch):
    output = tmp_path / "benchmark"
    output.mkdir()
    video = output / "preview.mp4"

    def fake_build_demo_package(directory, **kwargs):
        video.write_bytes(b"synthetic mp4 fixture")
        assert kwargs == {
            "render": True, "width": 360, "height": 640, "fps": 12, "duration": 3.0,
        }
        return Path(directory)

    monkeypatch.setattr(benchmark, "build_demo_package", fake_build_demo_package)
    monkeypatch.setattr(benchmark.ffmpeg, "ffprobe_bin", lambda: "/usr/bin/ffprobe")
    monkeypatch.setattr(benchmark.ffmpeg, "version", lambda: "test-version")
    monkeypatch.setattr(benchmark.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(
        returncode=0,
        stdout=json.dumps({
            "streams": [{
                "codec_name": "h264", "width": 360, "height": 640,
                "avg_frame_rate": "12/1", "nb_read_frames": "36",
            }],
            "format": {"duration": "3.000000", "size": "12345"},
        }),
        stderr="",
    ))
    sample_index = 0

    def fake_ffmpeg_run(args, **kwargs):
        nonlocal sample_index
        Image.new("RGB", (8, 8), (sample_index * 80, 0, 0)).save(args[-1])
        sample_index += 1
        return ""

    monkeypatch.setattr(benchmark.ffmpeg, "run", fake_ffmpeg_run)

    report = benchmark.run_benchmark(output)

    assert report["benchmark"] == "synthetic_2d_rig_portrait"
    assert report["measured"]["codec"] == "h264"
    assert report["measured"]["width"] == 360
    assert report["measured"]["height"] == 640
    assert report["measured"]["fps"] == 12
    assert report["measured"]["duration_seconds"] == 3
    assert report["measured"]["frame_count"] == 36
    assert report["motion_check"]["motion_detected"] is True
    assert report["resource_observations"]["thermal"] == "not_measured"
    assert report["publication_enabled"] is False
    saved = json.loads((output / "benchmark-report.json").read_text(encoding="utf-8"))
    assert saved["measured"]["sha256"] == report["measured"]["sha256"]


def test_benchmark_rejects_existing_report_without_overwriting(tmp_path):
    output = tmp_path / "benchmark"
    output.mkdir()
    report = output / "benchmark-report.json"
    report.write_text("preserve", encoding="utf-8")

    with pytest.raises(FileExistsError, match="no se sobrescribirá"):
        benchmark.run_benchmark(output)

    assert report.read_text(encoding="utf-8") == "preserve"


@pytest.mark.parametrize("kwargs", [
    {"width": 359},
    {"height": 639},
    {"fps": 31},
    {"duration": 0.1},
])
def test_benchmark_rejects_invalid_settings_before_creating_output(tmp_path, kwargs):
    output = tmp_path / "not-created"

    with pytest.raises(ValueError):
        benchmark.run_benchmark(output, **kwargs)

    assert not output.exists()


def test_benchmark_requires_ffprobe(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark.ffmpeg, "ffprobe_bin", lambda: None)

    with pytest.raises(RuntimeError, match="ffprobe"):
        benchmark._probe_video(tmp_path / "missing.mp4")
