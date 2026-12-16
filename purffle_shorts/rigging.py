"""Hierarchical cut-out character rigs for deterministic 2D anime animation.

Each body part is a transparent PNG with a pivot. Child parts attach to a
parent at an authored point; local rotations and offsets are interpolated
between keyframes. Rendering is offline with Pillow and does not use AI APIs.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image


class RiggingError(ValueError):
    """Invalid 2D character rig or missing artwork."""


def _finite(value: Any, label: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RiggingError(f"{label} debe ser numérico.")
    result = float(value)
    if not math.isfinite(result) or not low <= result <= high:
        raise RiggingError(f"{label} fuera de rango ({low}–{high}).")
    return result


def _point(value: Any, label: str, limit: float) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise RiggingError(f"{label} debe contener [x, y].")
    return (
        _finite(value[0], f"{label}.x", -limit, limit),
        _finite(value[1], f"{label}.y", -limit, limit),
    )


def _keyframes(value: Any, label: str) -> list[dict[str, float]]:
    if not isinstance(value, list) or len(value) < 2:
        raise RiggingError(f"{label} necesita al menos dos keyframes.")
    frames = []
    previous = -1.0
    for index, frame in enumerate(value):
        if not isinstance(frame, dict):
            raise RiggingError(f"{label}[{index}] no es válido.")
        at = _finite(frame.get("at"), f"{label}.at", 0, 1)
        if at <= previous:
            raise RiggingError(f"{label}: los keyframes deben estar ordenados y no repetirse.")
        previous = at
        frames.append({
            "at": at,
            "rotation": _finite(frame.get("rotation", 0), f"{label}.rotation", -180, 180),
            "x": _finite(frame.get("x", 0), f"{label}.x", -2, 2),
            "y": _finite(frame.get("y", 0), f"{label}.y", -2, 2),
        })
    if frames[0]["at"] != 0 or frames[-1]["at"] != 1:
        raise RiggingError(f"{label}: los keyframes deben cubrir at=0 y at=1.")
    return frames


def _sample(frames: list[dict[str, float]], progress: float) -> dict[str, float]:
    for left, right in zip(frames, frames[1:]):
        if left["at"] <= progress <= right["at"]:
            t = (progress - left["at"]) / (right["at"] - left["at"])
            # Smoothstep avoids abrupt starts/stops at authored poses.
            t = t * t * (3 - 2 * t)
            return {
                key: left[key] + (right[key] - left[key]) * t
                for key in ("rotation", "x", "y")
            }
    return dict(frames[-1])


def prepare_rig(data: dict, base: Path) -> dict:
    """Validate a rig and load its PNG parts once for the full render."""
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise RiggingError("Se requiere rig schema_version=1.")
    width, height = data.get("width", 720), data.get("height", 1280)
    if (
        isinstance(width, bool) or isinstance(height, bool)
        or not isinstance(width, int) or not isinstance(height, int)
        or not 64 <= width <= 2048 or not 64 <= height <= 2048
    ):
        raise RiggingError("El lienzo del rig debe medir entre 64 y 2048 px por lado.")
    root_position = _point(data.get("root_position", [0.5, 0.72]), "root_position", 1.5)
    nodes = data.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise RiggingError("El rig necesita al menos una parte en nodes.")
    prepared: dict[str, dict] = {}
    root_ids = []
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            raise RiggingError(f"Parte rig[{index}] no válida.")
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip() or node_id in prepared:
            raise RiggingError("Cada parte necesita un id único.")
        parent = node.get("parent")
        if parent is not None and (not isinstance(parent, str) or not parent.strip()):
            raise RiggingError(f"parent no válido en {node_id}.")
        if parent is None:
            root_ids.append(node_id)
        relative = node.get("image")
        if not isinstance(relative, str) or not relative.strip():
            raise RiggingError(f"La parte {node_id} necesita image PNG.")
        root = base.resolve()
        path = (root / relative).resolve()
        if root not in path.parents or not path.is_file() or path.suffix.lower() != ".png":
            raise RiggingError(f"PNG inexistente o fuera del paquete para {node_id}: {relative}")
        try:
            with Image.open(path) as source:
                image = source.convert("RGBA")
        except OSError as exc:
            raise RiggingError(f"No se pudo leer el PNG de {node_id}: {exc}") from exc
        pivot = _point(node.get("pivot"), f"{node_id}.pivot", 4096)
        if not (0 <= pivot[0] <= image.width and 0 <= pivot[1] <= image.height):
            raise RiggingError(f"El pivote de {node_id} queda fuera de su PNG.")
        attach = None
        if parent is not None:
            attach = _point(node.get("attach"), f"{node_id}.attach", 4096)
        z = node.get("z", index)
        if isinstance(z, bool) or not isinstance(z, int) or not -1000 <= z <= 1000:
            raise RiggingError(f"z debe ser entero entre -1000 y 1000 en {node_id}.")
        prepared[node_id] = {
            "id": node_id, "parent": parent, "image": image,
            "pivot": pivot, "attach": attach, "z": z,
            "keyframes": _keyframes(node.get("keyframes"), f"{node_id}.keyframes"),
        }
    if len(root_ids) != 1:
        raise RiggingError("El rig debe tener exactamente una parte raíz (parent: null).")
    for node in prepared.values():
        if node["parent"] is not None and node["parent"] not in prepared:
            raise RiggingError(f"Parte padre inexistente para {node['id']}.")
    # Detect cycles and guarantee every part descends from the single root.
    root_id = root_ids[0]
    for node_id in prepared:
        seen = set()
        current = node_id
        while current != root_id:
            if current in seen:
                raise RiggingError("El rig contiene una jerarquía circular.")
            seen.add(current)
            parent = prepared[current]["parent"]
            if parent is None or parent not in prepared:
                raise RiggingError(f"{node_id} no está conectado a la raíz del rig.")
            current = parent
    return {
        "width": width, "height": height, "root_position": root_position,
        "root_id": root_id, "nodes": prepared,
    }


def render_rig_frame(rig: dict, progress: float) -> Image.Image:
    """Render one transparent character pose at normalized scene progress 0..1."""
    progress = _finite(progress, "progress", 0, 1)
    width, height = rig["width"], rig["height"]
    world: dict[str, tuple[float, float, float]] = {}
    root_x, root_y = rig["root_position"]
    root_x, root_y = root_x * width, root_y * height

    def resolve(node_id: str) -> tuple[float, float, float]:
        if node_id in world:
            return world[node_id]
        node = rig["nodes"][node_id]
        pose = _sample(node["keyframes"], progress)
        parent_id = node["parent"]
        if parent_id is None:
            result = (root_x + pose["x"] * width, root_y + pose["y"] * height, pose["rotation"])
        else:
            parent_x, parent_y, parent_angle = resolve(parent_id)
            parent = rig["nodes"][parent_id]
            dx = node["attach"][0] - parent["pivot"][0]
            dy = node["attach"][1] - parent["pivot"][1]
            angle = math.radians(parent_angle)
            attach_x = parent_x + math.cos(angle) * dx - math.sin(angle) * dy
            attach_y = parent_y + math.sin(angle) * dx + math.cos(angle) * dy
            offset_x = math.cos(angle) * pose["x"] - math.sin(angle) * pose["y"]
            offset_y = math.sin(angle) * pose["x"] + math.cos(angle) * pose["y"]
            result = (attach_x + offset_x, attach_y + offset_y, parent_angle + pose["rotation"])
        world[node_id] = result
        return result

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for node in sorted(rig["nodes"].values(), key=lambda item: (item["z"], item["id"])):
        pivot_x, pivot_y, angle = resolve(node["id"])
        image = node["image"]
        radians = math.radians(angle)
        cosine, sine = math.cos(radians), math.sin(radians)
        local_x, local_y = node["pivot"]
        # Inverse mapping from output canvas coordinates to the source PNG.
        affine = (
            cosine, sine, local_x - cosine * pivot_x - sine * pivot_y,
            -sine, cosine, local_y + sine * pivot_x - cosine * pivot_y,
        )
        transformed = image.transform(
            (width, height), Image.Transform.AFFINE, affine,
            resample=Image.Resampling.BICUBIC,
        )
        canvas.alpha_composite(transformed)
    return canvas
