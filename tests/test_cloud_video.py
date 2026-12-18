from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import purffle_shorts.cloud_video as cloud_video
from purffle_shorts.cloud_video import (
    CloudVideoError,
    _read_ledger,
    _safe_destination,
    _video_path,
    render_gradio_space,
)


def _render_kwargs(tmp_path, **overrides):
    values = {
        "space_id": "verified-owner/test-space",
        "api_name": "/generate",
        "inputs": [],
        "output_root": tmp_path / "output",
        "output_relative": "shots/scene.mp4",
        "ledger_path": tmp_path / "ledger.json",
        "daily_gpu_budget_seconds": 300,
        "estimated_gpu_seconds": 30,
        "approve_this_call": True,
        "client_factory": lambda *_args, **_kwargs: None,
    }
    values.update(overrides)
    return values


def test_remote_generation_requires_explicit_approval(tmp_path):
    kwargs = _render_kwargs(tmp_path, approve_this_call=False)
    with pytest.raises(CloudVideoError, match="bloqueada"):
        render_gradio_space(**kwargs)


def test_unverified_space_is_rejected_before_client_or_quota(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud_video, "VERIFIED_FREE_SPACES", frozenset())
    called = []
    kwargs = _render_kwargs(tmp_path, client_factory=lambda *_args, **_kwargs: called.append(True))
    with pytest.raises(CloudVideoError, match="no está en la lista"):
        render_gradio_space(**kwargs)
    assert called == []
    assert not (tmp_path / "ledger.json").exists()


def test_verified_space_success_path_creates_validated_mp4(tmp_path, monkeypatch):
    if not sys.platform.startswith("linux"):
        pytest.skip("Secure dir_fd and /proc/self/fd validation are Linux-specific.")
    monkeypatch.setattr(cloud_video, "VERIFIED_FREE_SPACES", frozenset({"verified-owner/test-space"}))
    monkeypatch.setattr(cloud_video.shutil, "which", lambda _: "/usr/bin/ffprobe")
    source = tmp_path / "provider-output.mp4"
    source.write_bytes(b"mock-mp4-content")

    class FakeJob:
        def result(self, timeout=None):
            assert timeout == 900
            return str(source)
        def cancel(self):
            return True

    class FakeClient:
        def submit(self, *inputs, api_name):
            assert inputs == ()
            assert api_name == "/generate"
            return FakeJob()
        def close(self):
            pass

    monkeypatch.setattr(
        cloud_video.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout=json.dumps({
                "format": {"format_name": "mov,mp4,m4a", "duration": "12.5"},
                "streams": [{"codec_type": "video", "codec_name": "h264", "width": 720, "height": 1280}],
            }),
            stderr="",
        ),
    )
    result = render_gradio_space(**_render_kwargs(tmp_path, client_factory=lambda *_args, **_kwargs: FakeClient()))
    assert result["duration_seconds"] == 12.5
    assert (tmp_path / "output/shots/scene.mp4").read_bytes() == source.read_bytes()
    ledger = _read_ledger(tmp_path / "ledger.json")
    day = datetime.now(timezone.utc).date().isoformat()
    assert ledger["days"][day] == 30
    assert result["publication"] is False


def test_missing_ffprobe_fails_before_client_and_quota(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud_video, "VERIFIED_FREE_SPACES", frozenset({"verified-owner/test-space"}))
    monkeypatch.setattr(cloud_video.shutil, "which", lambda _: None)
    called = []
    kwargs = _render_kwargs(tmp_path, client_factory=lambda _: called.append(True))
    with pytest.raises(CloudVideoError, match="ffprobe"):
        render_gradio_space(**kwargs)
    assert called == []
    assert not (tmp_path / "ledger.json").exists()


def test_output_size_limit_rejects_oversized_provider_file(tmp_path, monkeypatch):
    if not sys.platform.startswith("linux"):
        pytest.skip("Secure dir_fd and /proc/self/fd validation are Linux-specific.")
    monkeypatch.setattr(cloud_video, "VERIFIED_FREE_SPACES", frozenset({"verified-owner/test-space"}))
    monkeypatch.setattr(cloud_video.shutil, "which", lambda _: "/usr/bin/ffprobe")
    source = tmp_path / "oversized.mp4"
    source.write_bytes(b"x" * 128)

    class FakeJob:
        def result(self, timeout=None):
            return str(source)
        def cancel(self):
            return True

    class FakeClient:
        def submit(self, *inputs, api_name):
            return FakeJob()
        def close(self):
            pass

    with pytest.raises(CloudVideoError, match="supera el límite"):
        render_gradio_space(**_render_kwargs(
            tmp_path, client_factory=lambda *_args, **_kwargs: FakeClient(), max_output_bytes=64
        ))
    assert not (tmp_path / "output/shots/scene.mp4").exists()


def test_budget_ledger_refuses_over_quota_using_utc_day(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud_video, "VERIFIED_FREE_SPACES", frozenset({"verified-owner/test-space"}))
    monkeypatch.setattr(cloud_video.shutil, "which", lambda _: "/usr/bin/ffprobe")
    ledger = tmp_path / "ledger.json"
    utc_day = datetime.now(timezone.utc).date().isoformat()
    ledger.write_text(json.dumps({"schema_version": 1, "days": {utc_day: 280}}))
    with pytest.raises(CloudVideoError, match="Cuota diaria insuficiente"):
        render_gradio_space(**_render_kwargs(tmp_path, ledger_path=ledger))


def test_output_path_must_stay_inside_root_and_not_overwrite(tmp_path):
    with pytest.raises(CloudVideoError):
        _safe_destination(tmp_path, "../escape.mp4")
    existing = tmp_path / "existing.mp4"
    existing.write_bytes(b"approved")
    with pytest.raises(CloudVideoError, match="sobrescritura"):
        _safe_destination(tmp_path, "existing.mp4")


def test_video_result_requires_existing_local_video(tmp_path):
    with pytest.raises(CloudVideoError, match="no devolvió"):
        _video_path("https://example.invalid/video.mp4")


def test_corrupt_ledger_fails_closed(tmp_path):
    ledger = tmp_path / "ledger.json"
    ledger.write_text("not-json")
    with pytest.raises(CloudVideoError, match="leer el registro"):
        _read_ledger(ledger)


def test_ledger_rejects_invalid_values_and_dates(tmp_path):
    ledger = tmp_path / "ledger.json"
    for days in ({"2026-02-30": 1}, {"2026-12-18": -1}, {"2026-12-18": True}, {"2026-12-18": 1.5}):
        ledger.write_text(json.dumps({"schema_version": 1, "days": days}))
        with pytest.raises(CloudVideoError):
            _read_ledger(ledger)


def test_video_path_supports_gradio_filedata_and_nested_outputs(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"mp4")
    assert _video_path({"video": SimpleNamespace(path=str(video))}) == video.resolve()
    assert _video_path(("metadata", {"path": str(video)})) == video.resolve()


def test_video_path_rejects_non_mp4_and_remote_urls(tmp_path):
    webm = tmp_path / "clip.webm"
    webm.write_bytes(b"not mp4")
    with pytest.raises(CloudVideoError):
        _video_path(str(webm))
    with pytest.raises(CloudVideoError):
        _video_path({"video": {"url": "https://example.invalid/clip.mp4"}})


def test_output_path_rejects_symlink_components(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    with pytest.raises(CloudVideoError, match="simbólicos"):
        _safe_destination(root, "linked/clip.mp4")


def test_exclusive_copy_never_overwrites_existing_destination(tmp_path):
    if not sys.platform.startswith("linux"):
        pytest.skip("Secure dir_fd output operations are Linux-specific.")
    directory = tmp_path / "output"
    directory.mkdir()
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        source = tmp_path / "source.mp4"
        source.write_bytes(b"generated")
        destination = directory / "destination.mp4"
        destination.write_bytes(b"approved")
        with pytest.raises(CloudVideoError, match="apareció"):
            cloud_video._copy_exclusive(source, directory_fd, "destination.mp4", 1024)
        assert destination.read_bytes() == b"approved"
    finally:
        os.close(directory_fd)


def test_ledger_lock_prevents_lost_updates(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from purffle_shorts.cloud_video import _file_lock, _save_ledger

    ledger = tmp_path / "ledger.json"
    lock = tmp_path / "ledger.json.lock"
    day = datetime.now(timezone.utc).date().isoformat()

    def reserve():
        with _file_lock(lock):
            data = _read_ledger(ledger)
            data["days"][day] = data["days"].get(day, 0) + 1
            _save_ledger(ledger, data)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: reserve(), range(40)))
    assert _read_ledger(ledger)["days"][day] == 40



def test_gradio_client_receives_token_and_connection_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud_video, "VERIFIED_FREE_SPACES", frozenset({"verified-owner/test-space"}))
    monkeypatch.setattr(cloud_video.shutil, "which", lambda _: "/usr/bin/ffprobe")
    captured = {}

    class FakeClient:
        def submit(self, *args, api_name):
            class Job:
                def result(self, timeout=None):
                    raise RuntimeError("stop before output")
            return Job()
        def close(self):
            pass

    def factory(space_id, **kwargs):
        captured.update(space_id=space_id, **kwargs)
        return FakeClient()

    with pytest.raises(CloudVideoError, match="generación en el proveedor"):
        render_gradio_space(**_render_kwargs(
            tmp_path, client_factory=factory, hf_token="hf_test_secret",
            client_initialization_timeout_seconds=7,
        ))
    assert captured["token"] == "hf_test_secret"
    assert captured["verbose"] is False
    assert captured["httpx_kwargs"]["timeout"] == cloud_video.DEFAULT_CLIENT_CONNECT_TIMEOUT_SECONDS


def test_prediction_timeout_requests_job_cancellation():
    class FakeJob:
        cancelled = False
        def result(self, timeout=None):
            raise TimeoutError("deadline")
        def cancel(self):
            self.cancelled = True

    job = FakeJob()

    class FakeClient:
        def submit(self, *args, api_name):
            return job

    with pytest.raises(CloudVideoError, match="excedió el límite"):
        cloud_video._submit_with_timeout(FakeClient(), [], "/generate", 3)
    assert job.cancelled is True



def test_client_initialization_deadline_fails_closed():
    started = threading.Event()
    release = threading.Event()

    def stalled_factory(space_id, **kwargs):
        started.set()
        release.wait(5)
        return None

    try:
        with pytest.raises(CloudVideoError, match="inicialización del Space excedió"):
            cloud_video._create_client_with_timeout(
                stalled_factory, "verified-owner/test-space", token=None, timeout_seconds=0.01
            )
        assert started.is_set()
    finally:
        release.set()
