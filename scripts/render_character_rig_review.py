"""Render a review package for a real, explicitly rigged character artwork package.

This tool validates the authored rig, exports a short MP4 and a contact sheet of
sampled poses. It does not infer anatomy, create artwork, or claim visual quality.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath

from PIL import Image, ImageOps, ImageDraw

from purffle_shorts.motion import (
    MotionRenderError,
    compose_frame,
    render_motion_manifest,
    validate_manifest,
)


def _inside(root: Path, relative: str, label: str) -> Path:
    if not isinstance(relative, str) or not relative.strip() or "\\" in relative:
        raise ValueError(f"{label} debe ser una ruta relativa válida.")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise ValueError(f"Ruta insegura en {label}: {relative}")
    path = (root / Path(*pure.parts)).resolve()
    if root not in path.parents or path.is_symlink() or not path.is_file():
        raise ValueError(f"{label} no existe o sale del paquete: {relative}")
    return path


def build_character_review(
    rig_path: str | Path,
    background: str,
    output_dir: str | Path,
    *,
    duration: float = 2.0,
    fps: int = 12,
) -> Path:
    rig_file = Path(rig_path).expanduser().resolve()
    if rig_file.is_symlink() or not rig_file.is_file():
        raise ValueError("El rig debe ser un archivo JSON normal existente.")
    root = rig_file.parent
    background_file = _inside(root, background, "background")
    try:
        rig = json.loads(rig_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"No se pudo leer rig.json: {exc}") from exc
    if not isinstance(rig, dict) or rig.get("schema_version") != 1:
        raise ValueError("Se requiere rig schema_version=1.")
    width, height = rig.get("width", 720), rig.get("height", 1280)
    if (
        isinstance(width, bool) or isinstance(height, bool)
        or not isinstance(width, int) or not isinstance(height, int)
        or not 160 <= width <= 1920 or not 160 <= height <= 1920
    ):
        raise ValueError("El lienzo del rig debe estar entre 160 y 1920 px por lado.")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0.5 <= duration <= 15:
        raise ValueError("duration debe estar entre 0.5 y 15 segundos.")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 12 <= fps <= 30:
        raise ValueError("fps debe ser un entero entre 12 y 30.")

    requested = Path(output_dir).expanduser()
    if requested.is_symlink():
        raise ValueError("La carpeta de revisión no puede ser un enlace simbólico.")
    output = requested.resolve()
    if root not in output.parents:
        raise ValueError("La carpeta de revisión debe estar dentro del paquete de arte.")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError("La carpeta de revisión debe estar vacía; no se sobrescriben resultados.")

    manifest_path = root / ".purffle-character-review.motion.json"
    if manifest_path.exists() or manifest_path.is_symlink():
        raise FileExistsError("Ya existe un manifiesto temporal de revisión en el paquete.")
    video_path = output / "character-review.mp4"
    sheet_path = output / "contact-sheet.png"
    report_path = output / "review-report.json"
    manifest = {
        "schema_version": 1,
        "width": width,
        "height": height,
        "fps": fps,
        "scenes": [{
            "duration": float(duration),
            "animation_duration": float(duration),
            "background": background,
            "camera": {"keyframes": [
                {"at": 0, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
                {"at": 1, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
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
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    try:
        validated_width, validated_height, _, scenes = validate_manifest(manifest, root)
        samples = (0.0, 0.25, 0.5, 0.75, 1.0)
        cache: dict = {}
        frames = [
            compose_frame(
                scenes[0]["background"], scenes[0]["layers"], progress,
                (validated_width, validated_height), cache, scenes[0]["camera"],
                scenes[0]["effects"], scenes[0]["background_parallax"],
            )
            for progress in samples
        ]
        if any(frame.size != (width, height) for frame in frames):
            raise MotionRenderError("El renderer devolvió dimensiones inesperadas.")
        motion_detected = any(
            frames[index].tobytes() != frames[index - 1].tobytes()
            for index in range(1, len(frames))
        )

        thumb_width = min(320, width)
        thumb_height = round(height * thumb_width / width)
        gap, label_height = 12, 28
        sheet = Image.new(
            "RGB",
            (gap + len(frames) * (thumb_width + gap), gap + thumb_height + label_height + gap),
            "#202630",
        )
        draw = ImageDraw.Draw(sheet)
        for index, (progress, frame) in enumerate(zip(samples, frames)):
            x = gap + index * (thumb_width + gap)
            thumb = ImageOps.contain(frame, (thumb_width, thumb_height))
            sheet.paste(thumb, (x, gap))
            draw.text((x, gap + thumb_height + 6), f"{progress:.0%}", fill="white")
        sheet.save(sheet_path, format="PNG", optimize=True)

        render_motion_manifest(manifest_path, video_path)
        report = {
            "schema_version": 1,
            "rig": rig_file.name,
            "background": background,
            "resolution": [width, height],
            "fps": fps,
            "duration_seconds": float(duration),
            "sampled_poses": list(samples),
            "motion_detected": motion_detected,
            "video": video_path.name,
            "contact_sheet": sheet_path.name,
            "quality_assessment": "requires_human_review",
            "note": (
                "Motion detection only compares sampled frames. It does not assess anatomy, "
                "joint integrity, character consistency, anime style, or artistic quality."
            ),
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
        return output
    except Exception:
        for path in (video_path, sheet_path, report_path):
            path.unlink(missing_ok=True)
        raise
    finally:
        manifest_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Exporta una revisión MP4 y una hoja de poses de un rig anime ya preparado."
    )
    parser.add_argument("--rig", required=True, help="Ruta a rig.json.")
    parser.add_argument("--background", required=True, help="PNG de fondo relativo a la carpeta del rig.")
    parser.add_argument("--output-dir", required=True, help="Carpeta nueva o vacía dentro del paquete de arte.")
    parser.add_argument("--duration", type=float, default=2.0)
    parser.add_argument("--fps", type=int, default=12)
    args = parser.parse_args()
    output = build_character_review(
        args.rig, args.background, args.output_dir, duration=args.duration, fps=args.fps
    )
    print(f"Revisión creada en: {output}")
    print(f"Vídeo: {output / 'character-review.mp4'}")
    print(f"Hoja de poses: {output / 'contact-sheet.png'}")
    print(f"Informe: {output / 'review-report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
