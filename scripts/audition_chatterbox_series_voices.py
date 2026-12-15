#!/usr/bin/env python3
"""Create isolated Chatterbox auditions using each character's own reference audio.

The command never changes the voice registry, episode plans, approved audio, or
timing files. It writes eight MP3 audition clips and a report to a new directory.
No model is downloaded automatically; Chatterbox and its dependencies must
already be installed in a compatible Python environment.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
from pathlib import Path
from typing import Any

from purffle_shorts.audio import _synthesize_chatterbox
from purffle_shorts.voice_registry import validate_voice_registry

COMPARISON_LINE = "La ciudad recuerda lo que nosotros olvidamos."
CHARACTER_LINES = {
    "mara": "¿Por eso aparecen símbolos cuando llueve?",
    "teo": "Entonces, ¿quién está recordando algo que aún no ha ocurrido?",
    "ines": "Son fragmentos de recuerdos. Seguid las marcas, pero no las toquéis.",
    "madre": "No confíes en la primera luz.",
}


def load_registry(path: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    """Validate four distinct Chatterbox identities and existing reference files."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"No se pudo leer el registro vocal: {exc}") from exc
    registry = validate_voice_registry(raw)
    characters = registry["characters"]
    missing = [key for key in CHARACTER_LINES if key not in characters]
    if missing:
        raise ValueError("Faltan personajes en el registro: " + ", ".join(missing))

    root = path.expanduser().resolve().parent
    references: dict[str, Path] = {}
    seen: dict[Path, str] = {}
    for character_id in CHARACTER_LINES:
        entry = characters[character_id]
        if entry.get("engine") != "chatterbox":
            raise ValueError(f"{character_id} debe usar engine='chatterbox'.")
        if entry.get("model", "multilingual-v3") != "multilingual-v3":
            raise ValueError(f"Modelo Chatterbox no compatible para {character_id}.")
        reference = entry.get("reference_audio")
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError(f"Falta reference_audio para {character_id}.")
        candidate = (root / reference).resolve()
        if candidate != root and root not in candidate.parents:
            raise ValueError(f"La referencia de {character_id} sale de la raíz de la serie.")
        if not candidate.is_file() or candidate.stat().st_size == 0:
            raise ValueError(f"No existe una referencia de audio válida para {character_id}: {reference}")
        if candidate in seen:
            raise ValueError(
                f"{character_id} y {seen[candidate]} comparten la misma referencia; "
                "cada personaje necesita su propia grabación."
            )
        seen[candidate] = character_id
        references[character_id] = candidate
    return registry, references


def check_dependencies() -> None:
    """Fail before creating output if the optional local engine is unavailable."""
    missing = [name for name in ("torch", "torchaudio", "chatterbox")
               if importlib.util.find_spec(name) is None]
    if missing:
        raise RuntimeError(
            "Faltan dependencias Chatterbox: " + ", ".join(missing)
            + ". No se instalarán automáticamente."
        )
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("FFmpeg no está disponible en PATH.")


def create_auditions(
    registry: dict[str, Any],
    references: dict[str, Path],
    output: Path,
) -> dict[str, Any]:
    """Synthesize two isolated samples per character without touching source files."""
    if output.exists():
        raise FileExistsError(f"La carpeta de salida ya existe; no se sobrescribirá: {output}")
    output.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {
        "schema_version": 1,
        "engine": "chatterbox",
        "model": "multilingual-v3",
        "registry_status": registry.get("approval_status"),
        "samples": [],
        "side_effects": {
            "registry_modified": False,
            "reference_audio_modified": False,
            "episode_plans_modified": False,
            "approved_audio_modified": False,
            "timing_files_modified": False,
            "uploads_or_publishing": False,
        },
    }
    for character_id, character_line in CHARACTER_LINES.items():
        profile = registry["characters"][character_id]
        reference = references[character_id]
        for sample_name, sample_text in (
            ("comparison", COMPARISON_LINE),
            ("character_line", character_line),
        ):
            filename = f"{character_id}-{sample_name}.mp3"
            destination = output / filename
            _synthesize_chatterbox(
                sample_text,
                destination,
                reference_audio=reference,
                exaggeration=float(profile.get("exaggeration", 0.5)),
                cfg_weight=float(profile.get("cfg_weight", 0.5)),
            )
            if not destination.is_file() or destination.stat().st_size == 0:
                raise RuntimeError(f"Chatterbox no creó una muestra válida: {filename}")
            report["samples"].append({
                "character_id": character_id,
                "reference_audio": reference.name,
                "sample": sample_name,
                "text": sample_text,
                "file": filename,
                "bytes": destination.stat().st_size,
            })
    (output / "audition-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True, help="Ruta a voice-registry.json")
    parser.add_argument("--output", type=Path, required=True,
                        help="Carpeta nueva para las ocho muestras; no puede existir previamente")
    args = parser.parse_args()
    registry, references = load_registry(args.registry.expanduser().resolve())
    check_dependencies()
    report = create_auditions(registry, references, args.output.expanduser().resolve())
    print(f"Muestras creadas: {len(report['samples'])}")
    print(f"Carpeta: {args.output}")
    print("No se modificaron referencias, guiones, audio aprobado ni tiempos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
