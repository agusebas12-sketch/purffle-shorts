"""Command line: `purffle-shorts <command>` or `python -m purffle_shorts <command>`."""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import shutil
import sys
import threading
from pathlib import Path

from . import __version__
from .config import ASPECTS, ConfigError, Settings, aspect_resolution, load_env, parse_resolution

log = logging.getLogger("purffle")


STAGE_NAMES = {"topic": "Topic", "script": "Script", "review": "Review", "voice": "Voice", "footage": "Footage",
               "captions": "Captions", "render": "Render", "check": "Check", "upload": "Upload",
               "translate": "Translate", "done": "Done"}


class LiveLine:
    """One status line kept under the log on a terminal: stage, a bar, the percentage and the time left."""

    def __init__(self, stream):
        self.stream, self.text, self.eta_fn = stream, "", None
        self.lock = threading.Lock()

    def __call__(self, stage: str, pct: int, message: str) -> None:
        eta = self.eta_fn() if self.eta_fn else None
        filled = max(0, min(20, pct // 5))
        text = f"  {STAGE_NAMES.get(stage, stage):<9} {'█' * filled}{'░' * (20 - filled)} {pct:3d}%"
        if eta:
            text += f" · {int(eta // 60)}:{int(eta % 60):02d} left"
        if message:
            text += f" · {message}"
        width = shutil.get_terminal_size((100, 20)).columns - 1
        with self.lock:
            self.text = text[:width]
            self._draw()

    def _draw(self) -> None:
        self.stream.write("\r\033[K" + self.text)
        self.stream.flush()

    def clear(self) -> None:
        with self.lock:
            if self.text:
                self.stream.write("\r\033[K")

    def redraw(self) -> None:
        with self.lock:
            if self.text:
                self._draw()

    def close(self) -> None:
        self.clear()
        self.text = ""


class _Console(logging.StreamHandler):
    live: LiveLine | None = None

    def emit(self, record: logging.LogRecord) -> None:
        live = _Console.live
        if live:
            live.clear()
        super().emit(record)
        if live:
            live.redraw()


def live_line(args) -> LiveLine | None:
    """A live progress line, but only on a real terminal (not when piped, logged or verbose)."""
    if getattr(args, "verbose", False) or not sys.stdout.isatty() or os.getenv("TERM") == "dumb":
        return None
    if sys.platform.startswith("win") and not (os.getenv("WT_SESSION") or os.getenv("TERM")):
        return None  # the classic Windows console prints the line-clearing escape codes literally
    line = LiveLine(sys.stdout)
    _Console.live = line
    return line


def end_live(line: LiveLine | None) -> None:
    if line:
        line.close()
    _Console.live = None


def setup_logging(settings: Settings, verbose: bool = False, stream=None) -> None:
    root = logging.getLogger()
    if root.handlers:
        return
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
    console = _Console(stream or sys.stdout)
    console.setFormatter(fmt)
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    logs = settings.data_path / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    file = logging.handlers.RotatingFileHandler(logs / "purffle.log", maxBytes=5_000_000, backupCount=3,
                                                encoding="utf-8")
    file.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(threadName)s %(message)s"))
    root.addHandler(console)
    root.addHandler(file)
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    for noisy in ("urllib3", "googleapiclient", "google", "httpx", "anthropic", "PIL", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _common(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("content & models")
    g.add_argument("--topic", help="make a video about exactly this")
    g.add_argument("--source", choices=["niche", "search", "trending", "wikipedia", "reddit", "rss", "file", "queue"],
                   help="topic source")
    g.add_argument("--niche", action="append", help="niche to pick topics from (repeatable)")
    g.add_argument("--style", help="facts|story|listicle|myth|quiz|motivational|news|explainer|dialogue|chat|reddit|auto")
    g.add_argument("--lang", dest="language", help="language code, e.g. en, es, hi, ta, fr, ja")
    g.add_argument("--duration", dest="target_seconds", type=int, help="target length in seconds (15-170)")
    g.add_argument("--provider", dest="llm_provider", help="LLM provider (see `providers`)")
    g.add_argument("--model", dest="llm_model", help="LLM model name")
    g.add_argument("--tts", dest="tts_engine", help="edge|openai|elevenlabs|kokoro|coqui|system|silent")
    g.add_argument("--voice", dest="tts_voice", help="voice name/id (comma list = rotate)")
    g.add_argument("--voice-b", dest="tts_voice_b", help="second speaker's voice (dialogue and chat formats)")
    g.add_argument("--no-review", action="store_true", help="skip the Script Doctor's second pass")
    g.add_argument("--also-lang", help="also make translated copies, e.g. es,hi (same footage)")
    g.add_argument("--visuals", help="comma list: pexels,pixabay,local,openai-images,pollinations")
    r = p.add_argument_group("look & output")
    r.add_argument("--caption-style", help="bold|boxed|neon|clean|karaoke|minimal")
    r.add_argument("--caption-position", help="upper|center|lower")
    r.add_argument("--grade", dest="color_grade", help="none|vivid|cinematic|warm|cool|bw")
    r.add_argument("--transition", help="random|none|fade|slideup|circleopen|...")
    r.add_argument("--aspect", choices=list(ASPECTS), help="9:16 Short/Reel, 16:9 YouTube, 1:1 or 4:5 feed")
    r.add_argument("--resolution", help="e.g. 1080x1920 or 720x1280")
    r.add_argument("--fps", type=int)
    r.add_argument("--encoder", dest="video_encoder", help="libx264|h264_videotoolbox|h264_nvenc|auto")
    r.add_argument("--no-music", action="store_true", help="skip background music")
    r.add_argument("--background", dest="background_video", metavar="VIDEO",
                   help="play this video (or a random one from this folder) under the story, e.g. gameplay")
    r.add_argument("--layout", dest="background_layout", choices=["full", "split"],
                   help="with --background: full = it is the picture; split = footage on top, it below")
    r.add_argument("--no-sfx", action="store_true", help="no sound effects (whooshes, pops, hits)")
    r.add_argument("--no-emoji", action="store_true", help="no emoji popping up above the captions")
    u = p.add_argument_group("publishing")
    u.add_argument("--no-upload", action="store_true", help="render only, keep the MP4")
    u.add_argument("--privacy", help="public|unlisted|private")
    u.add_argument("--publish-times", help="schedule slots, e.g. 09:00,14:00,19:00")
    u.add_argument("--publish-to", help="where uploads go, e.g. youtube,tiktok,instagram (default: PUBLISH_TO)")
    p.add_argument("--env-file", help="load settings from this file (one per channel)")
    p.add_argument("-v", "--verbose", action="store_true")


def build_settings(args: argparse.Namespace) -> Settings:
    load_env(getattr(args, "env_file", None))
    s = Settings.from_env()
    ov = {k: getattr(args, k, None) for k in (
        "style", "language", "target_seconds", "llm_provider", "llm_model", "tts_engine", "tts_voice",
        "tts_voice_b", "caption_style", "caption_position", "color_grade", "transition", "fps", "video_encoder",
        "privacy", "background_video", "background_layout")}
    if getattr(args, "niche", None):
        ov["niches"] = args.niche
    if getattr(args, "visuals", None):
        ov["visual_sources"] = [v.strip().lower() for v in args.visuals.split(",") if v.strip()]
    if getattr(args, "aspect", None):
        ov["resolution"] = aspect_resolution(args.aspect)
    if getattr(args, "resolution", None):
        ov["resolution"] = parse_resolution(args.resolution)
    if getattr(args, "no_review", False):
        ov["script_review"] = "off"
    if getattr(args, "also_lang", None):
        ov["also_languages"] = [x.strip().lower() for x in args.also_lang.split(",") if x.strip()]
    if getattr(args, "no_music", False):
        ov["music_volume"] = 0.0
    if getattr(args, "no_sfx", False):
        ov["sound_effects"] = False
    if getattr(args, "no_emoji", False):
        ov["caption_emoji"] = False
    if getattr(args, "no_jump_cuts", False):
        ov["clip_jump_cuts"] = False
    if getattr(args, "no_zoom", False):
        ov["clip_zoom"] = False
    if getattr(args, "no_upload", False):
        ov["upload"] = False
    if getattr(args, "publish_times", None):
        ov["publish_times"] = [t.strip() for t in args.publish_times.split(",") if t.strip()]
    if getattr(args, "publish_to", None):
        from .crosspost import PLATFORMS
        dest = [t.strip().lower() for t in args.publish_to.split(",") if t.strip()]
        bad = [d for d in dest if d not in PLATFORMS]
        if bad or not dest:
            raise ConfigError(f"--publish-to: unknown {', '.join(bad) or '(empty)'} (choose from {', '.join(PLATFORMS)})")
        ov["publish_to"] = dest
    s = s.with_overrides(**ov)
    if s.target_seconds:
        s.target_seconds = max(10, min(170, s.target_seconds))
    return s


def cmd_series_capabilities(args, settings: Settings) -> int:
    """Show implemented audiovisual paths without starting or contacting providers."""
    from .capabilities import capability_report

    report = capability_report()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    print("Inventario audiovisual · solo lectura · sin sondeos de red")
    runtime = report["runtime"]
    for name, available in runtime.items():
        print(f"  {name}: {'disponible' if available else 'no encontrado'}")
    labels = {
        "ready": "disponible en este entorno",
        "blocked_missing_runtime": "bloqueado: falta runtime local",
        "implemented_requires_authored_assets": "implementado: requiere recursos preparados",
        "optional_external_runtime_not_probed": "opcional: servicio externo no comprobado",
        "experimental_separate_pull_request": "experimental: PR separada, no integrada en esta rama",
        "experimental_disabled_not_production_ready": "experimental: remoto deshabilitado",
    }
    print("\nMétodos:")
    for item in report["capabilities"]:
        print(f"- {item['id']}: {labels.get(item['status'], item['status'])}")
        print(f"  Ejecución: {item['execution']} · Coste: {item['cost']}")
        for limitation in item["limitations"]:
            print(f"  Límite: {limitation}")
    print("\nPolítica: local/offline por defecto; sin descargas automáticas, generación remota ni publicación.")
    return 0


def cmd_series_plan_shot(args, settings: Settings) -> int:
    """Plan a shot using only verified capabilities and explicitly confirmed assets."""
    from .capabilities import plan_visual_method

    try:
        shot = json.loads(Path(args.manifest).expanduser().read_text(encoding="utf-8"))
        plan = plan_visual_method(shot)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"No se pudo planificar el plano: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0 if plan["status"] == "planned" else 1


def cmd_series_plan_episode(args, settings: Settings) -> int:
    """Build a read-only per-scene plan from a real series file and approved assets."""
    from .episode_capability_planner import plan_episode_visual_methods

    try:
        result = plan_episode_visual_methods(
            args.series_file,
            args.number,
            production_dir=args.production_dir,
        )
    except (OSError, ValueError, TypeError) as exc:
        print(f"No se pudo planificar el episodio: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["production_readiness"]["inputs_ready"] else 1


def cmd_series_benchmark(args, settings: Settings) -> int:
    """Render a deterministic local sample and report measured MP4 properties."""
    from .benchmark import run_benchmark

    try:
        result = run_benchmark(
            args.output_dir, width=args.width, height=args.height,
            fps=args.fps, duration=args.duration,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"No se pudo completar el benchmark audiovisual: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_series_write(args, settings: Settings) -> int:
    """Write a complete scene-by-scene screenplay; local model by default, remote only by opt-in."""
    from .llm import LLM
    from .series import load_project, save_project
    from .series_writer import generate_screenplay

    project_path = _find_series(_series_root(args, settings), args.series)
    project = load_project(project_path)
    episode = next((item for item in project.episodes if item.number == args.number), None)
    if episode is None:
        raise ValueError(f"No existe el episodio {args.number}.")
    if args.allow_remote:
        model_settings = settings
        print("Aviso: se utilizará el proveedor remoto configurado; puede generar costes según tu cuenta.")
    else:
        model_settings = settings.with_overrides(llm_provider="ollama", llm_model=args.model or "llama3.1")
        print(f"Modo local sin coste de API: Ollama ({args.model or 'llama3.1'}).")
    llm = LLM(model_settings)
    result = generate_screenplay(project, episode, llm, args.format)
    saved = save_project(project, project_path.parent.parent)
    output = Path(args.output) if args.output else (
        project_path.parent / "episodes" / f"episode-{episode.number:03d}" / "production" / "screenplay.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"✔ Guion completo guardado: {output}")
    print(f"✔ Proyecto actualizado: {saved}")
    print(f"Escenas: {result['scene_count']} · Duración estimada: {result['estimated_seconds']} s")
    print("Solo se ha escrito el guion. No se han generado imágenes, animado personajes ni publicado contenido.")
    return 0


def cmd_series_quality(args, settings: Settings) -> int:
    from .series import load_project
    from .series_studio import continuity_report, quality_report

    project = load_project(_find_series(_series_root(args, settings), args.series))
    episode = next((item for item in project.episodes if item.number == args.number), None)
    if episode is None:
        raise ValueError(f"No existe el episodio {args.number}.")
    report = quality_report(project, episode)
    continuity = continuity_report(project, episode)
    for check in report.checks:
        print(f"[{check.level.upper()}] {check.message}")
    for check in continuity["checks"]:
        print(f"[CONTINUITY:{check['level'].upper()}] {check['message']}")
    return 0 if report.passed and not any(c["level"] == "blocker" for c in continuity["checks"]) else 2


def cmd_series_pack(args, settings: Settings) -> int:
    from .series import load_project
    from .series_studio import build_production_pack

    project = load_project(_find_series(_series_root(args, settings), args.series))
    episode = next((item for item in project.episodes if item.number == args.number), None)
    if episode is None:
        raise ValueError(f"No existe el episodio {args.number}.")
    output = Path(args.output) if args.output else (
        _series_root(args, settings) / project.slug / "episodes" / f"episode-{episode.number:03d}" / "production"
    )
    result = build_production_pack(project, episode, output)
    print(f"✔ Paquete de producción exportado: {result}")
    print("Incluye guion, storyboard, guía visual, continuidad, plan de audio y manifiesto de recursos.")
    print("No genera imágenes/audio ni publica; requiere motores y aprobación humana.")
    return 0


def cmd_series_render(args, settings: Settings) -> int:
    """Render a reviewed episode using supplied scene artwork and the existing local video pipeline."""
    from .pipeline import Studio
    from .script import Scene as ScriptScene
    from .script import Script
    from .series import load_project, slugify
    from .series_studio import quality_report, style_guide

    project_path = _find_series(_series_root(args, settings), args.series)
    project = load_project(project_path)
    episode = next((item for item in project.episodes if item.number == args.number), None)
    if episode is None:
        raise ValueError(f"No existe el episodio {args.number}.")
    report = quality_report(project, episode)
    if not report.passed:
        raise ValueError("El episodio tiene bloqueos de calidad. Ejecuta 'series quality-check' y corrige el guion.")
    production_root = (project_path.parent / "episodes" / f"episode-{episode.number:03d}" / "production").resolve()
    scene_assets = production_root / "assets" / "scenes"
    missing = []
    for scene in episode.scenes:
        expected = scene_assets / f"scene-{scene.number:03d}-{slugify(scene.location)[:48]}.png"
        if not expected.is_file():
            missing.append(str(expected))
    if missing:
        raise FileNotFoundError(
            "Faltan imágenes de escena. Ejecuta 'series production-pack' y coloca una imagen PNG por escena "
            "en las rutas sugeridas del asset-manifest.json:\n" + "\n".join(missing)
        )
    guide = style_guide(project)
    script_scenes = []
    for scene in episode.scenes:
        lines = []
        for line in scene.dialogue:
            character = next((c for c in project.characters if c.id == line["character_id"]), None)
            label = character.name if character else line["character_id"]
            lines.append(f"{label}: {line['text']}")
        narration = " ".join(part for part in [scene.action, *lines] if part).strip()
        script_scenes.append(ScriptScene(
            narration=narration,
            search_query=scene.location,
            image_prompt=" ".join(filter(None, [guide["medium"], guide["rendering"], scene.visual_prompt])),
            speaker="A",
        ))
    script = Script(
        topic=project.title,
        title=f"{project.title} — {episode.title}",
        hook_text=script_scenes[0].narration[:100],
        scenes=script_scenes,
        description=episode.synopsis,
        hashtags=["#animacion", "#series", "#historias"],
        tags=["animación", "serie original", *project.genre],
        category="entertainment",
        style="story",
        language=project.language,
        cast=["Narrador"],
    )
    resolution = (1080, 1920) if args.format == "short" else (1920, 1080)
    render_root = project_path.parent / "episodes" / f"episode-{episode.number:03d}" / "renders"
    render_settings = settings.with_overrides(
        upload=False,
        offline=True,
        visual_sources=["local"],
        media_dir=str(scene_assets),
        output_dir=str(render_root),
        resolution=resolution,
        language=project.language,
        tts_engine="edge",
        music_volume=0.0,
        sound_effects=False,
        watermark="none",
        transition="fade",
        max_shot_seconds=0,
        end_cta="",
        target_seconds=sum(scene.estimated_seconds for scene in episode.scenes),
    )
    result = Studio(render_settings).make(script=script, upload=False, languages=[])
    if not result.ok:
        raise RuntimeError(result.error or "No se pudo renderizar el episodio.")
    episode.status = "rendered"
    if args.format == "short":
        episode.short_video = str(result.video)
    else:
        episode.long_video = str(result.video)
    from .series import save_project
    save_project(project, _series_root(args, settings))
    print(f"✔ Vídeo renderizado ({args.format}): {result.video}")
    print("Solo se ha creado un archivo local. No se ha subido ni publicado.")
    return 0




def cmd_series_inspect_gltf(args, settings: Settings) -> int:
    """Inspect a GLB character rig and facial animation metadata without rendering."""
    from .gltf_inspection import inspect_glb

    report = inspect_glb(args.model)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        destination = Path(args.output).expanduser()
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"No se sobrescribirá el informe existente: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered + "\\n", encoding="utf-8")
        print(f"✔ Auditoría GLB guardada: {destination}")
    if args.json or not args.output:
        print(rendered)
    else:
        face = report["facial_controls"]
        assessment = report["assessment"]
        print(
            f"Nodos: {report['node_count']} · mallas: {len(report['meshes'])} · "
            f"skeletons: {len(report['skins'])} · animaciones: {len(report['animations'])}"
        )
        print(f"Controles faciales candidatos: {', '.join(face['facial_name_candidates']) or 'ninguno'}")
        print(f"Listo para lip-sync (solo por metadatos): {'sí, requiere prueba visual' if assessment['lip_sync_ready'] else 'no detectado'}")
    return 0



def cmd_series_audio(args, settings: Settings) -> int:
    """Create character dialogue, music and SFX soundtrack from a local manifest."""
    from .audio import render_dialogue_audio

    output = Path(args.output) if args.output else Path(args.manifest).with_suffix(".mp3")
    result = render_dialogue_audio(
        args.manifest,
        output,
        timing_output=args.timing_output,
        max_duration=args.max_duration,
    )
    manifest_data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    engines = {
        row.get("engine", "edge_tts")
        for row in manifest_data.get("voice_configs", {}).values()
        if isinstance(row, dict)
    }
    if "qwen3_tts_cpp" in engines:
        engine_label = "Qwen3-TTS Base ICL local"
    elif "chatterbox" in engines:
        engine_label = "Chatterbox local"
    else:
        engine_label = "Edge TTS"
    print(f"✔ Banda sonora generada: {result}")
    if args.timing_output:
        print(f"✔ Calendario audiovisual generado: {args.timing_output}")
    print(f"Motor de voz: {engine_label}. Música y efectos proceden de archivos locales. Sin publicación.")
    return 0



def cmd_series_visuals(args, settings: Settings) -> int:
    """Preview by default; generation and creator approval are explicit actions."""
    if getattr(args, "approve_asset_id", None):
        if args.provider is not None or args.dry_run:
            raise ValueError("--approve-asset-id no se combina con --provider ni --dry-run.")
        from .localdream import approve_localdream_assets
        approved = approve_localdream_assets(args.manifest, args.approve_asset_id)
        print(f"✔ Recursos Local Dream aprobados explícitamente: {', '.join(approved)}")
        return 0
    if args.dry_run or args.provider is None:
        from .visuals import preview_cloudflare_visual_assets
        assets = preview_cloudflare_visual_assets(args.manifest)
        print(f"Preflight sin coste: {len(assets)} recursos visuales pendientes.")
        for asset in assets:
            print(f"  [{asset['kind']}] {asset['asset_id']}: {asset['path']}")
        print("No se ha contactado con ningún proveedor ni se ha consumido cuota.")
        if args.provider is None and not args.dry_run:
            print("Modo seguro: solo inspección. Para generar localmente, elige explícitamente --provider localdream.")
        return 0
    if args.provider == "localdream":
        from .localdream import generate_localdream_visual_assets
        generated = generate_localdream_visual_assets(
            args.manifest, server=args.localdream_server, negative_prompt=args.negative_prompt,
            width=args.width, height=args.height, steps=args.steps, cfg=args.cfg,
            scheduler=args.scheduler, use_opencl=args.use_opencl, timeout=args.timeout,
        )
        provider_name = "Local Dream en Android (loopback, sin nube)"
    elif args.provider == "cloudflare":
        from .visuals import generate_cloudflare_visual_assets
        generated = generate_cloudflare_visual_assets(args.manifest)
        provider_name = "Cloudflare Workers AI (FLUX.1 Schnell)"
    else:
        from .visuals import generate_visual_assets
        if not args.workflow:
            raise ValueError("ComfyUI necesita --workflow con un workflow API local.")
        generated = generate_visual_assets(
            args.manifest, args.workflow, server=args.server, positive_node=args.positive_node,
            negative_node=args.negative_node, negative_prompt=args.negative_prompt,
            timeout=args.timeout, allow_remote=args.allow_remote,
        )
        provider_name = "ComfyUI local"
    print(f"✔ Recursos visuales generados: {len(generated)}")
    for path in generated:
        print(f"  {path}")
    print(f"Proveedor: {provider_name}. No se ha publicado ni subido ningún contenido.")
    return 0


def cmd_series_produce(args, settings: Settings) -> int:
    """Produce an episode, register it in the shared history and optionally publish it."""
    from . import ffmpeg
    from .history import History
    from .pipeline import Studio
    from .series_production import produce_episode

    production_dir = Path(args.production_dir).expanduser().resolve()
    output = Path(args.output).expanduser().resolve() if args.output else (
        production_dir / "renders" / f"episode-{args.format}.mp4"
    )
    result = produce_episode(
        production_dir, output, format=args.format, workflow=args.workflow, cloudflare=getattr(args, "cloudflare", False),
        localdream=getattr(args, "localdream", False),
        localdream_server=getattr(args, "localdream_server", "http://127.0.0.1:8081"),
        localdream_width=getattr(args, "width", 384), localdream_height=getattr(args, "height", 672),
        localdream_steps=getattr(args, "steps", 20), localdream_cfg=getattr(args, "cfg", 7.0),
        localdream_scheduler=getattr(args, "scheduler", "dpm_karras"),
        localdream_opencl=getattr(args, "use_opencl", False), server=args.server,
        positive_node=args.positive_node, negative_node=args.negative_node, timeout=args.timeout,
        allow_remote=args.allow_remote,
    )

    screenplay_path = production_dir / "screenplay.json"
    if not screenplay_path.is_file():
        raise FileNotFoundError(f"Falta screenplay.json en {production_dir}; no se puede registrar el episodio.")
    screenplay = json.loads(screenplay_path.read_text(encoding="utf-8"))
    series_title = str(screenplay.get("series") or "Serie anime").strip()
    episode_title = str(screenplay.get("episode_title") or f"Episodio {screenplay.get('episode_number', '')}").strip()
    episode_number = screenplay.get("episode_number")
    title = f"{series_title} — {episode_title} #shorts"[:100]
    synopsis = str(screenplay.get("synopsis") or "").strip()
    genre = screenplay.get("genre") if isinstance(screenplay.get("genre"), list) else []
    tags = list(dict.fromkeys([str(x) for x in genre] + ["anime", "animación", "serie original"]))
    description = "\n\n".join(x for x in [synopsis, "#anime #shorts #serieoriginal"] if x)
    info = ffmpeg.probe(result)
    metadata_path = output.parent / "metadata.json"
    metadata = {}
    if metadata_path.is_file():
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            metadata = {}
    metadata.update({
        "title": title, "description": description, "tags": tags, "category_id": "24",
        "language": str(screenplay.get("language") or settings.language),
        "topic": series_title, "source": "series", "style": "anime",
        "duration": round(float(info["duration"]), 2),
        "resolution": f"{info['width']}x{info['height']}",
        "llm": "local-series-production", "voice": "character-dialogue",
        "episode_number": episode_number, "series": series_title,
    })
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    video_path = str(result.resolve())
    history = History(settings.data_path / "history.db")
    existing = history.find_by_video_path(video_path)
    fields = {
        "subject": series_title, "source": "series", "topic": series_title, "style": "anime",
        "language": metadata["language"], "title": title, "description": description,
        "tags": json.dumps(tags, ensure_ascii=False), "folder": str(result.parent.resolve()),
        "video_path": video_path, "duration": float(info["duration"]),
        "llm": metadata["llm"], "voice": metadata["voice"],
    }
    if existing:
        history.update_video(existing["id"], **fields)
        record_id = existing["id"]
        print(f"✔ Episodio actualizado en el historial: #{record_id}")
    else:
        record_id = history.add_video(**fields, status="rendered")
        print(f"✔ Episodio registrado en el historial: #{record_id}")

    print(f"✔ Episodio completo renderizado: {result}")
    if args.upload:
        status = Studio(settings).upload_record(record_id)
        print(f"Estado de publicación: {status}")
        return 0 if status in ("uploaded", "scheduled", "queued") else 1
    print("Listo para publicar con 'purffle-shorts upload --id " + str(record_id) + "'.")
    print("La publicación solo se inicia si se añade --upload a este comando o se ejecuta upload.")
    return 0


def cmd_series_produce_season(args, settings: Settings) -> int:
    """Run the prepared season in episode order; local writing and publishing opt-in."""
    from .series import load_project
    from .series_studio import build_production_pack, continuity_report, quality_report

    root = _series_root(args, settings)
    project_path = _find_series(root, args.series)
    project = load_project(project_path)
    season = next((item for item in project.seasons if item.number == args.season), None)
    if season is None:
        raise ValueError(f"No existe la temporada {args.season}.")

    for number in season.episode_numbers:
        project = load_project(project_path)
        episode = next((item for item in project.episodes if item.number == number), None)
        if episode is None:
            raise ValueError(f"La temporada {args.season} referencia el episodio {number}, pero no existe.")

        if not episode.scenes:
            print(f"\n===== E{number:03d}: escritura local =====")
            write_args = argparse.Namespace(
                series=args.series, number=number, format="short", model=args.model,
                allow_remote=False, output=None, directory=args.directory,
            )
            cmd_series_write(write_args, settings)
            project = load_project(project_path)
            episode = next(item for item in project.episodes if item.number == number)

        quality = quality_report(project, episode)
        continuity = continuity_report(project, episode)
        blockers = [item.message for item in quality.blockers]
        blockers.extend(item["message"] for item in continuity["checks"] if item["level"] == "blocker")
        if blockers:
            raise ValueError(f"Episodio {number}: producción detenida por calidad/continuidad: " + " ".join(blockers))

        production_dir = (
            project_path.parent / "episodes" / f"episode-{number:03d}" / "production"
        ).resolve()
        if not (production_dir / "production.json").is_file():
            build_production_pack(project, episode, production_dir)

        print(f"\n===== PRODUCCIÓN E{number:03d} — {episode.title} =====")
        produce_args = argparse.Namespace(
            production_dir=str(production_dir), output=None, format="short",
            workflow=args.workflow, cloudflare=getattr(args, "cloudflare", False),
            localdream=getattr(args, "localdream", False),
            localdream_server=getattr(args, "localdream_server", "http://127.0.0.1:8081"),
            width=getattr(args, "width", 384), height=getattr(args, "height", 672),
            steps=getattr(args, "steps", 20), cfg=getattr(args, "cfg", 7.0),
            scheduler=getattr(args, "scheduler", "dpm_karras"), use_opencl=getattr(args, "use_opencl", False),
            server=args.server, positive_node=args.positive_node, negative_node=args.negative_node,
            timeout=args.timeout, allow_remote=args.allow_remote,
            voice=args.voice, alternate_voice=args.alternate_voice, upload=args.upload,
        )
        status = cmd_series_produce(produce_args, settings)
        if status != 0:
            print(f"Temporada detenida en el episodio {number}; los episodios anteriores se conservan.")
            return status

        project = load_project(project_path)
        completed = next(item for item in project.episodes if item.number == number)
        completed.status = "rendered"
        completed.short_video = str(production_dir / "renders" / "episode-short.mp4")
        from .series import save_project
        save_project(project, root)

    print(f"\n✔ Temporada {args.season} procesada: {len(season.episode_numbers)} episodio(s).")
    if args.upload:
        print("La publicación se solicitó explícitamente y se procesó mediante el publicador configurado.")
    else:
        print("Los vídeos quedan registrados y preparados; no se ha iniciado ninguna publicación.")
    return 0


def cmd_series_animate(args, settings: Settings) -> int:
    """Animate transparent character cut-outs over supplied scene backgrounds, offline only."""
    from .motion import render_motion_manifest

    output = Path(args.output) if args.output else Path(args.manifest).with_suffix(".mp4")
    result = render_motion_manifest(
        args.manifest, output, audio_timing_path=getattr(args, "audio_timing", None)
    )
    print(f"✔ Animación 2D renderizada: {result}")
    print("Movimiento por fotogramas de capas PNG. Sin IA externa, sin publicación y sin subida.")
    return 0


def cmd_series_render_scene(args, settings: Settings) -> int:
    """Render measured in-character dialogue, rigged mouth motion and final MP4 offline."""
    from .scene_pipeline import render_narrative_scene

    output = Path(args.output)
    result = render_narrative_scene(
        args.audio_manifest, args.motion_manifest, output,
    )
    print(f"✔ Escena audiovisual renderizada: {result}")
    print("Voces por personaje, timing medido, lip-sync aproximado por visemas y mux de audio/vídeo.")
    print("Render local; sin proveedores remotos, sin publicación y sin subida.")
    return 0


def cmd_series_render_godot(args, settings: Settings) -> int:
    """Render a short 3D GLB scene on the native Android Godot worker."""
    from .godot_android import render_android_scene

    facial_timeline = None
    if args.facial_timeline and args.dialogue_text:
        raise ValueError("Usa --facial-timeline o --dialogue-text, no ambos.")
    if args.facial_timeline:
        timeline_path = Path(args.facial_timeline).expanduser()
        facial_timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
        if not isinstance(facial_timeline, list):
            raise ValueError("--facial-timeline debe contener un array JSON de cues.")
    elif args.dialogue_text:
        if not args.audio:
            raise ValueError("--dialogue-text necesita --audio para sincronizar la voz real.")
        from .facial_lipsync import build_spanish_viseme_timeline, probe_audio_duration

        transcript = Path(args.dialogue_text).expanduser().read_text(encoding="utf-8")
        word_timings = None
        if args.word_timings:
            word_timings = json.loads(Path(args.word_timings).expanduser().read_text(encoding="utf-8"))
            if not isinstance(word_timings, list):
                raise ValueError("--word-timings debe contener un array JSON de palabras.")
        audio_duration = min(args.duration, probe_audio_duration(args.audio))
        facial_timeline = build_spanish_viseme_timeline(
            transcript, audio_duration, word_timings=word_timings,
        )
        alignment = "palabras medidas" if word_timings else "estimación por texto y duración real del audio"
        print(f"Sincronización facial: {len(facial_timeline)} cues · {alignment} · {audio_duration:.2f} s")

    result = render_android_scene(
        args.model,
        args.output,
        animation=args.animation or "",
        duration=args.duration,
        fps=args.fps,
        width=args.width,
        height=args.height,
        audio_path=args.audio,
        facial_timeline=facial_timeline,
        host=args.host,
        port=args.port,
        timeout=args.timeout,
        launch_app=not args.no_launch,
    )
    print(f"✔ Escena Godot renderizada: {result.output}")
    print(f"GPU Android: {result.gpu_vendor} / {result.gpu_name} · renderizador: {result.renderer}")
    print(f"Fotogramas: {result.frames_rendered} · {result.fps} FPS · {result.duration:.2f} s")
    print("Render local en Android; FFmpeg/FFprobe local; sin publicación ni subida.")
    return 0


# ------------------------------------------------------------------------------------------ commands
def cmd_run(args, s: Settings) -> int:
    from .pipeline import Studio
    if args.batch:
        s.batch_size = args.batch
    if args.workers:
        s.workers = args.workers
    if args.delay is not None:
        s.batch_delay = args.delay
    line = live_line(args) if s.workers == 1 else None  # parallel videos would fight over one line
    try:
        studio = Studio(s, progress=line)
        if line:
            line.eta_fn = studio.eta
        produced = studio.autopilot(count=args.count, once=args.once, topic=args.topic, source=args.source)
    finally:
        end_live(line)
    return 0 if produced or not (args.count or args.once) else 1


def cmd_make(args, s: Settings) -> int:
    from .pipeline import Studio
    line = live_line(args)
    studio = Studio(s, progress=line)
    if line:
        line.eta_fn = studio.eta
    ok = 0
    try:
        for _ in range(max(1, args.count or 1)):
            r = studio.make(args.topic, source=args.source, script_file=args.script, url=args.url,
                            document=args.from_file)
            end_live(line)
            for x in [r, *r.variants]:
                ok += x.ok
                print_result(x)
            if line:
                _Console.live = line
    finally:
        end_live(line)
    return 0 if ok else 1


def _posts(r) -> str:
    return "".join(f"\n  {p}: {v.get('status')}" + (f" {v['url']}" if v.get("url") else "")
                   + (f" ({v['error']})" if v.get("error") else "") for p, v in (getattr(r, "posts", None) or {}).items())


def print_result(r) -> None:
    if not r.ok:
        print(f"\n✘ {r.language + ' ' if r.language else ''}failed: {r.error}" + _posts(r))
        return
    kind = "virality score" if r.reason else "retention score"
    score = f"\n  {kind}: {r.score}/100" if r.score is not None else ""
    if r.reason:
        score += f" ({r.reason})"
    print(f"\n✔ {r.title}\n  folder: {r.folder}\n  status: {r.status}{score}"
          + (f"\n  https://youtube.com/shorts/{r.youtube_id}" if r.youtube_id else "") + _posts(r))


def cmd_demo(args, s: Settings) -> int:
    from .pipeline import Studio
    s = s.with_overrides(offline=True, upload=False)
    print("Demo: offline script + free neural voice + generated backgrounds. No API keys used.\n")
    line = live_line(args)
    studio = Studio(s, progress=line)
    if line:
        line.eta_fn = studio.eta
    try:
        r = studio.make(args.topic, style=s.style if s.style != "auto" else None)
    finally:
        end_live(line)
    if r.ok:
        print(f"\n✔ Demo video: {r.video}\n  (cover.jpg, captions.srt and metadata.json are next to it)")
        return 0
    print(f"\n✘ Demo failed: {r.error}")
    return 1


def cmd_upload(args, s: Settings) -> int:
    from .pipeline import Studio
    studio = Studio(s)
    if args.pending:
        n = studio.flush_queue(include_rendered=True)
        print(f"Uploaded {n} video(s). Remaining today: {max(0, studio.quota_left())}")
        return 0
    if args.id:
        from .pipeline import Result
        rec = studio.history.get(args.id)
        if not rec:
            print(f"No video #{args.id} (see `history`).")
            return 1
        r = Result(True, rec["title"], Path(rec["folder"]) if rec["folder"] else None, status=rec["status"],
                   record_id=args.id, youtube_id=rec.get("youtube_id"))
        status = studio.upload_record(args.id, r)
        r.status = status
        if status not in ("uploaded", "scheduled", "queued"):
            r.ok = False
            r.error = r.error or (studio.history.get(args.id) or {}).get("error") or status
        print_result(r)
        return 0 if status in ("uploaded", "scheduled") else 1
    print("Use --pending (everything not yet uploaded) or --id N (see `history`).")
    return 2


def cmd_auth(args, s: Settings) -> int:
    from . import youtube
    youtube.get_credentials(s, interactive=True, extra_scopes=youtube.auth_scopes(s))
    print(f"✔ YouTube authorized. Token saved to {s.token_file}")
    return 0


def cmd_history(args, s: Settings) -> int:
    from .history import History
    h = History(s.data_path / "history.db")
    rows = h.recent(args.limit)
    if not rows:
        print("No videos yet.")
        return 0
    print(f"{'ID':>4}  {'CREATED':19}  {'STATUS':9}  TITLE")
    for r in rows:
        link = f"  https://youtube.com/shorts/{r['youtube_id']}" if r["youtube_id"] else ""
        print(f"{r['id']:>4}  {r['created_at'][:19]:19}  {r['status']:9}  {r['title']}{link}")
    print("\n" + ", ".join(f"{k}: {v}" for k, v in h.stats().items()))
    return 0


def cmd_providers(args, s: Settings) -> int:
    from .llm import PRESETS, _key_for, ollama_models, ollama_url
    from .utils import http

    def running(name: str) -> bool:
        if name == "ollama":
            return ollama_models(ollama_url()) is not None
        try:
            return http().get(PRESETS[name].base_url + "/models", timeout=1.5).ok
        except Exception:
            return False

    print(f"{'PROVIDER':11} {'READY':8} {'DEFAULT MODEL':42} KEY")
    for name, p in PRESETS.items():
        ready = ("running" if running(name) else "off") if p.local else ("yes" if _key_for(p, s) else "-")
        keys = " / ".join(p.key_envs) or "(none)"
        print(f"{name:11} {ready:8} {p.default_model or '(LLM_MODEL)':42} {keys}")
    print("\nPick with LLM_PROVIDER / --provider and LLM_MODEL / --model. Any model the provider offers works.")
    return 0


def cmd_voices(args, s: Settings) -> int:
    from .tts import list_edge_voices
    voices = list_edge_voices(args.lang or s.language)
    for v in voices:
        print(f"{v['ShortName']:40} {v['Gender']:7} {v['Locale']}")
    print(f"\n{len(voices)} voices. Use one with TTS_VOICE=<name> or --voice <name>.")
    return 0


def cmd_doctor(args, s: Settings) -> int:
    from .doctor import checks
    print(f"PurffleShorts {__version__} — environment check\n")
    results = checks(s)
    for c in results:
        mark = {True: "✔", False: "✘", None: "•"}[c["ok"]]
        print(f" {mark} {c['label']}{': ' + c['detail'] if c['detail'] else ''}")
    ok = all(c["ok"] is not False for c in results)
    print("\nAll good." if ok else "\nFix the ✘ items above, then run again.")
    return 0 if ok else 1


def cmd_studio(args, s: Settings) -> int:
    from .studio import serve
    serve(s, host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_plan(args, s: Settings) -> int:
    from . import analytics
    from .pipeline import Studio
    from .planner import plan_ideas
    studio = Studio(s)
    insights = analytics.insights(studio.history) if s.learn_from_stats else ""
    ideas = plan_ideas(studio.llm, s, studio.history, args.count, args.niche, insights)
    for i in ideas:
        print(f"{i['id']:>4}  {i['style'] or 'auto':12} {i['subject']}\n      {i['notes']}")
    queued = len(studio.history.ideas("pending"))
    print(f"\n{len(ideas)} idea(s) added. {queued} waiting in the queue; `run` and `make` use them first.")
    return 0 if ideas else 1


def cmd_ideas(args, s: Settings) -> int:
    from .history import History
    h = History(s.data_path / "history.db")
    if args.add:
        print(f"Added idea #{h.add_idea(args.add, args.style or '')}")
        return 0
    if args.remove:
        h.delete_idea(args.remove)
        print(f"Removed idea #{args.remove}")
        return 0
    if args.clear:
        for i in h.ideas("pending"):
            h.delete_idea(i["id"])
        print("Queue cleared.")
        return 0
    rows = h.ideas("pending")
    if not rows:
        print("The idea queue is empty. Fill it with:  purffle-shorts plan --count 10")
        return 0
    for i in rows:
        print(f"{i['id']:>4}  {i['style'] or 'auto':12} {i['subject']}" + (f"\n      {i['notes']}" if i["notes"] else ""))
    return 0


def cmd_clip(args, s: Settings) -> int:
    from .clipper import make_clips
    from .pipeline import Studio
    line = live_line(args)
    try:
        results = make_clips(Studio(s, progress=line), args.source, count=args.count, crop=args.crop,
                             min_seconds=args.min_seconds, max_seconds=args.max_seconds, brief=args.prompt or "")
    finally:
        end_live(line)
    for r in results:
        print_result(r)
    return 0 if any(r.ok for r in results) else 1


def cmd_stats(args, s: Settings) -> int:
    from .analytics import sync_stats
    from .history import History
    h = History(s.data_path / "history.db")
    n = sync_stats(s, h)
    rows = [r for r in h.recent(500) if r.get("views") is not None]
    if not rows:
        print("No stats yet." + ("" if n else " Upload some videos first, and set YOUTUBE_API_KEY or run `auth` "
                                         "again with LEARN_FROM_STATS=true."))
        return 0 if n or not h.live_video_ids() else 1
    rows.sort(key=lambda r: r["views"], reverse=True)
    print(f"{'VIEWS':>9} {'LIKES':>7} {'SCORE':>5}  TITLE")
    for r in rows[:args.limit]:
        score = r["score"] if r.get("score") is not None else "-"
        print(f"{r['views']:>9,} {r['likes'] or 0:>7,} {score:>5}  {r['title']}")
    from .analytics import calibration
    cal = calibration(h)
    rho = cal["score_vs_views"]
    corr = f"ρ = {rho:.2f}, " if rho is not None else ""
    print(f"\nRetention score vs views: {corr}{cal['verdict']} ({cal['scored']} scored video(s) public for 2+ days)")
    if cal["styles"]:
        print("Median views by format: " + ", ".join(f"{x['style']} {x['median_views']:,} ({x['videos']})"
                                                     for x in cal["styles"][:6]))
    if cal["hours"]:
        print("Best publish hours (local): " + ", ".join(f"{x['hour']:02d}:00 {x['median_views']:,}"
                                                         for x in cal["hours"]))
    return 0


def cmd_mcp(args, s: Settings) -> int:
    from .mcp_server import Server
    Server(s).serve()
    return 0


def cmd_series_init(args, s: Settings) -> int:
    from .series import SeriesProject, save_project

    genres = [x.strip().lower() for x in args.genre.split(",") if x.strip()]
    formats = [x.strip().lower() for x in args.formats.split(",") if x.strip()]
    project = SeriesProject(
        title=args.title,
        genre=genres,
        visual_style=args.visual_style,
        formats=formats,
        language=args.lang or s.language,
        audience=args.audience,
        premise=args.premise or "",
    )
    path = save_project(project, args.output or (s.data_path / "series"))
    print(f"✔ Proyecto de serie creado: {path}")
    print("Este comando solo crea la biblia inicial; no genera ni publica vídeos.")
    return 0


def cmd_series_list(args, s: Settings) -> int:
    from .series import load_project

    root = Path(args.directory or (s.data_path / "series"))
    if not root.exists():
        print(f"No hay proyectos todavía: {root}")
        return 0
    projects = sorted(root.glob("*/series.json"))
    if not projects:
        print(f"No hay proyectos todavía: {root}")
        return 0
    for path in projects:
        project = load_project(path)
        print(f"{project.title} — {', '.join(project.genre)} — {project.visual_style} — {', '.join(project.formats)}")
    return 0


def _series_root(args, settings: Settings) -> Path:
    return Path(args.directory or (settings.data_path / "series"))


def _find_series(root: Path, slug: str) -> Path:
    from .series import slugify
    path = (root / slugify(slug) / "series.json").resolve()
    if path.parent.parent != root.expanduser().resolve():
        raise ValueError("Ruta de serie no válida.")
    if not path.is_file():
        raise FileNotFoundError(f"No existe la serie: {slug}. Usa 'series list'.")
    return path


def cmd_series_season_add(args, settings: Settings) -> int:
    from .series import SeasonPlan, add_season, load_project, save_project
    root = _series_root(args, settings)
    path = _find_series(root, args.series)
    project = load_project(path)
    season = SeasonPlan(
        number=args.number, title=args.title, objective=args.objective or "",
        synopsis=args.synopsis or "",
        episode_numbers=[int(x) for x in args.episodes.split(",") if x.strip()],
        planned_reveals=[x.strip() for x in (args.reveals or "").split("|") if x.strip()],
        finale=args.finale or "",
    )
    add_season(project, season)
    saved = save_project(project, root)
    print(f"✔ Temporada {season.number} añadida a {project.title}: {saved}")
    return 0


def cmd_series_episode_add(args, settings: Settings) -> int:
    from .series import Episode, Scene, add_episode, load_project, save_project
    root = _series_root(args, settings)
    path = _find_series(root, args.series)
    project = load_project(path)
    scenes = []
    if args.scenes_json:
        with Path(args.scenes_json).open(encoding="utf-8") as handle:
            raw = json.load(handle)
        if not isinstance(raw, list):
            raise ValueError("--scenes-json debe contener una lista JSON de escenas.")
        scenes = [Scene(**item) for item in raw]
    episode = Episode(
        number=args.number, title=args.title, synopsis=args.synopsis or "",
        scenes=scenes, cliffhanger=args.cliffhanger or "",
        canon_facts=[x.strip() for x in (args.canon or "").split("|") if x.strip()],
    )
    add_episode(project, episode, args.season)
    saved = save_project(project, root)
    print(f"✔ Episodio {episode.number} añadido: {saved}")
    print("Guion estructurado guardado. Aún no se ha generado ni publicado vídeo.")
    return 0


def cmd_series_episode_list(args, settings: Settings) -> int:
    from .series import load_project
    project = load_project(_find_series(_series_root(args, settings), args.series))
    for episode in sorted(project.episodes, key=lambda item: item.number):
        print(f"E{episode.number:02d} · {episode.title} · {episode.status} · {len(episode.scenes)} escena(s)")
    if not project.episodes:
        print("Esta serie todavía no tiene episodios.")
    return 0


def cmd_series_screenplay(args, settings: Settings) -> int:
    from .series import episode_manifest, load_project
    project = load_project(_find_series(_series_root(args, settings), args.series))
    episode = next((item for item in project.episodes if item.number == args.number), None)
    if episode is None:
        raise ValueError(f"No existe el episodio {args.number}.")
    manifest = episode_manifest(project, episode)
    output = Path(args.output) if args.output else (
        _series_root(args, settings) / project.slug / "episodes" / f"episode-{episode.number:03d}" / "screenplay.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"✔ Guion estructurado exportado: {output}")
    print("Este manifiesto sirve de entrada a futuros motores visuales y de audio; no renderiza.")
    return 0


def cmd_series_outline(args, settings: Settings) -> int:
    from .series import load_project
    from .story_engine import export_episode_blueprint

    root = _series_root(args, settings)
    project = load_project(_find_series(root, args.series))
    episode = next((item for item in project.episodes if item.number == args.number), None)
    if episode is None:
        raise ValueError(f"No existe el episodio {args.number}.")
    output = Path(args.output) if args.output else (
        root / project.slug / "episodes" / f"episode-{episode.number:03d}" / f"outline-{args.format}.json"
    )
    result = export_episode_blueprint(project, episode, output, args.format, args.seconds)
    print(f"✔ Escaleta narrativa exportada: {result}")
    print("Incluye beats por género y tiempos orientativos. Es una escaleta editable, no un guion dialogado.")
    print("No usa IA externa, no genera medios y no publica.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="purffle-shorts", description="Autonomous AI YouTube Shorts studio.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command")

    r = sub.add_parser("run", help="autopilot: make (and upload) Shorts on a loop")
    _common(r)
    r.add_argument("--count", type=int, help="stop after N successful videos")
    r.add_argument("--once", action="store_true", help="run a single batch, then exit")
    r.add_argument("--batch", type=int, help="videos per batch")
    r.add_argument("--workers", type=int, help="videos made in parallel")
    r.add_argument("--delay", type=int, help="seconds between batches")
    r.set_defaults(func=cmd_run)

    m = sub.add_parser("make", help="make one video now")
    _common(m)
    m.add_argument("--count", type=int, default=1)
    m.add_argument("--script", metavar="FILE",
                   help="render your own script JSON (e.g. an edited script.json) instead of asking the LLM")
    m.add_argument("--url", help="make the video from a web page (article, blog post, docs)")
    m.add_argument("--from-file", metavar="FILE", help="make the video from a .txt/.md/.html document")
    m.set_defaults(func=cmd_make)

    c = sub.add_parser("clip", help="cut a long video (file or URL) into captioned Shorts of its best moments")
    _common(c)
    c.add_argument("source", help="video file, or a URL (needs: pip install yt-dlp)")
    c.add_argument("--count", type=int, default=3, help="how many clips (default 3)")
    c.add_argument("--crop", choices=["center", "blur", "face"], default="center",
                   help="center = fill the frame; blur = whole picture over a blurred copy; "
                        "face = follow the speaker's face (pip install opencv-python-headless)")
    c.add_argument("--prompt", metavar="BRIEF",
                   help='what to look for, e.g. "the funniest moments" or "every tip about sleep" (needs an LLM)')
    c.add_argument("--no-jump-cuts", action="store_true", help="keep the pauses and filler sounds")
    c.add_argument("--no-zoom", action="store_true", help="no punch-in zoom between sentences")
    c.add_argument("--min-seconds", type=int, default=20)
    c.add_argument("--max-seconds", type=int, default=58)
    c.set_defaults(func=cmd_clip)

    pl = sub.add_parser("plan", help="let the AI plan a batch of video ideas into the queue")
    _common(pl)
    pl.add_argument("--count", type=int, default=10)
    pl.set_defaults(func=cmd_plan)

    ide = sub.add_parser("ideas", help="show or edit the idea queue")
    ide.add_argument("--add", metavar="SUBJECT", help="queue an idea")
    ide.add_argument("--style", help="format for --add")
    ide.add_argument("--remove", type=int, metavar="ID")
    ide.add_argument("--clear", action="store_true", help="remove every pending idea")
    ide.add_argument("--env-file")
    ide.set_defaults(func=cmd_ideas)

    stt = sub.add_parser("stats", help="refresh and show view counts of your uploaded videos")
    stt.add_argument("--limit", type=int, default=25)
    stt.add_argument("--env-file")
    stt.add_argument("-v", "--verbose", action="store_true")
    stt.set_defaults(func=cmd_stats)

    mc = sub.add_parser("mcp", help="run as an MCP server (stdio) for Claude Desktop, Claude Code, Cursor...")
    mc.add_argument("--env-file")
    mc.add_argument("-v", "--verbose", action="store_true")
    mc.set_defaults(func=cmd_mcp)

    d = sub.add_parser("demo", help="render a sample Short with no API keys")
    _common(d)
    d.set_defaults(func=cmd_demo)

    up = sub.add_parser("upload", help="publish rendered or queued videos (YouTube and PUBLISH_TO networks)")
    _common(up)
    up.add_argument("--pending", action="store_true", help="publish everything rendered or queued")
    up.add_argument("--id", type=int, help="publish one video by history id (retries only what didn't go out)")
    up.set_defaults(func=cmd_upload)

    for name, func, helptext in [("auth", cmd_auth, "connect your YouTube channel (OAuth)"),
                                 ("doctor", cmd_doctor, "check ffmpeg, the LLM, voices, keys and YouTube setup"),
                                 ("providers", cmd_providers, "list supported LLM providers")]:
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--env-file")
        sp.add_argument("-v", "--verbose", action="store_true")
        sp.set_defaults(func=func)

    h = sub.add_parser("history", help="list videos made so far")
    h.add_argument("--limit", type=int, default=25)
    h.add_argument("--env-file")
    h.set_defaults(func=cmd_history)

    v = sub.add_parser("voices", help="list free neural voices (edge-tts)")
    v.add_argument("--lang", help="filter by language/locale, e.g. en, en-GB, hi")
    v.add_argument("--env-file")
    v.set_defaults(func=cmd_voices)

    series = sub.add_parser("series", help="create and inspect original animated series projects")
    series_sub = series.add_subparsers(dest="series_command", required=True)
    si = series_sub.add_parser("init", help="create a validated series bible (no rendering or publishing)")
    si.add_argument("--title", required=True)
    si.add_argument("--genre", default="drama", help="comma-separated genres, e.g. fantasy,action,mystery")
    si.add_argument("--visual-style", choices=["anime", "2d", "3d", "manhwa", "comic", "cinematic", "storybook", "mixed"], default="anime")
    si.add_argument("--formats", choices=["short"], default="short", help="Purffle solo produce capítulos cortos verticales 9:16")
    si.add_argument("--lang", default="es")
    si.add_argument("--audience", default="general")
    si.add_argument("--premise", default="")
    si.add_argument("--output", help="project root (default: DATA_PATH/series)")
    si.add_argument("--env-file")
    si.set_defaults(func=cmd_series_init)
    plan_shot = series_sub.add_parser(
        "plan-shot",
        help="select a shot method from verified capabilities and confirmed assets without generating media",
    )
    plan_shot.add_argument("--manifest", required=True, help="JSON with preferred_methods and boolean assets")
    plan_shot.set_defaults(func=cmd_series_plan_shot)
    caps = series_sub.add_parser("capabilities", help="inspect available audiovisual methods without contacting providers")
    caps.add_argument("--json", action="store_true", help="print the complete capability inventory as JSON")
    inspect_gltf = series_sub.add_parser(
        "inspect-gltf",
        help="inspect a character GLB for skeleton, facial controls and animation tracks (read-only)",
    )
    inspect_gltf.add_argument("--model", required=True, help="path to a local GLB character model")
    inspect_gltf.add_argument("--json", action="store_true", help="print the complete report as JSON")
    inspect_gltf.add_argument("--output", help="write the report to a new JSON file; never overwrites")
    inspect_gltf.set_defaults(func=cmd_series_inspect_gltf)
    caps.set_defaults(func=cmd_series_capabilities)
    plan_episode = series_sub.add_parser(
        "plan-episode",
        help="plan each episode scene from its series file and explicitly approved local assets (read-only)",
    )
    plan_episode.add_argument("--series-file", required=True, help="path to the validated series.json")
    plan_episode.add_argument("--number", type=int, required=True, help="episode number")
    plan_episode.add_argument("--production-dir", help="production pack directory (default: adjacent episode production folder)")
    plan_episode.set_defaults(func=cmd_series_plan_episode)
    benchmark = series_sub.add_parser(
        "benchmark",
        help="render a synthetic local portrait sample and measure the MP4 export (no providers or publishing)",
    )
    benchmark.add_argument("--output-dir", required=True, help="new/empty output folder; existing assets are never overwritten")
    benchmark.add_argument("--width", type=int, default=360)
    benchmark.add_argument("--height", type=int, default=640)
    benchmark.add_argument("--fps", type=int, default=12)
    benchmark.add_argument("--duration", type=float, default=3.0)
    benchmark.set_defaults(func=cmd_series_benchmark)
    sl = series_sub.add_parser("list", help="list saved series projects")
    sl.add_argument("--directory")
    sl.add_argument("--env-file")
    sl.set_defaults(func=cmd_series_list)
    ss = series_sub.add_parser("season-add", help="add a season plan to a series")
    ss.add_argument("--series", required=True, help="series title/slug")
    ss.add_argument("--number", type=int, required=True)
    ss.add_argument("--title", required=True)
    ss.add_argument("--objective", default="")
    ss.add_argument("--synopsis", default="")
    ss.add_argument("--episodes", default="", help="comma-separated planned episode numbers; minimum 5 per season")
    ss.add_argument("--reveals", default="", help="planned reveals separated by |")
    ss.add_argument("--finale", default="")
    ss.add_argument("--directory")
    ss.add_argument("--env-file")
    ss.set_defaults(func=cmd_series_season_add)
    ea = series_sub.add_parser("episode-add", help="add an episode and optional scene JSON")
    ea.add_argument("--series", required=True)
    ea.add_argument("--number", type=int, required=True)
    ea.add_argument("--title", required=True)
    ea.add_argument("--synopsis", default="")
    ea.add_argument("--season", type=int)
    ea.add_argument("--scenes-json", help="path to a JSON list of scenes")
    ea.add_argument("--cliffhanger", default="")
    ea.add_argument("--canon", default="", help="canon facts separated by |")
    ea.add_argument("--directory")
    ea.add_argument("--env-file")
    ea.set_defaults(func=cmd_series_episode_add)
    el = series_sub.add_parser("episode-list", help="list episodes in a series")
    el.add_argument("--series", required=True)
    el.add_argument("--directory")
    el.add_argument("--env-file")
    el.set_defaults(func=cmd_series_episode_list)
    so = series_sub.add_parser("outline", help="create an offline genre-aware episode beat sheet")
    so.add_argument("--series", required=True)
    so.add_argument("--number", type=int, required=True)
    so.add_argument("--format", choices=["short"], default="short")
    so.add_argument("--seconds", type=int, help="duración objetivo: 30-60 segundos")
    so.add_argument("--output")
    so.add_argument("--directory")
    so.add_argument("--env-file")
    so.set_defaults(func=cmd_series_outline)
    sp = series_sub.add_parser("screenplay", help="export a validated episode screenplay manifest")
    sp.add_argument("--series", required=True)
    sp.add_argument("--number", type=int, required=True)
    sp.add_argument("--output")
    sp.add_argument("--directory")
    sp.add_argument("--env-file")
    sp.set_defaults(func=cmd_series_screenplay)


    sw = series_sub.add_parser("write", help="write a complete screenplay using a local model by default")
    sw.add_argument("--series", required=True)
    sw.add_argument("--number", type=int, required=True)
    sw.add_argument("--format", choices=["short"], default="short")
    sw.add_argument("--model", default="llama3.1", help="local Ollama model (no API cost)")
    sw.add_argument("--allow-remote", action="store_true", help="explicitly allow the configured remote LLM provider")
    sw.add_argument("--output")
    sw.add_argument("--directory")
    sw.add_argument("--env-file")
    sw.set_defaults(func=cmd_series_write)

    sq = series_sub.add_parser("quality-check", help="run continuity and production checks")
    sq.add_argument("--series", required=True)
    sq.add_argument("--number", type=int, required=True)
    sq.add_argument("--directory")
    sq.add_argument("--env-file")
    sq.set_defaults(func=cmd_series_quality)
    pk = series_sub.add_parser("production-pack", help="export visual/audio handoff manifests")
    pk.add_argument("--series", required=True)
    pk.add_argument("--number", type=int, required=True)
    pk.add_argument("--output")
    pk.add_argument("--directory")
    pk.add_argument("--env-file")
    pk.set_defaults(func=cmd_series_pack)


    sr = series_sub.add_parser("render", help="render an episode from supplied scene artwork; never uploads")
    sr.add_argument("--series", required=True)
    sr.add_argument("--number", type=int, required=True)
    sr.add_argument("--format", choices=["short"], default="short")
    sr.add_argument("--directory")
    sr.add_argument("--env-file")
    sr.set_defaults(func=cmd_series_render)

    aud = series_sub.add_parser("audio", help="synthesize character dialogue and mix local music/SFX")
    aud.add_argument("--manifest", required=True, help="audio JSON manifest with character voices and scene dialogue")
    aud.add_argument("--output", help="output MP3 path (default: manifest path with .mp3)")
    aud.add_argument("--timing-output", help="optional JSON path for measured scene timing")
    aud.add_argument("--max-duration", type=float, help="optional maximum total soundtrack duration in seconds")
    aud.add_argument("--env-file")
    aud.set_defaults(func=cmd_series_audio)

    vis = series_sub.add_parser("visuals", help="preview pending artwork; generation requires an explicit provider")
    vis.add_argument("--manifest", required=True, help="asset-manifest.json from production-pack")
    vis.add_argument("--provider", choices=["localdream", "comfyui", "cloudflare"], help="explicit provider; omitted means offline preflight only")
    vis.add_argument("--approve-asset-id", action="append", help="explicitly approve a reviewed Local Dream asset (repeat for multiple IDs)")
    vis.add_argument("--dry-run", action="store_true", help="list selected assets without network calls or quota use")
    vis.add_argument("--workflow", help="ComfyUI workflow exported in API format (required for comfyui)")
    vis.add_argument("--server", default="http://127.0.0.1:8188")
    vis.add_argument("--localdream-server", default="http://127.0.0.1:8081", help="Local Dream loopback API (same Android device)")
    vis.add_argument("--width", type=int, default=384, help="Local Dream SD1.5 width (multiple of 8)")
    vis.add_argument("--height", type=int, default=672, help="Local Dream SD1.5 height (multiple of 8)")
    vis.add_argument("--steps", type=int, default=20, help="Local Dream sampling steps")
    vis.add_argument("--cfg", type=float, default=7.0, help="Local Dream CFG scale")
    vis.add_argument("--scheduler", default="dpm_karras", help="Local Dream scheduler; default matches DPM++ 2M + Karras")
    vis.add_argument("--use-opencl", action="store_true", help="opt in to Local Dream OpenCL on CPU mode")
    vis.add_argument("--positive-node", default="6", help="workflow node ID for positive prompt")
    vis.add_argument("--negative-node", default="7", help="workflow node ID for negative prompt")
    vis.add_argument("--negative-prompt", default="text, watermark, logo, low quality, malformed anatomy, extra limbs")
    vis.add_argument("--timeout", type=int, default=900)
    vis.add_argument("--allow-remote", action="store_true", help="allow a non-local ComfyUI host explicitly")
    vis.add_argument("--env-file")
    vis.set_defaults(func=cmd_series_visuals)

    prod = series_sub.add_parser("produce", help="generate artwork (optional), animate characters, add voices and mux an episode")
    prod.add_argument("--production-dir", required=True, help="folder exported by series production-pack")
    prod.add_argument("--format", choices=["short"], default="short")
    prod.add_argument("--output", help="final MP4 path")
    prod.add_argument("--workflow", help="optional local ComfyUI API workflow JSON; omit to use existing artwork")
    prod.add_argument("--cloudflare", action="store_true", help="generate missing artwork with Cloudflare Workers AI free allowance")
    prod.add_argument("--localdream", action="store_true", help="generate missing artwork through Local Dream on this Android device")
    prod.add_argument("--localdream-server", default="http://127.0.0.1:8081")
    prod.add_argument("--width", type=int, default=384)
    prod.add_argument("--height", type=int, default=672)
    prod.add_argument("--steps", type=int, default=20)
    prod.add_argument("--cfg", type=float, default=7.0)
    prod.add_argument("--scheduler", default="dpm_karras")
    prod.add_argument("--use-opencl", action="store_true")
    prod.add_argument("--server", default="http://127.0.0.1:8188")
    prod.add_argument("--positive-node", default="6")
    prod.add_argument("--negative-node", default="7")
    prod.add_argument("--timeout", type=int, default=900)
    prod.add_argument("--allow-remote", action="store_true", help="explicitly allow a remote ComfyUI server")
    prod.add_argument("--voice", default="es-MX-DaliaNeural", help="default free Mexican Spanish voice")
    prod.add_argument("--alternate-voice", default="es-MX-JorgeNeural", help="alternating free Spanish voice")
    prod.add_argument("--upload", action="store_true",
                      help="register the completed episode and publish it through the configured destinations")
    prod.add_argument("--env-file")
    prod.set_defaults(func=cmd_series_produce)

    season_prod = series_sub.add_parser(
        "produce-season", help="write missing scripts locally and produce every episode in a season"
    )
    season_prod.add_argument("--series", required=True, help="series title/slug")
    season_prod.add_argument("--season", type=int, required=True)
    season_prod.add_argument("--model", default="llama3.1", help="local Ollama model for missing screenplays")
    season_prod.add_argument("--workflow", help="optional ComfyUI API workflow for missing artwork")
    season_prod.add_argument("--cloudflare", action="store_true", help="generate missing artwork with Cloudflare Workers AI free allowance")
    season_prod.add_argument("--localdream", action="store_true", help="generate missing artwork through Local Dream on this Android device")
    season_prod.add_argument("--localdream-server", default="http://127.0.0.1:8081")
    season_prod.add_argument("--width", type=int, default=384)
    season_prod.add_argument("--height", type=int, default=672)
    season_prod.add_argument("--steps", type=int, default=20)
    season_prod.add_argument("--cfg", type=float, default=7.0)
    season_prod.add_argument("--scheduler", default="dpm_karras")
    season_prod.add_argument("--use-opencl", action="store_true")
    season_prod.add_argument("--server", default="http://127.0.0.1:8188")
    season_prod.add_argument("--positive-node", default="6")
    season_prod.add_argument("--negative-node", default="7")
    season_prod.add_argument("--timeout", type=int, default=900)
    season_prod.add_argument("--allow-remote", action="store_true",
                             help="explicitly allow a remote ComfyUI server")
    season_prod.add_argument("--voice", default="es-MX-DaliaNeural", help="default free Mexican Spanish voice")
    season_prod.add_argument("--alternate-voice", default="es-MX-JorgeNeural", help="second free Mexican Spanish voice")
    season_prod.add_argument("--upload", action="store_true",
                             help="publish each completed episode (explicit opt-in)")
    season_prod.add_argument("--directory")
    season_prod.add_argument("--env-file")
    season_prod.set_defaults(func=cmd_series_produce_season)

    scene_render = series_sub.add_parser(
        "render-scene",
        help="synthesize each character voice, drive its rigged mouth and mux a scene offline",
    )
    scene_render.add_argument("--audio-manifest", required=True, help="Qwen3 character voice and dialogue manifest")
    scene_render.add_argument("--motion-manifest", required=True, help="motion manifest with one rigged mouth per speaker")
    scene_render.add_argument("--output", required=True, help="final MP4 path; existing files are never overwritten")
    scene_render.add_argument("--env-file")
    scene_render.set_defaults(func=cmd_series_render_scene)

    sa = series_sub.add_parser("animate", help="animate supplied transparent character PNG layers offline")
    sa.add_argument("--manifest", required=True, help="JSON motion manifest with backgrounds, sprites and keyframes")
    sa.add_argument("--output", help="output MP4 path (default: manifest path with .mp4)")
    sa.add_argument("--audio-timing", help="Qwen3 audio timing JSON; aligns scene durations and dialogue automatically")
    sa.add_argument("--env-file")
    sa.set_defaults(func=cmd_series_animate)

    sg = series_sub.add_parser(
        "render-godot",
        help="render a short 3D GLB scene on the native Android Godot worker",
    )
    sg.add_argument("--model", required=True, help="binary GLB character/model path")
    sg.add_argument("--animation", default="", help="exact AnimationPlayer animation name")
    sg.add_argument("--duration", type=float, default=8.0, help="shot duration in seconds (0.5–30)")
    sg.add_argument("--fps", type=int, default=24, help="output frame rate (1–30)")
    sg.add_argument("--width", type=int, default=720, help="portrait output width (max 720)")
    sg.add_argument("--height", type=int, default=1280, help="portrait output height (max 1280)")
    sg.add_argument("--audio", help="optional local audio file to mux into the MP4")
    sg.add_argument("--facial-timeline", help="optional JSON file with time-coded viseme cues for facial blend shapes")
    sg.add_argument("--dialogue-text", help="Spanish transcript; creates approximate viseme timing against --audio")
    sg.add_argument("--word-timings", help="optional JSON array of measured {word,start,end} timestamps to improve alignment")
    sg.add_argument("--output", required=True, help="new MP4 output path; existing files are never overwritten")
    sg.add_argument("--host", default="127.0.0.1", help="loopback host of the Android renderer")
    sg.add_argument("--port", type=int, default=43171, help="loopback TCP port")
    sg.add_argument("--timeout", type=int, default=900, help="maximum socket/FFmpeg timeout in seconds")
    sg.add_argument("--no-launch", action="store_true", help="do not ask Android to launch the renderer APK")
    sg.add_argument("--env-file")
    sg.set_defaults(func=cmd_series_render_godot)

    st = sub.add_parser("studio", help="local web dashboard")
    _common(st)
    st.add_argument("--host", default="127.0.0.1")
    st.add_argument("--port", type=int, default=8765)
    st.add_argument("--no-browser", action="store_true")
    st.set_defaults(func=cmd_studio)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    isolated_series_command = (
        args.command == "series"
        and getattr(args, "series_command", None) in {"capabilities", "plan-shot", "plan-episode", "benchmark", "inspect-gltf"}
    )
    if isolated_series_command:
        # Local diagnostics and benchmark runs must not load .env, parse credentials, or initialize logging.
        s = None
    else:
        home = os.getenv("PURFFLE_HOME")
        if home:
            os.chdir(Path(home).expanduser())
        try:
            s = build_settings(args)
        except ConfigError as e:
            print(f"Setting problem: {e}", file=sys.stderr)
            return 2
        # MCP speaks JSON-RPC on stdout, so its logs go to stderr.
        setup_logging(s, getattr(args, "verbose", False), sys.stderr if args.command == "mcp" else None)
    try:
        return args.func(args, s)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
    except Exception as e:  # clean one-line errors for config problems
        from .llm import LLMError
        from .youtube import NotAuthorized
        if isinstance(e, (LLMError, NotAuthorized)):
            log.error("%s", e)
            return 2
        raise
