#!/usr/bin/env python3
"""Create isolated Edge TTS audition clips for the season voice registry.

This tool only reads the registry and writes new MP3 samples plus a JSON report
to a caller-selected, previously nonexistent output directory. It never edits
episode plans, approved audio, timing files, or production manifests.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path
from typing import Any

COMPARISON_LINE = "La ciudad recuerda lo que nosotros olvidamos."
CHARACTER_LINES = {
    "mara": "¿Por eso aparecen símbolos cuando llueve?",
    "teo": "Entonces, ¿quién está recordando algo que aún no ha ocurrido?",
    "ines": "Son fragmentos de recuerdos. Seguid las marcas, pero no las toquéis.",
    "madre": "No confíes en la primera luz.",
}


def load_registry(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    characters = data.get("characters")
    if data.get("schema_version") != 1 or not isinstance(characters, dict) or not characters:
        raise ValueError("Registro vocal inválido: se requiere schema_version=1 y characters.")
    required = ("mara", "teo", "ines", "madre")
    missing = [key for key in required if key not in characters]
    if missing:
        raise ValueError("Faltan personajes en el registro: " + ", ".join(missing))
    voice_ids = []
    for character_id in required:
        entry = characters[character_id]
        voice_id = entry.get("voice_id")
        if entry.get("engine", "edge_tts") != "edge_tts" or not isinstance(voice_id, str) or not voice_id:
            raise ValueError(f"Configuración Edge TTS inválida para {character_id}.")
        voice_ids.append(voice_id)
    if len(set(voice_ids)) != len(voice_ids):
        raise ValueError("Cada personaje debe tener un identificador de voz distinto.")
    return data


def safe_name(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", value.lower()).strip("-")


async def create_auditions(registry: dict[str, Any], output: Path) -> dict[str, Any]:
    try:
        import edge_tts
    except ImportError as exc:
        raise RuntimeError("Falta edge-tts. Instálalo con: python -m pip install edge-tts") from exc

    available = {voice["ShortName"] for voice in await edge_tts.list_voices()}
    selected = registry["characters"]
    missing = [selected[key]["voice_id"] for key in CHARACTER_LINES
               if selected[key]["voice_id"] not in available]
    if missing:
        raise RuntimeError("Edge TTS no ofrece estas voces en este momento: " + ", ".join(missing))

    output.mkdir(parents=True, exist_ok=False)
    report = {
        "schema_version": 1,
        "registry_status": registry.get("approval_status"),
        "samples": [],
        "side_effects": {
            "series_files_modified": False,
            "approved_audio_modified": False,
            "timing_files_modified": False,
            "uploads_or_publishing": False,
        },
    }
    for character_id, character_line in CHARACTER_LINES.items():
        profile = selected[character_id]
        prosody = profile.get("prosody", {})
        voice_id = profile["voice_id"]
        for sample_name, sample_text in (
            ("comparison", COMPARISON_LINE),
            ("character_line", character_line),
        ):
            filename = f"{safe_name(character_id)}-{sample_name}.mp3"
            destination = output / filename
            await edge_tts.Communicate(
                sample_text,
                voice_id,
                rate=prosody.get("rate", "+0%"),
                pitch=prosody.get("pitch", "+0Hz"),
                volume=prosody.get("volume", "+0%"),
            ).save(str(destination))
            if not destination.is_file() or destination.stat().st_size == 0:
                raise RuntimeError(f"Edge TTS no creó una muestra válida: {filename}")
            report["samples"].append({
                "character_id": character_id,
                "voice_id": voice_id,
                "sample": sample_name,
                "text": sample_text,
                "file": filename,
                "bytes": destination.stat().st_size,
            })
    (output / "audition-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True, help="Ruta a voice-registry.json")
    parser.add_argument("--output", type=Path, required=True,
                        help="Carpeta nueva para las ocho muestras; no puede existir previamente")
    args = parser.parse_args()
    registry = load_registry(args.registry)
    report = asyncio.run(create_auditions(registry, args.output))
    print(f"Muestras creadas: {len(report['samples'])}")
    print(f"Carpeta: {args.output}")
    print("No se modificaron archivos de la serie ni audio aprobado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
