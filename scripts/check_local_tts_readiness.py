#!/usr/bin/env python3
"""Read-only hardware preflight for an optional local Pocket TTS experiment.

This script never installs packages, downloads model weights, writes audio, or
changes Purffle production files. A positive result is only permission to run
a separate controlled test; it is not a compatibility guarantee.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import sys
from pathlib import Path

MIN_AVAILABLE_RAM_GIB = 4.0
MIN_FREE_DISK_GIB = 8.0
SUPPORTED_PYTHON = (3, 10)


def available_ram_gib(meminfo: Path = Path("/proc/meminfo")) -> float | None:
    """Return MemAvailable in GiB, or None when the OS does not expose it."""
    try:
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                kib = int(line.split()[1])
                return kib / (1024 * 1024)
    except (OSError, ValueError, IndexError):
        return None
    return None


def inspect_runtime(target: Path) -> dict:
    ram = available_ram_gib()
    try:
        free_disk = shutil.disk_usage(target).free / (1024 ** 3)
    except OSError:
        free_disk = None

    python_ok = sys.version_info >= SUPPORTED_PYTHON
    ram_ok = ram is not None and ram >= MIN_AVAILABLE_RAM_GIB
    disk_ok = free_disk is not None and free_disk >= MIN_FREE_DISK_GIB
    blockers = []
    if not python_ok:
        blockers.append("Python 3.10 or newer is required by Pocket TTS.")
    if ram is None:
        blockers.append("Available RAM could not be measured.")
    elif not ram_ok:
        blockers.append(
            f"Only {ram:.2f} GiB RAM is available; at least "
            f"{MIN_AVAILABLE_RAM_GIB:.0f} GiB is required for a cautious test."
        )
    if free_disk is None:
        blockers.append("Free disk space could not be measured.")
    elif not disk_ok:
        blockers.append(
            f"Only {free_disk:.2f} GiB disk space is free; at least "
            f"{MIN_FREE_DISK_GIB:.0f} GiB is required for an isolated test."
        )

    ready = python_ok and ram_ok and disk_ok
    return {
        "status": "ready_for_separate_controlled_test" if ready else "blocked",
        "python": platform.python_version(),
        "python_supported": python_ok,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "available_ram_gib": round(ram, 2) if ram is not None else None,
        "free_disk_gib": round(free_disk, 2) if free_disk is not None else None,
        "pocket_tts_installed": importlib.util.find_spec("pocket_tts") is not None,
        "thresholds": {
            "minimum_available_ram_gib": MIN_AVAILABLE_RAM_GIB,
            "minimum_free_disk_gib": MIN_FREE_DISK_GIB,
        },
        "blockers": blockers,
        "safety": (
            "Read-only: no installation, model download, synthesis, or production-file changes."
        ),
        "caveat": (
            "Passing this check does not prove Android/proot compatibility or voice quality. "
            "Do not install or download a model until a separate plan is approved."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path",
        type=Path,
        default=Path.cwd(),
        help="Filesystem location whose free space should be checked (default: current directory).",
    )
    args = parser.parse_args()
    report = inspect_runtime(args.path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "ready_for_separate_controlled_test" else 2


if __name__ == "__main__":
    raise SystemExit(main())
