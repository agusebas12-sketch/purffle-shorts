"""Build a validated 2D rig from an OpenRaster inventory and explicit authoring data.

No anatomy, pivots, attachment points, or parent relationships are inferred.
The generated rig uses only local PNG assets and the existing Pillow renderer.
"""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
from typing import Any

from .rigging import RiggingError, prepare_rig


class RigAuthoringError(ValueError):
    """Invalid inventory, explicit rig mapping, or output destination."""


def _positive_int(value: Any, label: str, maximum: int = 2048) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise RigAuthoringError(f"{label} debe ser un entero entre 1 y {maximum}.")
    return value


def _safe_asset(root: Path, relative: Any, label: str) -> str:
    if not isinstance(relative, str) or not relative.strip() or "\\" in relative or "\x00" in relative:
        raise RigAuthoringError(f"Ruta de imagen no válida en {label}.")
    path = PurePosixPath(relative)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise RigAuthoringError(f"Ruta insegura en {label}.")
    resolved = (root / Path(*path.parts)).resolve()
    if root not in resolved.parents or not resolved.is_file() or resolved.is_symlink():
        raise RigAuthoringError(f"PNG inexistente o fuera del paquete en {label}: {relative}")
    if resolved.suffix.lower() != ".png":
        raise RigAuthoringError(f"El recurso de {label} debe ser PNG.")
    return relative


def build_rig_from_inventory(
    inventory_path: str | Path,
    authoring_path: str | Path,
    output_path: str | Path,
) -> Path:
    """Create a rig JSON beside its artwork package without overwriting anything."""
    inventory_file = Path(inventory_path)
    authoring_file = Path(authoring_path)
    output_file = Path(output_path)
    if inventory_file.is_symlink() or authoring_file.is_symlink():
        raise RigAuthoringError("Los manifiestos de entrada no pueden ser enlaces simbólicos.")
    if not inventory_file.is_file() or not authoring_file.is_file():
        raise RigAuthoringError("No se encuentran el inventario y/o el archivo de autoría.")
    package_root = inventory_file.parent.resolve()
    if output_file.parent.resolve() != package_root:
        raise RigAuthoringError("El rig de salida debe guardarse junto al inventario para mantener rutas relativas.")
    if output_file.exists() or output_file.is_symlink():
        raise RigAuthoringError("El archivo de salida ya existe; no se sobrescribirá.")

    try:
        inventory = json.loads(inventory_file.read_text(encoding="utf-8"))
        authoring = json.loads(authoring_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RigAuthoringError(f"No se pudieron leer los manifiestos JSON: {exc}") from exc

    if not isinstance(inventory, dict) or inventory.get("format") != "purffle-character-artwork-inventory" or inventory.get("schema_version") != 1:
        raise RigAuthoringError("Se requiere artwork-inventory schema_version=1.")
    if not isinstance(authoring, dict) or authoring.get("schema_version") != 1:
        raise RigAuthoringError("Se requiere un archivo de autoría schema_version=1.")
    allowed_top = {"schema_version", "width", "height", "root_position", "nodes"}
    if set(authoring) - allowed_top:
        raise RigAuthoringError("El archivo de autoría contiene campos superiores desconocidos.")
    width = _positive_int(authoring.get("width"), "width")
    height = _positive_int(authoring.get("height"), "height")
    root_position = authoring.get("root_position", [0.5, 0.72])
    if not isinstance(root_position, list) or len(root_position) != 2:
        raise RigAuthoringError("root_position debe ser [x, y].")

    canvas = inventory.get("canvas")
    if not isinstance(canvas, dict):
        raise RigAuthoringError("El inventario no contiene dimensiones del lienzo.")
    _positive_int(canvas.get("width"), "ancho del lienzo", 4096)
    _positive_int(canvas.get("height"), "alto del lienzo", 4096)
    layers = inventory.get("layers")
    if not isinstance(layers, list) or not layers:
        raise RigAuthoringError("El inventario no contiene capas.")
    inventory_layers: dict[str, dict] = {}
    for item in layers:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            raise RigAuthoringError("Cada capa del inventario necesita un id.")
        if item["id"] in inventory_layers:
            raise RigAuthoringError(f"Id de capa duplicado en el inventario: {item['id']}")
        inventory_layers[item["id"]] = item

    node_specs = authoring.get("nodes")
    if not isinstance(node_specs, list) or not node_specs or len(node_specs) > 64:
        raise RigAuthoringError("nodes debe contener entre 1 y 64 partes.")
    allowed_node = {"id", "layer_id", "parent", "pivot", "attach", "z", "keyframes", "action", "variants", "state_keyframes"}
    nodes = []
    used_layers: set[str] = set()
    for index, spec in enumerate(node_specs):
        if not isinstance(spec, dict) or set(spec) - allowed_node:
            raise RigAuthoringError(f"Definición de nodo {index} no válida o con campos desconocidos.")
        node_id = spec.get("id")
        layer_id = spec.get("layer_id")
        if not isinstance(node_id, str) or not node_id.strip():
            raise RigAuthoringError(f"El nodo {index} necesita un id explícito.")
        if not isinstance(layer_id, str) or layer_id not in inventory_layers:
            raise RigAuthoringError(f"layer_id desconocido en el nodo {node_id}.")
        if layer_id in used_layers:
            raise RigAuthoringError(f"La capa {layer_id} está asignada a más de un nodo.")
        used_layers.add(layer_id)
        layer = inventory_layers[layer_id]
        if layer.get("visible") is not True:
            raise RigAuthoringError(
                f"La capa {layer_id} está oculta en el inventario; hazla visible en el documento ORA antes de crear el rig."
            )
        opacity = layer.get("effective_opacity", 1.0)
        if isinstance(opacity, bool) or not isinstance(opacity, (int, float)) or opacity != 1:
            raise RigAuthoringError(
                f"La capa {layer_id} tiene opacidad distinta de 100%; ajusta la opacidad en ORA antes de crear el rig."
            )
        if layer.get("composite_op", "svg:src-over") != "svg:src-over":
            raise RigAuthoringError(
                f"La capa {layer_id} usa un modo de composición no compatible con el rig 2D."
            )
        image = _safe_asset(package_root, layer.get("image"), f"capa {layer_id}")
        node = {
            "id": node_id,
            "parent": spec.get("parent"),
            "image": image,
            "pivot": spec.get("pivot"),
            "z": spec.get("z", index),
        }
        if node["parent"] is not None:
            node["attach"] = spec.get("attach")
        if "keyframes" in spec:
            node["keyframes"] = spec["keyframes"]
        if "action" in spec:
            node["action"] = spec["action"]
        if "variants" in spec:
            variants = spec["variants"]
            if not isinstance(variants, dict):
                raise RigAuthoringError(f"variants debe ser un objeto en {node_id}.")
            node["variants"] = {
                state: _safe_asset(package_root, path, f"variante {state} de {node_id}")
                for state, path in variants.items()
            }
        if "state_keyframes" in spec:
            node["state_keyframes"] = spec["state_keyframes"]
        nodes.append(node)

    rig = {
        "schema_version": 1,
        "width": width,
        "height": height,
        "root_position": root_position,
        "nodes": nodes,
    }
    try:
        # Reuse the production validator so the generated file is render-ready,
        # not merely syntactically valid JSON.
        prepare_rig(rig, package_root)
    except RiggingError as exc:
        raise RigAuthoringError(f"El rig generado no supera la validación: {exc}") from exc

    payload = (json.dumps(rig, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    descriptor = None
    try:
        descriptor = os.open(output_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(descriptor, "wb") as stream:
            descriptor = None
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError as exc:
        raise RigAuthoringError("El archivo de salida apareció durante la operación; no se sobrescribió.") from exc
    except OSError as exc:
        if descriptor is not None:
            os.close(descriptor)
        try:
            output_file.unlink()
        except OSError:
            pass
        raise RigAuthoringError(f"No se pudo escribir el rig: {exc}") from exc
    return output_file
