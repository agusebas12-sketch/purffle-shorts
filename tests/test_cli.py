import pytest

from purffle_shorts.cli import build_parser, build_settings, main


def test_providers_command(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["providers"]) == 0
    out = capsys.readouterr().out
    assert "anthropic" in out and "ollama" in out


def test_overrides_from_flags(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    args = build_parser().parse_args(["make", "--lang", "es", "--visuals", "pexels,Pollinations", "--no-upload",
                                      "--resolution", "720x1280", "--duration", "500", "--no-music"])
    s = build_settings(args)
    assert s.language == "es" and s.visual_sources == ["pexels", "pollinations"]
    assert s.upload is False and s.resolution == (720, 1280)
    assert s.target_seconds == 170 and s.music_volume == 0.0


def test_live_line_shows_stage_percent_and_time_left():
    import io
    import logging

    from purffle_shorts import cli
    out = io.StringIO()
    line = cli.LiveLine(out)
    line.eta_fn = lambda: 75.0
    line("render", 50, "1080x1920")
    text = out.getvalue()
    assert "Render" in text and " 50%" in text and "1:15 left" in text and "1080x1920" in text
    handler = cli._Console(out)
    cli._Console.live = line
    try:
        handler.emit(logging.LogRecord("purffle", logging.INFO, __file__, 1, "Voice ready", None, None))
    finally:
        cli._Console.live = None
    after = out.getvalue()[len(text):]
    assert after.startswith("\r\033[K") and "Voice ready" in after and after.rstrip().endswith("1080x1920")


def test_series_write_rejects_long_chapter_format():
    with pytest.raises(SystemExit):
        build_parser().parse_args([
            "series", "write", "--series", "los-herederos-del-vacio",
            "--number", "1", "--format", "long",
        ])


def test_series_outline_command_is_registered():
    args = build_parser().parse_args([
        "series", "outline", "--series", "los-herederos-del-vacio",
        "--number", "1", "--format", "short", "--seconds", "45",
    ])
    assert args.series_command == "outline"
    assert args.format == "short"
    assert args.seconds == 45

def test_series_audio_accepts_shared_timing_options():
    args = build_parser().parse_args([
        "series", "audio", "--manifest", "audio-manifest.json",
        "--output", "preview-v2.mp3", "--timing-output", "timing-v2.json",
        "--max-duration", "60",
    ])
    assert args.series_command == "audio"
    assert args.output == "preview-v2.mp3"
    assert args.timing_output == "timing-v2.json"
    assert args.max_duration == 60.0


def test_series_produce_season_command_is_registered_and_safe_by_default():
    args = build_parser().parse_args([
        "series", "produce-season", "--series", "el-ultimo-color-del-cielo", "--season", "1",
    ])
    assert args.series_command == "produce-season"
    assert args.season == 1
    assert args.model == "llama3.1"
    assert args.upload is False
    assert args.allow_remote is False


def test_series_produce_season_requires_explicit_upload_opt_in():
    args = build_parser().parse_args([
        "series", "produce-season", "--series", "el-ultimo-color-del-cielo",
        "--season", "1", "--upload",
    ])
    assert args.upload is True


def test_series_visuals_defaults_to_offline_preflight(monkeypatch, capsys):
    from purffle_shorts import cli

    called = []
    monkeypatch.setattr(
        "purffle_shorts.visuals.preview_cloudflare_visual_assets",
        lambda manifest: called.append(manifest) or [{
            "kind": "scene_keyframe", "asset_id": "scene-1", "path": "assets/scene.png",
        }],
    )
    args = build_parser().parse_args([
        "series", "visuals", "--manifest", "asset-manifest.json",
    ])

    assert args.provider is None
    assert cli.cmd_series_visuals(args, None) == 0
    output = capsys.readouterr().out
    assert called == ["asset-manifest.json"]
    assert "Modo seguro: solo inspección" in output
    assert "No se ha contactado con ningún proveedor" in output


def test_series_visuals_provider_requires_explicit_selection():
    args = build_parser().parse_args([
        "series", "visuals", "--manifest", "asset-manifest.json",
        "--provider", "comfyui", "--workflow", "workflow-api.json",
    ])
    assert args.provider == "comfyui"
    assert args.workflow == "workflow-api.json"



def test_series_animate_accepts_qwen3_audio_timing_path():
    args = build_parser().parse_args([
        "series", "animate", "--manifest", "motion-manifest.json",
        "--audio-timing", "audio-timing.json", "--output", "episode-motion.mp4",
    ])
    assert args.series_command == "animate"
    assert args.audio_timing == "audio-timing.json"
    assert args.output == "episode-motion.mp4"
