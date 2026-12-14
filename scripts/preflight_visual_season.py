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
        raise SystemExit(f"ERROR: no se pudo leer {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise SystemExit(f"ERROR: JSON no válido: {path}")
    return value


def _cache_key(item: dict) -> str:
    identity = json.dumps(
        {"kind": item.get("kind", ""), "prompt": item.get("prompt", ""), "model": MODEL},
        ensure_ascii=False, sort_keys=True,
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def inspect_season(episodes_root: Path, cache_dir: Path, ledger_path: Path) -> int:
    manifests = sorted(episodes_root.glob("episode-*/production/asset-manifest.json"))
    if not manifests:
        raise SystemExit(f"No se encontraron asset-manifest.json bajo {episodes_root}")

    unique: dict[str, dict] = {}
    pending_rows = 0
    facial_gaps: set[str] = set()
    errors: list[str] = []

    for manifest_path in manifests:
        root = manifest_path.parent
        assets_data = _read(manifest_path)
        motion_path = root / "motion-manifest.json"
        motion = _read(motion_path) if motion_path.is_file() else {}
        required: set[str] = set()
        for scene in motion.get("scenes", []):
            if not isinstance(scene, dict):
                errors.append(f"{motion_path}: escena no válida")
                continue
            if isinstance(scene.get("background"), str):
                required.add(scene["background"])
            for layer in scene.get("layers", []):
                if not isinstance(layer, dict):
                    continue
                sprite = layer.get("sprite")
                if isinstance(sprite, str):
                    required.add(sprite)
                variants = layer.get("variants", {})
                if isinstance(variants, dict):
                    required.update(p for p in variants.values() if isinstance(p, str))
                if sprite and not {"talk", "neutral"}.issubset(set(variants)):
                    facial_gaps.add(str(layer.get("character_id", sprite)))

        declared: dict[str, dict] = {}
        for group in ("characters", "scenes"):
            for item in assets_data.get(group, []):
                if isinstance(item, dict) and isinstance(item.get("suggested_path"), str):
                    declared[item["suggested_path"]] = item

        for relative in required:
            item = declared.get(relative)
            output = (root / relative).resolve()
            if root.resolve() not in output.parents:
                errors.append(f"{manifest_path}: ruta fuera del paquete: {relative}")
            elif item is None:
                if not output.is_file():
                    errors.append(f"{manifest_path}: recurso no declarado: {relative}")
            elif item.get("status") == "generated":
                if not output.is_file():
                    errors.append(f"{manifest_path}: marcado generado pero ausente: {relative}")
            elif not item.get("prompt"):
                errors.append(f"{manifest_path}: prompt vacío: {relative}")
            else:
                pending_rows += 1
                key = _cache_key(item)
                unique.setdefault(key, {"kind": item.get("kind", ""), "path": relative})

    if errors:
        print("PRELIGHT BLOQUEADO:")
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
    used = 0
    if ledger_path.exists():
        try:
            ledger = _read(ledger_path)
            if not isinstance(ledger.get("date"), str):
                raise ValueError("fecha ausente")
            datetime.strptime(ledger["date"], "%Y-%m-%d")
            if ledger["date"] == today:
                used = ledger.get("generated")
                if isinstance(used, bool) or not isinstance(used, int) or used < 0:
                    raise ValueError("contador inválido")
                if used > DAILY_CAP:
                    raise ValueError("contador supera el límite diario")
            else:
                used = 0
        except (ValueError, TypeError) as exc:
            print(f"PRELIGHT BLOQUEADO: registro de cuota ilegible o corrupto: {exc}")
            return 2

    print(f"Episodios inspeccionados: {len(manifests)}")
    print(f"Recursos pendientes en manifiestos: {pending_rows}")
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
