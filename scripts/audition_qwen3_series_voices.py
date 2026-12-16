#!/usr/bin/env python3
"""Create a local, offline multi-line consistency audition for Purffle's Qwen3-TTS voices.

The script writes only to a new output directory. It does not install software,
download models, edit episode assets, contact a service, upload, or publish.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

PROFILE = (
    Path(__file__).resolve().parents[1]
    / "production"
    / "series"
    / "el-ultimo-color-del-cielo"
    / "qwen3-tts-production-voice-profiles.json"
)


class AuditionError(RuntimeError):
    """Invalid local model, engine, or synthesis output."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_profiles(path: Path = PROFILE) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditionError(f"No se pudo leer el perfil vocal: {exc}") from exc
    if data.get("schema_version") != 1:
        raise AuditionError("Perfil Qwen3-TTS no compatible: schema_version debe ser 1.")
    characters = data.get("characters")
    required = ("mara", "teo", "ines", "madre")
    if not isinstance(characters, dict) or set(required) - set(characters):
        raise AuditionError("El perfil debe incluir Mara, Teo, Inés y Madre.")
    seeds = []
    for character_id in required:
        row = characters[character_id]
        if not isinstance(row, dict) or not isinstance(row.get("prompt"), str) or not row["prompt"].strip():
            raise AuditionError(f"Falta el prompt de {character_id}.")
        seed = row.get("seed")
        if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
            raise AuditionError(f"Seed no válido para {character_id}.")
        lines = row.get("consistency_lines")
        if not isinstance(lines, list) or len(lines) != 2 or any(
            not isinstance(line, str) or not line.strip() for line in lines
        ):
            raise AuditionError(f"{character_id} necesita exactamente dos frases de continuidad.")
        seeds.append(seed)
    if len(set(seeds)) != len(seeds):
        raise AuditionError("Cada personaje debe tener un seed distinto.")
    return data


def validate_wav(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size <= 44:
        raise AuditionError(f"El motor no creó un WAV válido: {path.name}")
    try:
        with wave.open(str(path), "rb") as wav:
            info = {
                "channels": wav.getnchannels(),
                "sample_rate_hz": wav.getframerate(),
                "sample_width_bytes": wav.getsampwidth(),
                "frames": wav.getnframes(),
                "duration_seconds": round(wav.getnframes() / wav.getframerate(), 3),
            }
    except (wave.Error, OSError) as exc:
        raise AuditionError(f"WAV ilegible ({path.name}): {exc}") from exc
    if info["channels"] != 1 or info["sample_rate_hz"] != 24000 or info["sample_width_bytes"] != 2:
        raise AuditionError(f"Formato WAV inesperado en {path.name}: {info}")
    return info


def synthesize(
    engine: Path, model: Path, codec: Path, destination: Path, text: str,
    prompt: str, seed: int, max_new: int, chunk_duration: float, timeout: int,
) -> dict[str, Any]:
    command = [
        str(engine), "--model", str(model), "--codec", str(codec),
        "--device", "CPU", "--format", "wav16", "--lang", "Spanish",
        "--instruct", prompt, "--seed", str(seed),
        "--max-new", str(max_new), "--codec-chunk-dur", str(chunk_duration),
        "-o", str(destination),
    ]
    env = os.environ.copy()
    env["OMP_NUM_THREADS"] = env.get("OMP_NUM_THREADS", "2")
    env["OPENBLAS_NUM_THREADS"] = env.get("OPENBLAS_NUM_THREADS", "2")
    result = subprocess.run(
        command, input=text, text=True, capture_output=True,
        check=False, timeout=timeout, env=env,
    )
    if result.returncode:
        raise AuditionError(
            f"Falló {destination.name} (código {result.returncode}).\n"
            + (result.stderr or result.stdout)[-3000:]
        )
    info = validate_wav(destination)
    return {
        "file": destination.name,
        "text": text,
        "seed": seed,
        **info,
        "bytes": destination.stat().st_size,
        "sha256": sha256(destination),
        "engine_log": [
            line.strip() for line in (result.stderr + "\n" + result.stdout).splitlines()
            if "[Perf]" in line or "[WAV]" in line
        ],
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    profiles = load_profiles(Path(args.profile))
    engine, model, codec = (Path(value).expanduser().resolve() for value in (args.engine, args.model, args.codec))
    for label, path in (("motor", engine), ("modelo", model), ("codec", codec)):
        if not path.is_file():
            raise AuditionError(f"No se encuentra el {label}: {path}")
    if not os.access(engine, os.X_OK):
        raise AuditionError(f"El motor no tiene permiso de ejecución: {engine}")
    engine_info = profiles["engine"]
    for label, path, expected in (
        ("modelo", model, engine_info["model_sha256"]),
        ("codec", codec, engine_info["codec_sha256"]),
    ):
        actual = sha256(path)
        if actual != expected:
            raise AuditionError(f"SHA256 incorrecto para {label}: {actual} (esperado {expected}).")
    output = Path(args.output).expanduser().resolve()
    if output.exists():
        raise AuditionError(f"La carpeta de salida ya existe; no se sobrescribirá: {output}")
    output.mkdir(parents=True, exist_ok=False)

    comparison = profiles["audition"]["comparison_line"]
    report: dict[str, Any] = {
        "schema_version": 1,
        "status": "completed",
        "profile_status": profiles["status"],
        "performance_direction": profiles["performance_direction"],
        "engine": {
            "name": engine_info["name"], "revision": engine_info["revision"],
            "model_sha256": engine_info["model_sha256"],
            "codec_sha256": engine_info["codec_sha256"],
        },
        "output_directory": str(output),
        "samples": [],
        "safety": {
            "network_calls": False, "model_downloads": False, "installations": False,
            "episode_files_modified": False, "approved_audio_modified": False,
            "uploads_or_publishing": False,
        },
        "human_review_required": True,
    }
    for character_id in ("mara", "teo", "ines", "madre"):
        character = profiles["characters"][character_id]
        prompt, seed = character["prompt"], character["seed"]
        lines = [("comparison", comparison), ("continuity-01", character["consistency_lines"][0]),
                 ("continuity-02", character["consistency_lines"][1])]
        for sample_name, text in lines:
            filename = f"{character_id}-{sample_name}.wav"
            sample = synthesize(
                engine, model, codec, output / filename, text, prompt, seed,
                args.max_new, args.codec_chunk_duration, args.timeout,
            )
            sample.update({"character_id": character_id, "sample_type": sample_name})
            report["samples"].append(sample)
            print(f"OK {filename}: {sample['duration_seconds']} s", flush=True)
    (output / "audition-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True, help="Ruta a qwen-tts compilado.")
    parser.add_argument("--model", required=True, help="Ruta al Talker GGUF.")
    parser.add_argument("--codec", required=True, help="Ruta al tokenizer/codec GGUF.")
    parser.add_argument("--output", required=True, help="Carpeta nueva; nunca se sobrescribe.")
    parser.add_argument("--profile", default=str(PROFILE), help="JSON de perfiles (por defecto, el del repositorio).")
    parser.add_argument("--max-new", type=int, default=160)
    parser.add_argument("--codec-chunk-duration", type=float, default=2.0)
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()
    if args.max_new < 32 or args.timeout < 1 or args.codec_chunk_duration <= 0:
        parser.error("--max-new, --timeout y --codec-chunk-duration deben ser positivos y razonables.")
    try:
        report = run(args)
    except (AuditionError, OSError, subprocess.SubprocessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"\nAudición completada: {len(report['samples'])} WAV")
    print("Escucha las tres frases de cada personaje y comprueba la continuidad de su timbre.")
    print("No se han modificado episodios ni audio aprobado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
