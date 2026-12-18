from __future__ import annotations

import json

import pytest

from purffle_shorts.cloud_video import CloudVideoError, _read_ledger, _safe_destination, _video_path


def test_remote_generation_requires_explicit_approval(tmp_path):
    from purffle_shorts.cloud_video import render_gradio_space

    with pytest.raises(CloudVideoError, match="bloqueada"):
        render_gradio_space(
            space_id="owner/space", api_name="/generate", inputs=[],
            output_root=tmp_path, output_relative="scene.mp4",
            ledger_path=tmp_path / "ledger.json", daily_gpu_budget_seconds=300,
            estimated_gpu_seconds=30,
        )


def test_budget_ledger_refuses_over_quota(tmp_path):
    from datetime import date

    from purffle_shorts.cloud_video import render_gradio_space

    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"schema_version": 1, "days": {date.today().isoformat(): 280}}))
    with pytest.raises(CloudVideoError, match="Cuota diaria insuficiente"):
        render_gradio_space(
            space_id="owner/space", api_name="/generate", inputs=[],
            output_root=tmp_path, output_relative="scene.mp4",
            ledger_path=ledger, daily_gpu_budget_seconds=300,
            estimated_gpu_seconds=30, approve_this_call=True,
            client_factory=lambda _: None,
        )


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
    from types import SimpleNamespace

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


def test_exclusive_copy_never_overwrites_racing_destination(tmp_path):
    from purffle_shorts.cloud_video import _copy_exclusive

    source = tmp_path / "source.mp4"
    source.write_bytes(b"generated")
    destination = tmp_path / "destination.mp4"
    destination.write_bytes(b"approved")
    with pytest.raises(CloudVideoError, match="apareció"):
        _copy_exclusive(source, destination)
    assert destination.read_bytes() == b"approved"


def test_ledger_lock_prevents_lost_updates(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone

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
