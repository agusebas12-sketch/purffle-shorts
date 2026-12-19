import json

import pytest

from purffle_shorts.cli import build_parser, cmd_series_capabilities, main


def test_series_capabilities_command_is_registered_and_prints_json(monkeypatch, capsys):
    report = {
        "schema_version": 1,
        "mode": "read_only_no_provider_probes",
        "runtime": {"ffmpeg": True, "ffprobe": True, "pillow": True},
        "capabilities": [],
        "policy": {"default_execution": "local_offline"},
    }
    monkeypatch.setattr("purffle_shorts.capabilities.capability_report", lambda: report)
    args = build_parser().parse_args(["series", "capabilities", "--json"])

    assert args.func is cmd_series_capabilities
    assert args.func(args, None) == 0
    assert json.loads(capsys.readouterr().out) == report


def test_plan_shot_command_reads_manifest_and_prints_plan(monkeypatch, tmp_path, capsys):
    manifest = tmp_path / "shot.json"
    manifest.write_text(
        json.dumps({"preferred_methods": ["still_image_camera_motion"], "assets": {"approved_still": True}}),
        encoding="utf-8",
    )
    expected = {"status": "planned", "selected_method": "still_image_camera_motion"}
    monkeypatch.setattr("purffle_shorts.capabilities.plan_visual_method", lambda shot: expected)
    args = build_parser().parse_args(["series", "plan-shot", "--manifest", str(manifest)])

    assert args.func(args, None) == 0
    assert json.loads(capsys.readouterr().out) == expected


def test_plan_shot_command_returns_one_when_no_method_is_safe(monkeypatch, tmp_path, capsys):
    manifest = tmp_path / "shot.json"
    manifest.write_text(json.dumps({"preferred_methods": ["local_image_generation"], "assets": {}}), encoding="utf-8")
    monkeypatch.setattr(
        "purffle_shorts.capabilities.plan_visual_method",
        lambda shot: {"status": "blocked", "selected_method": None},
    )
    args = build_parser().parse_args(["series", "plan-shot", "--manifest", str(manifest)])

    assert args.func(args, None) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"


@pytest.mark.parametrize("command", ["capabilities", "plan-shot"])
def test_read_only_series_commands_skip_environment_and_logging(
    monkeypatch, tmp_path, command, capsys
):
    monkeypatch.setattr(
        "purffle_shorts.cli.build_settings",
        lambda args: pytest.fail("read-only command must not load environment settings"),
    )
    monkeypatch.setattr(
        "purffle_shorts.cli.setup_logging",
        lambda *args, **kwargs: pytest.fail("read-only command must not initialize logging"),
    )
    if command == "capabilities":
        monkeypatch.setattr(
            "purffle_shorts.capabilities.capability_report",
            lambda: {
                "schema_version": 1,
                "mode": "read_only_no_provider_probes",
                "runtime": {},
                "capabilities": [],
                "policy": {},
            },
        )
        assert main(["series", "capabilities", "--json"]) == 0
    else:
        manifest = tmp_path / "shot.json"
        manifest.write_text(
            json.dumps({"preferred_methods": ["still_image_camera_motion"], "assets": {}}),
            encoding="utf-8",
        )
        monkeypatch.setattr(
            "purffle_shorts.capabilities.plan_visual_method",
            lambda shot: {"status": "blocked", "selected_method": None},
        )
        assert main(["series", "plan-shot", "--manifest", str(manifest)]) == 1
    assert capsys.readouterr().out


def test_plan_shot_uses_current_directory_when_purffle_home_is_set(
    monkeypatch, tmp_path, capsys
):
    current = tmp_path / "current"
    configured = tmp_path / "configured"
    current.mkdir()
    configured.mkdir()
    manifest = current / "shot.json"
    manifest.write_text(
        json.dumps({"preferred_methods": ["still_image_camera_motion"], "assets": {"approved_still": True}}),
        encoding="utf-8",
    )
    monkeypatch.chdir(current)
    monkeypatch.setenv("PURFFLE_HOME", str(configured))
    monkeypatch.setattr(
        "purffle_shorts.capabilities.plan_visual_method",
        lambda shot: {"status": "blocked", "selected_method": None},
    )

    assert main(["series", "plan-shot", "--manifest", "shot.json"]) == 1
    assert capsys.readouterr().out



def test_plan_episode_command_is_registered_and_read_only(monkeypatch, tmp_path, capsys):
    series_file = tmp_path / "series.json"
    series_file.write_text("{}", encoding="utf-8")
    expected = {
        "summary": {"planned": 1, "blocked": 0, "total": 1},
        "production_readiness": {"inputs_ready": True},
        "mode": "read_only_episode_production_preflight",
    }
    monkeypatch.setattr(
        "purffle_shorts.episode_capability_planner.plan_episode_visual_methods",
        lambda *args, **kwargs: expected,
    )
    monkeypatch.setattr(
        "purffle_shorts.cli.build_settings",
        lambda args: pytest.fail("plan-episode must not load environment settings"),
    )
    monkeypatch.setattr(
        "purffle_shorts.cli.setup_logging",
        lambda *args, **kwargs: pytest.fail("plan-episode must not initialize logging"),
    )

    assert main(["series", "plan-episode", "--series-file", str(series_file), "--number", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == expected


def test_benchmark_command_is_registered_and_skips_environment_and_logging(
    monkeypatch, tmp_path, capsys
):
    expected = {"benchmark": "synthetic_2d_rig_portrait", "publication_enabled": False}
    monkeypatch.setattr("purffle_shorts.benchmark.run_benchmark", lambda *args, **kwargs: expected)
    monkeypatch.setattr(
        "purffle_shorts.cli.build_settings",
        lambda args: pytest.fail("benchmark must not load environment settings"),
    )
    monkeypatch.setattr(
        "purffle_shorts.cli.setup_logging",
        lambda *args, **kwargs: pytest.fail("benchmark must not initialize logging"),
    )

    assert main(["series", "benchmark", "--output-dir", str(tmp_path / "out")]) == 0
    assert json.loads(capsys.readouterr().out) == expected
