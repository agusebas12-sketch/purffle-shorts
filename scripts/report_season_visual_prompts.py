#!/usr/bin/env python3
"""Read-only inventory of the minimum visual prompts selected for a full season.

Selects each episode's motion backgrounds and one canonical sprite per dialogue
speaker. Facial-state alternates and reference sheets are intentionally excluded
from this minimum render set. No provider, image generation, cache, quota, upload,
or publishing operation is performed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


class ReportError(ValueError):
    """Invalid or inconsistent season visual manifests."""


def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReportError(f"No se pudo leer {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ReportError(f"Se esperaba un objeto JSON: {path}")
    return value


def _asset_index(manifest: dict[str, Any], episode: str) -> dict[str, dict[str, Any]]:
    character_rows = manifest.get("characters", [])
    scene_rows = manifest.get("scenes", [])
    if not isinstance(character_rows, list) or not isinstance(scene_rows, list):
        raise ReportError(f"{episode}: listas de recursos no válidas")
    rows = character_rows + scene_rows
    index: dict[str, dict[str, Any]] = {}
    paths: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ReportError(f"{episode}: recurso no válido")
        asset_id, path, prompt = row.get("asset_id"), row.get("suggested_path"), row.get("prompt")
        if not isinstance(asset_id, str) or not asset_id or asset_id in index:
            raise ReportError(f"{episode}: asset_id ausente o duplicado")
        if not isinstance(path, str) or not path or path in paths:
            raise ReportError(f"{episode}: suggested_path ausente o duplicada")
        if not isinstance(prompt, str) or len(prompt.strip()) < 100:
            raise ReportError(f"{episode}/{asset_id}: prompt ausente o demasiado corto")
        index[asset_id] = row
        paths.add(path)
    return index


def inspect_episode(production: Path) -> list[dict[str, Any]]:
    episode = production.parent.name
    assets = _read(production / "asset-manifest.json")
    screenplay = _read(production / "screenplay.json")
    motion = _read(production / "motion-manifest.json")
    index = _asset_index(assets, episode)
    scenes = motion.get("scenes")
    screenplay_scenes = screenplay.get("scenes")
    if not isinstance(scenes, list) or not isinstance(screenplay_scenes, list):
        raise ReportError(f"{episode}: escenas ausentes o no válidas")

    speakers: set[str] = set()
    for scene in screenplay_scenes:
        if not isinstance(scene, dict) or not isinstance(scene.get("dialogue", []), list):
            raise ReportError(f"{episode}: diálogo de guion no válido")
        for line in scene.get("dialogue", []):
            if not isinstance(line, dict):
                raise ReportError(f"{episode}: línea de diálogo no válida")
            character_id = line.get("character_id")
            if isinstance(character_id, str) and character_id:
                speakers.add(character_id)
    selected: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    def add(asset: dict[str, Any], reason: str) -> None:
        path = asset["suggested_path"]
        if path in seen_paths:
            return
        seen_paths.add(path)
        selected.append({
            "episode": episode,
            "asset_id": asset["asset_id"],
            "kind": asset.get("kind"),
            "character_id": asset.get("character_id"),
            "suggested_path": path,
            "status": asset.get("status"),
            "provenance": asset.get("provenance"),
            "selection_reason": reason,
            "prompt": asset["prompt"].strip(),
        })

    # Keep backgrounds in the exact order they first appear in the motion plan.
    for scene in scenes:
        if not isinstance(scene, dict):
            raise ReportError(f"{episode}: escena de movimiento no válida")
        background = scene.get("background")
        if not isinstance(background, str) or not background:
            raise ReportError(f"{episode}: escena sin fondo")
        match = next((row for row in index.values()
                      if row.get("suggested_path") == background and row.get("kind") == "scene_background"), None)
        if match is None:
            # Accept the manifest's scene asset when its kind uses a compatible label.
            match = next((row for row in index.values()
                          if row.get("suggested_path") == background and row in assets.get("scenes", [])), None)
        if match is None:
            raise ReportError(f"{episode}: fondo no declarado: {background}")
        add(match, "fondo usado por motion-manifest")

    # One canonical base sprite per character who actually speaks in this episode.
    for character_id in sorted(speakers):
        asset_id = f"character-{character_id}-sprite"
        asset = index.get(asset_id)
        if asset is None or asset.get("character_id") != character_id:
            raise ReportError(f"{episode}: falta sprite canónico para {character_id}")
        add(asset, "sprite canónico de personaje con diálogo")

    return selected


def build_report(series_root: Path) -> dict[str, Any]:
    root = series_root.expanduser().resolve()
    production_dirs = sorted((root / "episodes").glob("episode-*/production"))
    if not production_dirs:
        raise ReportError(f"No se encontraron episodios en {root / 'episodes'}")
    episodes = []
    for production in production_dirs:
        items = inspect_episode(production)
        episodes.append({"episode": production.parent.name, "selected_count": len(items), "assets": items})
    all_assets = [asset for episode in episodes for asset in episode["assets"]]
    return {
        "report_schema_version": 1,
        "series": root.name,
        "episode_count": len(episodes),
        "selected_asset_count": len(all_assets),
        "selection_policy": "motion backgrounds + one canonical sprite per dialogue speaker; facial alternates and reference sheets excluded",
        "side_effects": "production inputs remain read-only; no generation, provider calls, cache writes, quota, audio synthesis, upload or publishing; optional --output creates only a new report file",
        "episodes": episodes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("series_root", type=Path, help="raíz de la serie")
    parser.add_argument("--output", type=Path, help="crear un JSON nuevo; se rechaza si ya existe")
    args = parser.parse_args()
    try:
        report = build_report(args.series_root)
        rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            output = args.output.expanduser()
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x", encoding="utf-8") as handle:
                handle.write(rendered)
            print(f"Informe creado: {output}")
        else:
            print(rendered, end="")
        print(f"Recursos seleccionados: {report['selected_asset_count']}", file=sys.stderr)
        return 0
    except (OSError, ReportError) as exc:
        parser.exit(2, f"ERROR: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
