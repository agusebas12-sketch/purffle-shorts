from __future__ import annotations

import json
from pathlib import Path

import pytest

from purffle_shorts.cloud_video import CloudVideoError, _safe_destination, _video_path, _read_ledger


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
    from purffle_shorts.cloud_video import render_gradio_space
    from datetime import date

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
