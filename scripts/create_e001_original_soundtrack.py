#!/usr/bin/env python3
"""Generate and mix E001's original soundtrack without re-synthesizing dialogue."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from purffle_shorts.original_score import generate_e001_soundtrack  # noqa: E402
from purffle_shorts.soundtrack import mix_approved_dialogue  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episode-dir", type=Path, default=Path(
        "production/series/el-ultimo-color-del-cielo/episodes/episode-001/production"
    ))
    parser.add_argument("--dialogue", default="audio-qwen3-e001.mp3")
    parser.add_argument("--timing", default="audio-timing-qwen3-e001.json")
    parser.add_argument("--manifest", default="audio-manifest-qwen3.json")
    parser.add_argument("--asset-dir", default="original-soundtrack-e001-v1")
    parser.add_argument("--output", default="audio-qwen3-e001-fullmix-v1.mp3")
    args = parser.parse_args()

    episode = args.episode_dir.expanduser().resolve()
    dialogue = episode / args.dialogue
    timing = episode / args.timing
    source_manifest = episode / args.manifest
    asset_dir = episode / args.asset_dir
    output = episode / args.output
    target_manifest = episode / "audio-manifest-qwen3-soundtrack-v1.json"

    for path in (dialogue, timing, source_manifest):
        if not path.is_file():
            parser.error(f"No existe el archivo requerido: {path}")
    for path in (asset_dir, output, target_manifest):
        if path.exists():
            parser.error(f"Protección: no se sobrescribirá ni reutilizará: {path}")

    timing_data = json.loads(timing.read_text(encoding="utf-8"))
    if abs(float(timing_data.get("duration", 0)) - 45.024) > 0.15:
        parser.error("El calendario no parece corresponder al master Qwen3 E001 aprobado.")
    if len(timing_data.get("dialogue", [])) != 9:
        parser.error("Se esperaban las nueve intervenciones aprobadas de E001.")

    assets = generate_e001_soundtrack(asset_dir)
    manifest = json.loads(source_manifest.read_text(encoding="utf-8"))
    manifest["music"] = assets["music"].relative_to(episode).as_posix()
    manifest["music_volume"] = 0.42
    manifest["music_ducking"] = True
    manifest["effects"] = [
        {"file": assets["radio_tuning"].relative_to(episode).as_posix(), "at": 0.65, "volume": 0.45},
        {"file": assets["radio_lock"].relative_to(episode).as_posix(), "at": 10.85, "volume": 0.38},
        {"file": assets["photo_reveal"].relative_to(episode).as_posix(), "at": 25.75, "volume": 0.52},
        {"file": assets["coordinate_pulse"].relative_to(episode).as_posix(), "at": 39.55, "volume": 0.42},
        {"file": assets["threshold_whoosh"].relative_to(episode).as_posix(), "at": 42.55, "volume": 0.32},
    ]
    target_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    try:
        result = mix_approved_dialogue(dialogue, timing, target_manifest, output)
    except Exception:
        # Keep generated assets and manifest for inspection; never delete user data.
        raise
    print("BANDA SONORA ORIGINAL E001 GENERADA")
    print(f"Manifiesto: {target_manifest}")
    print(f"Recursos:   {asset_dir}")
    print(f"Mezcla:     {result}")
    print("El diálogo aprobado se reutilizó sin volver a sintetizarlo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
