import json

from purffle_shorts.cli import build_parser, cmd_series_capabilities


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
