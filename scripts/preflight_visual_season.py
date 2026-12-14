#!/usr/bin/env python3
"""Cost-free season-wide visual preflight; never calls Cloudflare or ComfyUI."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

MODEL = "@cf/black-forest-labs/flux-1-schnell"
DAILY_CAP = 10


def _read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"no se pudo leer {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON no válido (se esperaba un objeto): {path}")
    return value


def _cache_key(item: dict) -> str:
    identity = json.dumps(
        {"kind": item.get("kind", ""), "prompt": item.get("prompt", ""), "model": MODEL},
        ensure_ascii=False, sort_keys=True,
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _safe_path(root: Path, relative: str) -> Path:
    output = (root / relative).resolve()
    if root.resolve() not in output.parents:
        raise ValueError(f"ruta fuera del paquete de producción: {relative}")
    return output


def _required_motion_paths(motion: dict, motion_path: Path) -> tuple[set[str], set[str]]:
    scenes = motion.get("scenes", [])
    if not isinstance(scenes, list):
        raise ValueError(f"{motion_path}: 'scenes' debe ser una lista")
    required: set[str] = set()
    facial_gaps: set[str] = set()
    for scene in scenes:
        if not isinstance(scene, dict):
            raise ValueError(f"{motion_path}: escena no válida")
        background = scene.get("background")
        if isinstance(background, str) and background:
            required.add(background)
        for layer in scene.get("layers", []):
            if not isinstance(layer, dict):
                raise ValueError(f"{motion_path}: capa no válida")
            sprite = layer.get("sprite")
            if isinstance(sprite, str) and sprite:
                required.add(sprite)
                variants = layer.get("variants", {})
                if not isinstance(variants, dict):
                    raise ValueError(f"{motion_path}: variantes no válidas")
                required.update(path for path in variants.values() if isinstance(path, str) and path)
                if not {"talk", "neutral"}.issubset(variants):
                    facial_gaps.add(str(layer.get("character_id", sprite)))
    return required, facial_gaps


def _read_ledger(ledger_path: Path, today: str) -> int:
    if not ledger_path.exists():
        return 0
    ledger = _read(ledger_path)
    date = ledger.get("date")
    generated = ledger.get("generated")
    if not isinstance(date, str):
        raise ValueError("fecha ausente o inválida")
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("fecha inválida; se esperaba YYYY-MM-DD") from exc
    if isinstance(generated, bool) or not isinstance(generated, int) or generated < 0:
        raise ValueError("contador 'generated' inválido")
    if generated > DAILY_CAP:
        raise ValueError("contador supera el límite diario")
    return generated if date == today else 0


def inspect_season(episodes_root: Path, cache_dir: Path, ledger_path: Path) -> int:
    manifests = sorted(episodes_root.glob("episode-*/production/asset-manifest.json"))
    if not manifests:
        print(f"PREFLIGHT BLOQUEADO: no se encontraron asset-manifest.json bajo {episodes_root}")
        return 2

    unique: dict[str, dict] = {}
    pending_rows = 0
    facial_gaps: set[str] = set()
    errors: list[str] = []

    for manifest_path in manifests:
        root = manifest_path.parent
        try:
            assets_data = _read(manifest_path)
            motion_path = root / "motion-manifest.json"
            motion = _read(motion_path) if motion_path.is_file() else {}
            required, gaps = _required_motion_paths(motion, motion_path) if motion else (set(), set())
            facial_gaps.update(gaps)

            declared: dict[str, dict] = {}
            for group in ("characters", "scenes"):
                entries = assets_data.get(group, [])
                if not isinstance(entries, list):
                    raise ValueError(f"{manifest_path}: '{group}' debe ser una lista")
                for item in entries:
                    if not isinstance(item, dict):
                        raise ValueError(f"{manifest_path}: entrada de recurso no válida")
                    relative = item.get("suggested_path")
                    if not isinstance(relative, str) or not relative:
                        raise ValueError(f"{manifest_path}: recurso sin suggested_path")
                    if relative in declared:
                        raise ValueError(f"{manifest_path}: suggested_path duplicada: {relative}")
                    declared[relative] = item
                    output = _safe_path(root, relative)
                    if item.get("status") == "generated":
                        generated_relative = item.get("generated_path", relative)
                        if not isinstance(generated_relative, str) or not generated_relative:
                            raise ValueError(f"{manifest_path}: generated_path inválida: {relative}")
                        generated_output = _safe_path(root, generated_relative)
                        if not generated_output.is_file():
                            raise ValueError(f"{manifest_path}: marcado generado pero ausente: {generated_relative}")
                    else:
                        prompt = item.get("prompt")
                        if not isinstance(prompt, str) or not prompt.strip():
                            raise ValueError(f"{manifest_path}: prompt vacío: {relative}")
                        pending_rows += 1
                        key = _cache_key(item)
                        unique.setdefault(key, {"kind": item.get("kind", ""), "path": relative})

            for relative in required:
                output = _safe_path(root, relative)
                if relative not in declared and not output.is_file():
                    raise ValueError(f"{manifest_path}: recurso de motion no declarado ni existente: {relative}")
                if relative in declared and declared[relative].get("status") == "generated" and not output.is_file():
                    generated_relative = declared[relative].get("generated_path", relative)
                    if not _safe_path(root, generated_relative).is_file():
                        raise ValueError(f"{manifest_path}: recurso requerido ausente: {relative}")
        except (OSError, ValueError, TypeError) as exc:
            errors.append(str(exc))

    if errors:
        print("PREFLIGHT BLOQUEADO:")
        for error in errors:
            print(f"  - {error}")
        return 2

    cache_hits = 0
    misses = 0
    for key in unique:
        cached = cache_dir / f"{key}.png"
        if cached.is_file():
            try:
                with Image.open(cached) as image:
                    image.verify()
                cache_hits += 1
                continue
            except (OSError, ValueError):
                pass
        misses += 1

    today = datetime.now(timezone.utc).date().isoformat()
    try:
        used = _read_ledger(ledger_path, today)
    except (OSError, ValueError, TypeError) as exc:
        print(f"PREFLIGHT BLOQUEADO: registro de cuota ilegible o corrupto: {exc}")
        return 2

    print(f"Episodios inspeccionados: {len(manifests)}")
    print(f"Recursos pendientes declarados: {pending_rows}")
    print(f"Recursos únicos por prompt/modelo: {len(unique)}")
    print(f"Reutilizables en caché local: {cache_hits}")
    print(f"Generaciones nuevas necesarias: {misses}")
    print(f"Cuota local registrada hoy: {used}/{DAILY_CAP}")
    print(f"Capacidad restante: {max(0, DAILY_CAP - used)}")
    print("Variantes talk/neutral ausentes en capas: " + (", ".join(sorted(facial_gaps)) if facial_gaps else "ninguna"))
    if misses > max(0, DAILY_CAP - used):
        print("RESULTADO: BLOQUEADO por límite diario; no se ha enviado ninguna solicitud.")
        return 2
    if facial_gaps:
        print("RESULTADO: PREFLIGHT VISUAL APROBADO; animación facial aún incompleta.")
    else:
        print("RESULTADO: PREFLIGHT APROBADO.")
    print("Solo lectura: no se contactó con Cloudflare/ComfyUI ni se consumió cuota.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episodes_root", type=Path, help="carpeta episodes/ de la serie")
    parser.add_argument("--cache-dir", type=Path, default=Path.home() / ".purffle/shared-visual-assets")
    parser.add_argument("--ledger", type=Path, default=Path.home() / ".purffle/cloudflare-ai-usage.json")
    args = parser.parse_args()
    return inspect_season(args.episodes_root.expanduser(), args.cache_dir.expanduser(), args.ledger.expanduser())


if __name__ == "__main__":
    raise SystemExit(main())
