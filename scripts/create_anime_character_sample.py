"""Create an original, layered anime-inspired character package for rig validation.

This is authored diagnostic artwork, not a production character or an AI-generated
asset. Every articulated part and facial state is exported as its own transparent PNG.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw

from purffle_shorts.motion import validate_manifest

WIDTH, HEIGHT = 360, 640
FPS, DURATION = 12, 3.0
INK = "#30243b"
SKIN = "#f3c7ad"
HAIR = "#29243d"
HAIR_LIGHT = "#59416e"
HOODIE = "#282b46"
TRIM = "#a58be0"


def _layer(root: Path, name: str, size: tuple[int, int], painter: Callable[[ImageDraw.ImageDraw], None]) -> None:
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    painter(ImageDraw.Draw(image))
    image.save(root / name, format="PNG", optimize=True)


def _track(start: float, middle: float, end: float, *, y: float = 0.0) -> list[dict]:
    return [
        {"at": 0, "rotation": start, "x": 0, "y": y},
        {"at": 0.5, "rotation": middle, "x": 0, "y": -y},
        {"at": 1, "rotation": end, "x": 0, "y": y},
    ]


def _make_art(root: Path) -> None:
    # A quiet rooftop-at-dusk backdrop, kept separate from all character layers.
    bg = Image.new("RGB", (WIDTH, HEIGHT), "#28314f")
    d = ImageDraw.Draw(bg)
    for y in range(HEIGHT):
        t = y / HEIGHT
        d.line((0, y, WIDTH, y), fill=(int(49 - 25*t), int(55 - 17*t), int(91 - 12*t)))
    d.ellipse((230, 92, 322, 184), fill="#f3b99e")
    d.rectangle((0, 420, WIDTH, HEIGHT), fill="#222b43")
    for x, h, w in [(8, 118, 52), (70, 165, 48), (270, 130, 58), (322, 180, 40)]:
        d.rectangle((x, 420-h, x+w, 420), fill="#343650")
        for wx in range(x+8, x+w-4, 14):
            for wy in range(420-h+12, 410, 22):
                d.rectangle((wx, wy, wx+4, wy+7), fill="#e6a58f")
    d.line((0, 422, WIDTH, 422), fill="#a28cae", width=4)
    bg.save(root / "background.png", format="PNG", optimize=True)

    _layer(root, "legs.png", (150, 175), lambda p: (
        p.polygon([(18, 8), (68, 8), (62, 160), (32, 160)], fill="#34354f", outline=INK),
        p.polygon([(80, 8), (132, 8), (118, 160), (88, 160)], fill="#34354f", outline=INK),
        p.line((42, 30, 39, 144), fill="#77718e", width=3),
        p.line((105, 30, 101, 144), fill="#77718e", width=3),
    ))
    _layer(root, "shoes.png", (150, 42), lambda p: (
        p.rounded_rectangle((5, 6, 70, 35), radius=12, fill="#211f34", outline=INK, width=3),
        p.rounded_rectangle((78, 6, 145, 35), radius=12, fill="#211f34", outline=INK, width=3),
        p.line((14, 30, 65, 30), fill=TRIM, width=3),
        p.line((87, 30, 139, 30), fill=TRIM, width=3),
    ))
    _layer(root, "torso.png", (180, 230), lambda p: (
        p.polygon([(46, 12), (134, 12), (176, 65), (154, 218), (25, 218), (4, 65)], fill=HOODIE, outline=INK),
        p.polygon([(62, 16), (90, 50), (118, 16), (136, 72), (90, 103), (44, 72)], fill="#45405f", outline=TRIM),
        p.line((90, 99, 90, 204), fill=TRIM, width=3),
        p.ellipse((73, 139, 82, 148), fill="#d9c5e8"),
        p.ellipse((98, 139, 107, 148), fill="#d9c5e8"),
        p.arc((43, 175, 137, 226), 190, 350, fill="#665a80", width=4),
    ))
    _layer(root, "neck.png", (54, 60), lambda p: (
        p.polygon([(12, 0), (42, 0), (48, 48), (6, 48)], fill=SKIN, outline=INK),
    ))
    _layer(root, "upper_arm.png", (64, 112), lambda p: (
        p.rounded_rectangle((8, 4, 56, 108), radius=22, fill=HOODIE, outline=INK, width=4),
        p.line((16, 20, 25, 87), fill="#62517d", width=3),
    ))
    _layer(root, "forearm.png", (56, 100), lambda p: (
        p.rounded_rectangle((8, 4, 48, 96), radius=18, fill=SKIN, outline=INK, width=3),
        p.arc((11, 55, 45, 93), 10, 170, fill="#d9968d", width=2),
    ))
    _layer(root, "hand.png", (54, 56), lambda p: (
        p.ellipse((7, 7, 47, 49), fill=SKIN, outline=INK, width=3),
        p.line((16, 12, 12, 0), fill=INK, width=3),
        p.line((25, 10, 25, 0), fill=INK, width=3),
        p.line((34, 13, 39, 2), fill=INK, width=3),
    ))
    _layer(root, "head.png", (160, 170), lambda p: (
        p.ellipse((10, 2, 150, 166), fill=SKIN, outline=INK, width=4),
        p.ellipse((3, 74, 22, 111), fill=SKIN, outline=INK, width=3),
        p.ellipse((138, 74, 157, 111), fill=SKIN, outline=INK, width=3),
        p.polygon([(13, 46), (27, 8), (80, 0), (135, 14), (150, 54), (130, 35), (105, 43), (80, 32), (50, 47)], fill=HAIR, outline=INK),
        p.arc((25, 85, 135, 145), 15, 165, fill="#d9958d", width=2),
    ))
    _layer(root, "hair_back.png", (190, 188), lambda p: (
        p.polygon([(20, 72), (25, 20), (67, 3), (126, 4), (169, 33), (178, 104), (164, 183), (139, 157), (120, 185), (94, 157), (67, 187), (48, 151), (20, 166), (10, 112)], fill=HAIR, outline=INK),
        p.arc((38, 12, 155, 140), 190, 345, fill=HAIR_LIGHT, width=5),
    ))
    _layer(root, "hair_front.png", (180, 92), lambda p: (
        p.polygon([(8, 83), (17, 26), (50, 8), (91, 18), (130, 5), (170, 34), (175, 83), (146, 60), (130, 91), (111, 55), (89, 84), (70, 53), (43, 91), (34, 55)], fill=HAIR, outline=INK),
        p.line((47, 19, 34, 65), fill=HAIR_LIGHT, width=4),
        p.line((126, 17, 146, 57), fill=HAIR_LIGHT, width=4),
    ))
    eye_painters = {
        "eyes_neutral.png": lambda p: (
            p.ellipse((4, 2, 39, 25), fill="#fff4e9", outline=INK, width=2),
            p.ellipse((12, 3, 31, 25), fill="#8061bd", outline=INK, width=2),
            p.ellipse((17, 5, 27, 22), fill="#29233f"),
            p.ellipse((19, 6, 23, 11), fill="white"),
            p.ellipse((61, 2, 96, 25), fill="#fff4e9", outline=INK, width=2),
            p.ellipse((69, 3, 88, 25), fill="#8061bd", outline=INK, width=2),
            p.ellipse((74, 5, 84, 22), fill="#29233f"),
            p.ellipse((76, 6, 80, 11), fill="white"),
        ),
        "eyes_happy.png": lambda p: (
            p.arc((3, 3, 40, 25), 195, 345, fill=INK, width=4),
            p.arc((60, 3, 97, 25), 195, 345, fill=INK, width=4),
        ),
        "eyes_surprised.png": lambda p: (
            p.ellipse((7, 0, 37, 29), fill="#fff4e9", outline=INK, width=3),
            p.ellipse((14, 4, 30, 26), fill="#8061bd"),
            p.ellipse((64, 0, 94, 29), fill="#fff4e9", outline=INK, width=3),
            p.ellipse((71, 4, 87, 26), fill="#8061bd"),
        ),
        "eyes_angry.png": lambda p: (
            p.line((3, 2, 40, 13), fill=INK, width=5),
            p.line((60, 13, 97, 2), fill=INK, width=5),
            p.arc((4, 7, 41, 31), 180, 350, fill=INK, width=4),
            p.arc((60, 7, 97, 31), 180, 350, fill=INK, width=4),
        ),
    }
    for name, painter in eye_painters.items():
        _layer(root, name, (100, 34), painter)
    mouth_painters = {
        "mouth_neutral.png": lambda p: p.arc((4, 0, 30, 18), 5, 170, fill="#9c4e60", width=3),
        "mouth_smile.png": lambda p: p.arc((2, 0, 34, 23), 5, 175, fill="#9c4e60", width=4),
        "mouth_open.png": lambda p: (
            p.ellipse((8, 1, 28, 22), fill="#783b56", outline=INK, width=2),
            p.arc((10, 3, 26, 12), 5, 170, fill="#f3a5a7", width=2),
        ),
    }
    for name, painter in mouth_painters.items():
        _layer(root, name, (36, 24), painter)


def build_sample_package(output_dir: str | Path, *, render: bool = True) -> Path:
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise FileExistsError("La carpeta de salida debe estar vacía; no se sobrescriben recursos.")
    _make_art(root)
    neutral = _track(0, 0, 0)
    rig = {
        "schema_version": 1, "width": WIDTH, "height": HEIGHT,
        "root_position": [0.5, 0.4],
        "nodes": [
            {"id": "legs", "parent": "torso", "image": "legs.png", "pivot": [75, 12], "attach": [90, 218], "z": 1,
             "keyframes": _track(-2, 3, -2)},
            {"id": "shoes", "parent": "legs", "image": "shoes.png", "pivot": [75, 10], "attach": [75, 158], "z": 2, "keyframes": neutral},
            {"id": "torso", "parent": None, "image": "torso.png", "pivot": [90, 20], "z": 4,
             "keyframes": _track(-2, 2, -2)},
            {"id": "neck", "parent": "torso", "image": "neck.png", "pivot": [27, 8], "attach": [90, 12], "z": 5, "keyframes": neutral},
            {"id": "left_upper_arm", "parent": "torso", "image": "upper_arm.png", "pivot": [32, 16], "attach": [20, 53], "z": 3,
             "keyframes": _track(-24, 22, -24)},
            {"id": "left_forearm", "parent": "left_upper_arm", "image": "forearm.png", "pivot": [28, 12], "attach": [32, 100], "z": 3,
             "keyframes": _track(12, -30, 12)},
            {"id": "left_hand", "parent": "left_forearm", "image": "hand.png", "pivot": [27, 12], "attach": [28, 94], "z": 3, "keyframes": neutral},
            {"id": "right_upper_arm", "parent": "torso", "image": "upper_arm.png", "pivot": [32, 16], "attach": [160, 53], "z": 6,
             "keyframes": _track(24, -22, 24)},
            {"id": "right_forearm", "parent": "right_upper_arm", "image": "forearm.png", "pivot": [28, 12], "attach": [32, 100], "z": 7,
             "keyframes": _track(-12, 30, -12)},
            {"id": "right_hand", "parent": "right_forearm", "image": "hand.png", "pivot": [27, 12], "attach": [28, 94], "z": 8, "keyframes": neutral},
            {"id": "head", "parent": "torso", "image": "head.png", "pivot": [80, 148], "attach": [90, 18], "z": 8,
             "keyframes": _track(-4, 6, -4)},
            {"id": "hair_back", "parent": "head", "image": "hair_back.png", "pivot": [95, 92], "attach": [80, 76], "z": 7,
             "keyframes": _track(-5, 8, -5), "follow_through": {"delay": 0.08, "strength": 0.6}},
            {"id": "eyes", "parent": "head", "image": "eyes_neutral.png", "pivot": [50, 17], "attach": [80, 77], "z": 10,
             "variants": {"neutral": "eyes_neutral.png", "happy": "eyes_happy.png", "surprised": "eyes_surprised.png", "angry": "eyes_angry.png"},
             "state_keyframes": [{"at": 0, "state": "neutral"}, {"at": 0.5, "state": "happy"}, {"at": 1, "state": "neutral"}],
             "keyframes": neutral},
            {"id": "mouth", "parent": "head", "image": "mouth_neutral.png", "pivot": [18, 12], "attach": [80, 116], "z": 11,
             "variants": {"neutral": "mouth_neutral.png", "smile": "mouth_smile.png", "open": "mouth_open.png"},
             "state_keyframes": [{"at": 0, "state": "neutral"}, {"at": 0.5, "state": "smile"}, {"at": 1, "state": "open"}],
             "keyframes": neutral},
            {"id": "hair_front", "parent": "head", "image": "hair_front.png", "pivot": [90, 44], "attach": [80, 25], "z": 12,
             "keyframes": _track(-5, 8, -5), "follow_through": {"delay": 0.1, "strength": 0.7}},
        ],
    }
    (root / "rig.json").write_text(json.dumps(rig, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "schema_version": 1, "width": WIDTH, "height": HEIGHT, "fps": FPS,
        "scenes": [{
            "duration": DURATION, "animation_duration": DURATION, "background": "background.png",
            "camera": {"keyframes": [
                {"at": 0, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
                {"at": 1, "x": 0, "y": 0, "zoom": 1.06, "rotation": 0},
            ]},
            "layers": [{"rig": rig, "keyframes": [
                {"at": 0, "x": 0.5, "y": 0.5, "scale": 1, "rotation": 0},
                {"at": 1, "x": 0.5, "y": 0.5, "scale": 1, "rotation": 0},
            ]}],
        }],
    }
    manifest_path = root / "motion.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    validate_manifest(manifest, root)
    if render:
        if __package__ in (None, ""):
            from render_character_rig_review import build_character_review
        else:
            from scripts.render_character_rig_review import build_character_review
        build_character_review(root / "rig.json", "background.png", root / "review", duration=DURATION, fps=FPS)
    return root


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera un personaje anime 2D por capas para validar el rig local.")
    parser.add_argument("--output-dir", required=True, help="Carpeta nueva y vacía para el paquete.")
    parser.add_argument("--no-render", action="store_true", help="Genera arte y rig sin exportar el MP4.")
    args = parser.parse_args()
    output = build_sample_package(args.output_dir, render=not args.no_render)
    print(f"Paquete de personaje creado: {output}")
    print(f"Rig: {output / 'rig.json'}")
    if not args.no_render:
        print(f"Revisión MP4: {output / 'review' / 'character-review.mp4'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
