#!/usr/bin/env python3
"""Build a validated offline 2D rig from artwork inventory and explicit mapping."""
from __future__ import annotations

import argparse

from purffle_shorts.rig_authoring import RigAuthoringError, build_rig_from_inventory


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Construye un rig 2D desde un inventario ORA y una asignación explícita de articulaciones."
    )
    parser.add_argument("inventory", help="Ruta a artwork-inventory.json")
    parser.add_argument("authoring", help="JSON con padres, pivotes, uniones y keyframes explícitos")
    parser.add_argument("output", help="Ruta nueva para el rig.json; nunca se sobrescribe")
    args = parser.parse_args()
    try:
        result = build_rig_from_inventory(args.inventory, args.authoring, args.output)
    except RigAuthoringError as exc:
        parser.exit(2, f"ERROR: {exc}\n")
    print(f"RIG VALIDADO: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
