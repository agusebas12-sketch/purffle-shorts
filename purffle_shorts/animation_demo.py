"""Generate a deterministic, synthetic diagnostic scene for the 2D rig renderer.

The artwork is deliberately schematic: this validates rig mechanics and MP4 export,
not final art quality or production character design.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from .motion import compose_frame, render_motion_manifest, validate_manifest

WIDTH, HEIGHT = 320, 480
FPS = 12
DURATION = 2.0


def _part(path: Path, size: tuple[int, int], draw_fn) -> None:
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(image), size)
    image.save(path, format="PNG", optimize=True)


def _make_art(directory: Path, width: int, height: int) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (width, height), "#18263b").save(directory / "background.png")
    _part(directory / "torso.png", (100, 145), lambda d, s: (
        d.rounded_rectangle((12, 12, 88, 140), radius=18, fill="#3977a8", outline="#d9e8f2", width=4),
        d.line((50, 25, 50, 130), fill="#a8d4e8", width=3),
    ))
    _part(directory / "head.png", (88, 100), lambda d, s: (
        d.ellipse((5, 5, 83, 95), fill="#e9b995", outline="#503c3b", width=4),
        d.arc((8, 0, 82, 70), 180, 355, fill="#293448", width=12),
        d.ellipse((28, 48, 34, 55), fill="#26313d"),
        d.ellipse((56, 48, 62, 55), fill="#26313d"),
        d.arc((35, 58, 55, 75), 5, 165, fill="#8b4e4b", width=2),
    ))
    _part(directory / "upper_arm.png", (34, 82), lambda d, s: (
        d.rounded_rectangle((5, 3, 29, 79), radius=11, fill="#3977a8", outline="#d9e8f2", width=3),
    ))
    _part(directory / "forearm.png", (30, 70), lambda d, s: (
        d.rounded_rectangle((4, 3, 26, 67), radius=10, fill="#e9b995", outline="#503c3b", width=3),
    ))
    _part(directory / "leg.png", (38, 92), lambda d, s: (
        d.rounded_rectangle((5, 3, 33, 89), radius=10, fill="#344b68", outline="#d9e8f2", width=3),
    ))
    _part(directory / "hair.png", (100, 38), lambda d, s: (
        d.polygon([(5, 30), (18, 5), (40, 17), (62, 3), (96, 27), (82, 35), (22, 35)], fill="#293448", outline="#d9e8f2"),
    ))


def _track(start: float, middle: float, end: float) -> list[dict]:
    return [
        {"at": 0, "rotation": start, "x": 0, "y": 0},
        {"at": 0.5, "rotation": middle, "x": 0, "y": 0},
        {"at": 1, "rotation": end, "x": 0, "y": 0},
    ]


def build_demo_package(
    output_dir: str | Path, *, render: bool = True,
    width: int = WIDTH, height: int = HEIGHT, fps: int = FPS, duration: float = DURATION,
) -> Path:
    """Create assets and a valid manifest; optionally render a local MP4."""
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (width, height, fps)):
        raise ValueError("width, height y fps deben ser enteros.")
    if not 160 <= width <= 1920 or not 160 <= height <= 1920 or not 12 <= fps <= 30:
        raise ValueError("Resolución o FPS fuera de los límites admitidos.")
    if width % 2 or height % 2 or not isinstance(duration, (int, float)) or isinstance(duration, bool) or not 0.5 <= duration <= 30:
        raise ValueError("Resolución par y duración de 0.5 a 30 segundos requeridas.")
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    targets = [root / "background.png", root / "torso.png", root / "head.png",
               root / "upper_arm.png", root / "forearm.png", root / "leg.png",
               root / "hair.png", root / "motion.json", root / "preview.mp4"]
    if any(path.exists() or path.is_symlink() for path in targets):
        raise FileExistsError("La carpeta de demo ya contiene archivos de salida; no se sobrescribirá.")
    _make_art(root, width, height)
    neutral = _track(0, 0, 0)
    rig = {
        "schema_version": 1, "width": width, "height": height,
        "root_position": [0.5, 0.54],
        "nodes": [
            {"id": "torso", "parent": None, "image": "torso.png",
             "pivot": [50, 20], "z": 2, "keyframes": neutral},
            {"id": "head", "parent": "torso", "image": "head.png",
             "pivot": [44, 80], "attach": [50, 12], "z": 5,
             "keyframes": _track(-5, 8, -5)},
            {"id": "hair", "parent": "head", "image": "hair.png",
             "pivot": [50, 30], "attach": [44, 18], "z": 6,
             "keyframes": neutral, "follow_through": {"delay": 0.08, "strength": 0.65}},
            {"id": "left_upper_arm", "parent": "torso", "image": "upper_arm.png",
             "pivot": [17, 12], "attach": [10, 28], "z": 1,
             "keyframes": _track(-18, 30, -18)},
            {"id": "left_forearm", "parent": "left_upper_arm", "image": "forearm.png",
             "pivot": [15, 10], "attach": [17, 72], "z": 0,
             "keyframes": _track(8, -22, 8)},
            {"id": "right_upper_arm", "parent": "torso", "image": "upper_arm.png",
             "pivot": [17, 12], "attach": [90, 28], "z": 4,
             "keyframes": _track(18, -25, 18)},
            {"id": "right_forearm", "parent": "right_upper_arm", "image": "forearm.png",
             "pivot": [15, 10], "attach": [17, 72], "z": 5,
             "keyframes": _track(-8, 18, -8)},
            {"id": "left_leg", "parent": "torso", "image": "leg.png",
             "pivot": [19, 10], "attach": [32, 132], "z": 1,
             "keyframes": _track(-12, 14, -12)},
            {"id": "right_leg", "parent": "torso", "image": "leg.png",
             "pivot": [19, 10], "attach": [68, 132], "z": 1,
             "keyframes": _track(12, -14, 12)},
        ],
    }
    manifest = {
        "schema_version": 1, "width": width, "height": height, "fps": fps,
        "scenes": [{
            "duration": float(duration), "background": "background.png",
            "camera": {"keyframes": [
                {"at": 0, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
                {"at": 1, "x": 0, "y": 0, "zoom": 1.04, "rotation": 0},
            ]},
            "layers": [{
                "rig": rig,
                "keyframes": [
                    {"at": 0, "x": 0.5, "y": 0.5, "scale": 1, "rotation": 0},
                    {"at": 1, "x": 0.5, "y": 0.5, "scale": 1, "rotation": 0},
                ],
            }],
        }],
    }
    manifest_path = root / "motion.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Validate immediately so generated packages cannot silently be malformed.
    width, height, _, scenes = validate_manifest(manifest, root)
    cache: dict = {}
    frames = [
        compose_frame(scenes[0]["background"], scenes[0]["layers"], progress,
                      (width, height), cache, scenes[0]["camera"],
                      scenes[0]["effects"], scenes[0]["background_parallax"])
        for progress in (0.0, 0.5, 1.0)
    ]
    if any(frame.size != (width, height) for frame in frames):
        raise RuntimeError("La escena de diagnóstico generó dimensiones inesperadas.")
    if frames[0].tobytes() == frames[1].tobytes() or frames[1].tobytes() == frames[2].tobytes():
        raise RuntimeError("La escena de diagnóstico no produjo movimiento visible.")
    if render:
        render_motion_manifest(manifest_path, root / "preview.mp4")
    return root


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera una escena sintética para probar el motor 2D de Purffle.")
    parser.add_argument("--output-dir", required=True, help="Carpeta nueva o vacía para la demo.")
    parser.add_argument("--no-render", action="store_true", help="Genera PNG/manifiesto y valida fotogramas sin FFmpeg.")
    args = parser.parse_args()
    root = build_demo_package(args.output_dir, render=not args.no_render)
    print(f"Demo creada en: {root}")
    if not args.no_render:
        print(f"Vídeo local: {root / 'preview.mp4'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
