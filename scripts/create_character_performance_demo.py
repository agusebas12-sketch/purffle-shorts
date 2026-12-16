"""Build a multi-beat character performance scene for offline rig validation.

The scene exercises reusable actions, staggered timing, facial states, follow-through,
root travel and camera motion. Its procedural artwork remains diagnostic, not production
anime artwork; the report explicitly requires human review.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from purffle_shorts.motion import (
    compose_frame,
    render_motion_manifest,
    validate_manifest,
)

if __package__ in (None, ""):
    from create_anime_character_sample import build_sample_package
else:
    from scripts.create_anime_character_sample import build_sample_package

FPS = 12
DURATION = 8.0
SAMPLES = (0.0, 0.12, 0.25, 0.38, 0.50, 0.62, 0.75, 0.88, 1.0)


def _action(name: str, start: float, end: float, *, cycles: int = 1, amplitude: float = 1.0) -> dict:
    return {"name": name, "start": start, "end": end, "cycles": cycles, "amplitude": amplitude}


def _author_performance(rig: dict) -> dict:
    nodes = {node["id"]: node for node in rig["nodes"]}
    # The torso is the root: its normalized offsets carry the character across frame.
    nodes["torso"]["keyframes"] = [
        {"at": 0.00, "x": -0.12, "y": 0.02, "rotation": 0},
        {"at": 0.15, "x": -0.08, "y": 0.00, "rotation": 0},
        {"at": 0.30, "x": -0.02, "y": 0.01, "rotation": 0},
        {"at": 0.42, "x": 0.05, "y": 0.00, "rotation": 0},
        {"at": 0.50, "x": 0.08, "y": 0.00, "rotation": 8},
        {"at": 0.62, "x": 0.08, "y": 0.00, "rotation": 22},
        {"at": 0.72, "x": 0.06, "y": 0.00, "rotation": 12},
        {"at": 0.86, "x": 0.01, "y": 0.00, "rotation": 0},
        {"at": 1.00, "x": -0.03, "y": 0.00, "rotation": 0},
    ]
    # A rig node uses either authored keyframes or composed actions, never both.\n    for node_id in ("legs", "left_upper_arm", "right_upper_arm", "left_forearm", "right_forearm", "head"):\n        nodes[node_id].pop("keyframes", None)\n\n    nodes["legs"]["actions"] = [
        _action("walk", 0.00, 0.42, cycles=2, amplitude=0.55),
        _action("turn", 0.48, 0.68, amplitude=0.35),
    ]
    nodes["left_upper_arm"]["actions"] = [
        _action("walk", 0.00, 0.42, cycles=2, amplitude=0.7),
        _action("turn", 0.48, 0.68, amplitude=0.45),
        _action("gesture", 0.72, 0.96, amplitude=0.55),
    ]
    nodes["right_upper_arm"]["actions"] = [
        _action("walk", 0.00, 0.42, cycles=2, amplitude=0.7),
        _action("turn", 0.48, 0.68, amplitude=0.45),
        _action("gesture", 0.72, 0.96, amplitude=-0.65),
    ]
    nodes["left_forearm"]["actions"] = [
        _action("walk", 0.00, 0.42, cycles=2, amplitude=0.35),
        _action("flinch", 0.52, 0.70, amplitude=0.65),
        _action("gesture", 0.72, 0.96, amplitude=0.5),
    ]
    nodes["right_forearm"]["actions"] = [
        _action("walk", 0.00, 0.42, cycles=2, amplitude=-0.35),
        _action("flinch", 0.52, 0.70, amplitude=-0.55),
        _action("gesture", 0.72, 0.96, amplitude=-0.5),
    ]
    nodes["head"]["actions"] = [
        _action("breathing", 0.00, 1.00, cycles=2, amplitude=0.45),
        _action("look_left", 0.46, 0.70, amplitude=0.7),
        _action("flinch", 0.52, 0.72, amplitude=0.5),
        _action("head_nod", 0.76, 0.98, amplitude=0.65),
    ]
    for name in ("hair_back", "hair_front"):
        nodes[name]["follow_through"] = {"delay": 0.12, "strength": 0.8}
    nodes["eyes"]["state_keyframes"] = [
        {"at": 0.0, "state": "neutral"},
        {"at": 0.50, "state": "surprised"},
        {"at": 0.70, "state": "angry"},
        {"at": 0.88, "state": "happy"},
        {"at": 1.0, "state": "neutral"},
    ]
    nodes["mouth"]["state_keyframes"] = [
        {"at": 0.0, "state": "neutral"},
        {"at": 0.50, "state": "open"},
        {"at": 0.68, "state": "neutral"},
        {"at": 0.76, "state": "smile"},
        {"at": 1.0, "state": "neutral"},
    ]
    return rig


def build_character_performance_demo(output_dir: str | Path, *, render: bool = True) -> Path:
    """Create the authored walk-stop-turn-reaction-gesture review package."""
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise FileExistsError("La carpeta de salida debe estar vacía; no se sobrescriben recursos.")
    build_sample_package(root, render=False)
    rig_path = root / "rig.json"
    rig = _author_performance(json.loads(rig_path.read_text(encoding="utf-8")))
    rig_path.write_text(json.dumps(rig, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "width": 360,
        "height": 640,
        "fps": FPS,
        "scenes": [{
            "duration": DURATION,
            "animation_duration": DURATION,
            "background": "background.png",
            "background_parallax": 1.15,
            "camera": {"keyframes": [
                {"at": 0.0, "x": -0.015, "y": 0.0, "zoom": 1.0, "rotation": 0.0},
                {"at": 0.35, "x": 0.0, "y": 0.0, "zoom": 1.035, "rotation": 0.0},
                {"at": 0.58, "x": 0.015, "y": 0.0, "zoom": 1.07, "rotation": -1.0},
                {"at": 0.78, "x": 0.0, "y": 0.0, "zoom": 1.045, "rotation": 0.5},
                {"at": 1.0, "x": -0.01, "y": 0.0, "zoom": 1.0, "rotation": 0.0},
            ]},
            "layers": [{
                "rig": rig,
                "keyframes": [
                    {"at": 0.0, "x": 0.5, "y": 0.52, "scale": 1.0, "rotation": 0.0},
                    {"at": 1.0, "x": 0.5, "y": 0.52, "scale": 1.0, "rotation": 0.0},
                ],
                "parallax": 1.0,
            }],
        }],
    }
    manifest_path = root / "performance-motion.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    width, height, _, scenes = validate_manifest(manifest, root)
    cache: dict = {}
    frames = [
        compose_frame(
            scenes[0]["background"], scenes[0]["layers"], progress,
            (width, height), cache, scenes[0]["camera"], scenes[0]["effects"],
            scenes[0]["background_parallax"],
        )
        for progress in SAMPLES
    ]
    motion_detected = any(
        frames[index].tobytes() != frames[index - 1].tobytes()
        for index in range(1, len(frames))
    )
    if not motion_detected:
        raise RuntimeError("La escena de actuación no produjo cambios visibles entre muestras.")

    review = root / "review"
    review.mkdir()
    thumb_width = 180
    thumb_height = round(height * thumb_width / width)
    gap, label_height = 10, 24
    sheet = Image.new(
        "RGB",
        (gap + len(frames) * (thumb_width + gap), gap + thumb_height + label_height + gap),
        "#202630",
    )
    draw = ImageDraw.Draw(sheet)
    for index, (progress, frame) in enumerate(zip(SAMPLES, frames)):
        x = gap + index * (thumb_width + gap)
        sheet.paste(ImageOps.contain(frame, (thumb_width, thumb_height)), (x, gap))
        draw.text((x, gap + thumb_height + 5), f"{progress:.0%}", fill="white")
    sheet.save(review / "contact-sheet.png", format="PNG", optimize=True)

    video_path = review / "character-performance.mp4"
    if render:
        render_motion_manifest(manifest_path, video_path)
    report = {
        "schema_version": 1,
        "duration_seconds": DURATION,
        "fps": FPS,
        "resolution": [width, height],
        "beats": [
            {"range": [0.0, 0.42], "description": "caminar con balanceo coordinado"},
            {"range": [0.42, 0.50], "description": "detenerse"},
            {"range": [0.50, 0.72], "description": "girar y reaccionar con sobresalto"},
            {"range": [0.72, 0.96], "description": "gesticular y recuperar la calma"},
            {"range": [0.96, 1.0], "description": "pose final"},
        ],
        "sampled_progress": list(SAMPLES),
        "motion_detected": motion_detected,
        "video": video_path.name if render else None,
        "contact_sheet": "contact-sheet.png",
        "quality_assessment": "requires_human_review",
        "limitations": [
            "Arte procedural de diagnóstico, no ilustración anime de producción.",
            "La caminata y la actuación son aproximaciones 2D por recortes; no son animación 3D ni captura de movimiento.",
            "La detección de movimiento compara fotogramas, no evalúa anatomía ni naturalidad.",
        ],
    }
    (review / "review-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return root


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Genera una escena de actuación 2D: caminar, detenerse, girar, reaccionar y gesticular."
    )
    parser.add_argument("--output-dir", required=True, help="Carpeta nueva o vacía para la demo.")
    parser.add_argument("--no-render", action="store_true", help="Valida y crea la hoja de poses sin exportar MP4.")
    args = parser.parse_args()
    output = build_character_performance_demo(args.output_dir, render=not args.no_render)
    print(f"Demo de actuación creada: {output}")
    print(f"Rig: {output / 'rig.json'}")
    print(f"Hoja de poses: {output / 'review' / 'contact-sheet.png'}")
    if not args.no_render:
        print(f"Vídeo: {output / 'review' / 'character-performance.mp4'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
