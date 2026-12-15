#!/usr/bin/env python3
"""Prepare missing season audio manifests without synthesizing or publishing audio.

Dry-run is the default. --write creates only missing audio-manifest.json files.
Episode 001 is always protected because its approved V2 audio must not be replaced.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from purffle_shorts.series_production import (
    SeriesProductionError,
    build_audio_manifest,
)
from purffle_shorts.voice_registry import find_voice_registry


def prepare_episode(episode_dir: Path, *, write: bool = False) -> dict[str, object]:
    production = episode_dir / "production"
    output = production / "audio-manifest.json"
    episode_name = episode_dir.name

    if episode_name == "episode-001":
        return {"episode": episode_name, "status": "protected", "reason": "approved E001 V2"}
    if output.exists():
        return {"episode": episode_name, "status": "kept_existing"}

    plan = production / "audio-plan.json"
    motion = production / "motion-manifest.json"
    for required in (plan, motion):
        if not required.is_file():
            raise SeriesProductionError(f"{episode_name}: falta {required.name}")
    if find_voice_registry(plan) is None:
        raise SeriesProductionError(f"{episode_name}: no se encontró voice-registry.json")

    if write:
        build_audio_manifest(plan, motion, output)
        manifest_path = output
        status = "created"
    else:
        with tempfile.TemporaryDirectory(prefix="purffle-audio-preflight-") as temp:
            temporary_output = Path(temp) / "audio-manifest.json"
            build_audio_manifest(plan, motion, temporary_output)
            manifest = json.loads(temporary_output.read_text(encoding="utf-8"))
            return _summary(episode_name, manifest, "ready_dry_run")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return _summary(episode_name, manifest, status)


def _summary(episode: str, manifest: dict, status: str) -> dict[str, object]:
    voices = manifest.get("characters", {})
    lines = sum(
        len(scene.get("dialogue", []))
        for scene in manifest.get("scenes", [])
        if isinstance(scene, dict)
    )
    return {
        "episode": episode,
        "status": status,
        "dialogue_lines": lines,
        "characters": voices,
        "scenes": len(manifest.get("scenes", [])),
        "synthesis_performed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("series_dir", type=Path, help="Carpeta raíz de la serie")
    parser.add_argument(
        "--write", action="store_true",
        help="Crear solo audio-manifest.json que falten (no sintetiza audio)",
    )
    args = parser.parse_args()
    root = args.series_dir.expanduser().resolve()
    if not root.is_dir():
        parser.error(f"No existe la carpeta de la serie: {root}")

    episodes = sorted((root / "episodes").glob("episode-*"))
    if not episodes:
        print("No se encontraron carpetas episode-*.", file=sys.stderr)
        return 2
    errors = []
    print("MODO:", "ESCRITURA DE MANIFIESTOS" if args.write else "DRY-RUN SOLO LECTURA")
    print("Síntesis de voz: DESACTIVADA · Publicación: DESACTIVADA")
    for episode_dir in episodes:
        if not episode_dir.is_dir():
            continue
        try:
            result = prepare_episode(episode_dir, write=args.write)
            print(json.dumps(result, ensure_ascii=False))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{episode_dir.name}: {exc}")
            print(f"ERROR {episode_dir.name}: {exc}", file=sys.stderr)
    print(f"Errores: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
