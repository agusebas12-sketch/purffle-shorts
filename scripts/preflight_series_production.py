#!/usr/bin/env python3
"""Read-only readiness audit for every episode in an animated series.

This checks authored production packages and local deliverables only. It never
generates artwork/audio, contacts providers, consumes quotas, uploads or publishes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"No se pudo leer {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Se esperaba un objeto JSON: {path}")
    return value


def _safe_asset(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if root.resolve() not in candidate.parents:
        raise ValueError(f"Ruta de recurso fuera del episodio: {relative}")
    return candidate


def inspect_episode(production_dir: Path, registry: dict[str, Any]) -> dict[str, Any]:
    episode_dir = production_dir.parent
    episode_id = episode_dir.name
    result: dict[str, Any] = {
        "episode": episode_id,
        "package_valid": False,
        "duration_seconds": None,
        "dialogue_lines": 0,
        "speakers": [],
        "voice_audition_pending": [],
        "visual_references": 0,
        "visual_files_present": 0,
        "visual_files_missing": [],
        "audio_manifest_present": (production_dir / "audio-manifest.json").is_file(),
        "audio_timing_present": any(production_dir.glob("audio-timing*.json")),
        "final_video_present": (production_dir / "renders" / "episode-short.mp4").is_file(),
        "production_status": "unknown",
        "publishing_enabled": False,
        "errors": [],
    }
    required = ("asset-manifest.json", "motion-manifest.json", "audio-plan.json", "production.json")
    missing = [name for name in required if not (production_dir / name).is_file()]
    if missing:
        result["errors"].append("Faltan archivos: " + ", ".join(missing))
        return result

    try:
        assets = _read(production_dir / "asset-manifest.json")
        motion = _read(production_dir / "motion-manifest.json")
        audio = _read(production_dir / "audio-plan.json")
        production = _read(production_dir / "production.json")
        voice_rows = audio.get("voices")
        cues = audio.get("scene_cues")
        scenes = motion.get("scenes")
        if not isinstance(voice_rows, list) or not isinstance(cues, list) or not isinstance(scenes, list):
            raise ValueError("audio-plan/motion-manifest tiene listas obligatorias ausentes o inválidas")

        voices: dict[str, dict[str, Any]] = {}
        for row in voice_rows:
            if not isinstance(row, dict):
                raise ValueError("Entrada de voz no válida")
            character_id = row.get("character_id")
            if not isinstance(character_id, str) or not character_id.strip() or character_id in voices:
                raise ValueError("ID de personaje ausente o duplicado en audio-plan")
            voices[character_id] = row

        cue_map: dict[int, dict[str, Any]] = {}
        for cue in cues:
            if not isinstance(cue, dict):
                raise ValueError("Cue de audio no válido")
            number = cue.get("scene_number")
            if isinstance(number, bool) or not isinstance(number, int) or number < 1 or number in cue_map:
                raise ValueError("Número de escena de audio ausente, duplicado o inválido")
            cue_map[number] = cue

        motion_numbers: set[int] = set()
        total_duration = 0.0
        speakers: set[str] = set()
        dialogue_count = 0
        visual_paths: set[str] = set()
        for scene in scenes:
            if not isinstance(scene, dict):
                raise ValueError("Escena de movimiento no válida")
            number = scene.get("scene_number")
            duration = scene.get("duration")
            if (isinstance(number, bool) or not isinstance(number, int) or number < 1
                    or number in motion_numbers):
                raise ValueError("Número de escena de movimiento ausente, duplicado o inválido")
            if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
                raise ValueError(f"Duración no válida en escena {number}")
            motion_numbers.add(number)
            total_duration += float(duration)
            cue = cue_map.get(number, {})
            dialogue = cue.get("dialogue", [])
            if not isinstance(dialogue, list):
                raise ValueError(f"Diálogo no válido en escena {number}")
            for line in dialogue:
                if not isinstance(line, dict):
                    raise ValueError(f"Línea de diálogo no válida en escena {number}")
                character_id, text = line.get("character_id"), line.get("text")
                if character_id not in voices or character_id not in registry:
                    raise ValueError(f"Hablante sin voz o registro canónico: {character_id}")
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(f"Texto de diálogo vacío en escena {number}")
                speakers.add(character_id)
                dialogue_count += 1

            background = scene.get("background")
            if isinstance(background, str) and background.strip():
                visual_paths.add(background)
            layers = scene.get("layers", [])
            if not isinstance(layers, list):
                raise ValueError(f"Capas no válidas en escena {number}")
            for layer in layers:
                if not isinstance(layer, dict):
                    raise ValueError(f"Capa no válida en escena {number}")
                sprite = layer.get("sprite")
                if isinstance(sprite, str) and sprite.strip():
                    visual_paths.add(sprite)
                variants = layer.get("variants", {})
                if not isinstance(variants, dict):
                    raise ValueError(f"Variantes no válidas en escena {number}")
                visual_paths.update(
                    path for path in variants.values() if isinstance(path, str) and path.strip()
                )

        orphaned_cues = sorted(set(cue_map) - motion_numbers)
        if orphaned_cues:
            raise ValueError("Escenas de audio sin escena de movimiento: " + ", ".join(map(str, orphaned_cues)))
        if not scenes or not dialogue_count:
            raise ValueError("El episodio necesita escenas y diálogo")
        if not 30 <= total_duration <= 60:
            raise ValueError(f"Duración planificada {total_duration:g}s fuera del rango 30–60s")

        for relative in sorted(visual_paths):
            try:
                path = _safe_asset(production_dir, relative)
            except ValueError as exc:
                result["errors"].append(str(exc))
                continue
            if path.is_file():
                result["visual_files_present"] += 1
            else:
                result["visual_files_missing"].append(relative)

        pending = sorted(
            character_id for character_id in speakers
            if voices[character_id].get("status") != "approved"
        )
        result.update({
            "package_valid": not result["errors"],
            "duration_seconds": round(total_duration, 2),
            "dialogue_lines": dialogue_count,
            "speakers": sorted(speakers),
            "voice_audition_pending": pending,
            "visual_references": len(visual_paths),
            "production_status": production.get("production_status", "unknown"),
            "publishing_enabled": production.get("publishing_enabled") is True,
        })
    except (OSError, ValueError, TypeError) as exc:
        result["errors"].append(str(exc))
    return result


def inspect_series(series_root: Path) -> dict[str, Any]:
    series_root = series_root.expanduser().resolve()
    episodes_root = series_root / "episodes"
    manifests = sorted(episodes_root.glob("episode-*/production/production.json"))
    try:
        registry_data = _read(series_root / "voice-registry.json")
        registry = registry_data.get("characters")
        if not isinstance(registry, dict) or not registry:
            raise ValueError("voice-registry.json no contiene characters válidos")
    except (OSError, ValueError, TypeError) as exc:
        return {"series": series_root.name, "episodes": [], "errors": [str(exc)], "required_files_present": False, "technical_video_validation": "not_performed"}

    episodes = [inspect_episode(path.parent, registry) for path in manifests]
    errors = [f"{item['episode']}: {error}" for item in episodes for error in item["errors"]]
    required_files_present = bool(episodes) and not errors and all(
        item["package_valid"] and not item["visual_files_missing"]
        and item["audio_manifest_present"] and item["final_video_present"]
        and not item["voice_audition_pending"] and not item["publishing_enabled"]
        for item in episodes
    )
    return {
        "series": series_root.name,
        "episode_count": len(episodes),
        "episodes": episodes,
        "errors": errors,
        "required_files_present": required_files_present,
        "technical_video_validation": "not_performed; file presence is not FFprobe/visual QA",
        "side_effects": "none: read-only local inspection; no generation, provider calls, quota, upload or publishing",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("series_root", type=Path, help="raíz de la serie que contiene episodes/ y voice-registry.json")
    parser.add_argument("--json", action="store_true", help="imprimir el informe completo en JSON")
    args = parser.parse_args()
    report = inspect_series(args.series_root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Serie: {report['series']} | episodios: {report.get('episode_count', 0)}")
        for episode in report.get("episodes", []):
            print(
                f"{episode['episode']}: paquete={'OK' if episode['package_valid'] else 'BLOQUEADO'}; "
                f"duración={episode['duration_seconds']}s; diálogo={episode['dialogue_lines']}; "
                f"arte={episode['visual_files_present']}/{episode['visual_references']}; "
                f"audio-manifest={'sí' if episode['audio_manifest_present'] else 'no'}; "
                f"vídeo={'sí' if episode['final_video_present'] else 'no'}; "
                f"audiciones pendientes={len(episode['voice_audition_pending'])}"
            )
            for error in episode["errors"]:
                print("  ERROR: " + error)
        print("ARCHIVOS REQUERIDOS PRESENTES (QA TÉCNICO PENDIENTE)" if report["required_files_present"] else "TEMPORADA INCOMPLETA")
        print(report.get("side_effects", ""))
    return 0 if report["required_files_present"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
