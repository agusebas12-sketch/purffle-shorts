#!/usr/bin/env python3
"""Import layered OpenRaster character art into a safe Purffle asset package."""
from __future__ import annotations

import argparse

from purffle_shorts.openraster import OpenRasterImportError, import_openraster


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extrae capas ORA a PNG y crea un inventario para preparar el rig 2D."
    )
    parser.add_argument("source", help="Archivo .ora exportado desde un editor de dibujo")
    parser.add_argument("destination", help="Carpeta nueva de salida; nunca se sobrescribe")
    args = parser.parse_args()
    try:
        result = import_openraster(args.source, args.destination)
    except OpenRasterImportError as exc:
        parser.exit(2, f"ERROR: {exc}\n")
    print(f"CAPAS IMPORTADAS: {result}")
    print(f"INVENTARIO: {result / 'artwork-inventory.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
