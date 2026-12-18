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

from .animation_actions import build_action_keyframes
from .motion_easing import ease_progress, sample_spline, validate_easing

_MAX_TOTAL_RIG_PIXELS = 32 * 1024 * 1024
_MAX_RIG_TRANSFORM_CACHE_BYTES = 64 * 1024 * 1024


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


def _rig_easing(value: Any, label: str) -> str:
    try:
        return validate_easing(value)
    except ValueError as exc:
        raise RiggingError(f"{label}.easing: {exc}") from exc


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
            "easing": _rig_easing(frame.get("easing", "smooth"), label),
            "rotation": _finite(frame.get("rotation", 0), f"{label}.rotation", -180, 180),
            "x": _finite(frame.get("x", 0), f"{label}.x", -4096, 4096),
            "y": _finite(frame.get("y", 0), f"{label}.y", -4096, 4096),
        })
    if frames[0]["at"] != 0 or frames[-1]["at"] != 1:
        raise RiggingError(f"{label}: los keyframes deben cubrir at=0 y at=1.")
    return frames


def _sample(frames: list[dict[str, float]], progress: float) -> dict[str, float]:
    for left, right in zip(frames, frames[1:]):
        if left["at"] <= progress <= right["at"]:
            easing = left.get("easing", "smooth")
            if easing == "spline":
                return sample_spline(frames, progress, ("rotation", "x", "y"))
            t = (progress - left["at"]) / (right["at"] - left["at"])
            t = ease_progress(t, easing)
            return {
                key: left[key] + (right[key] - left[key]) * t
                for key in ("rotation", "x", "y")
            }
    return dict(frames[-1])


def _load_rig_png(path: Path, label: str, remaining_pixels: int) -> tuple[Image.Image, int]:
    """Check PNG dimensions and aggregate budget before allocating decoded RGBA pixels."""
    try:
        with Image.open(path) as source:
            if source.format != "PNG":
                raise RiggingError(f"{label} no contiene datos PNG válidos.")
            width, height = source.size
            pixels = width * height
            if width > 4096 or height > 4096 or pixels > 16777216:
                raise RiggingError(f"{label} supera el límite seguro de 4096 px / 16 MP.")
            if pixels > remaining_pixels:
                raise RiggingError("El conjunto de PNG del rig supera el presupuesto total de píxeles permitido.")
            image = source.convert("RGBA")
    except (OSError, Image.DecompressionBombError) as exc:
        raise RiggingError(f"No se pudo leer {label}: {exc}") from exc
    return image, pixels


def prepare_rig(
    data: dict, base: Path, *, image_cache: dict[Path, Image.Image] | None = None,
    max_total_pixels: int = _MAX_TOTAL_RIG_PIXELS,
) -> dict:
    """Validate a rig and reuse decoded PNG parts across scenes when supplied."""
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise RiggingError("Se requiere rig schema_version=1.")
    width, height = data.get("width", 720), data.get("height", 1280)
    if (
        isinstance(width, bool) or isinstance(height, bool)
        or not isinstance(width, int) or not isinstance(height, int)
        or not 64 <= width <= 2048 or not 64 <= height <= 2048
    ):
        raise RiggingError("El lienzo del rig debe medir entre 64 y 2048 px por lado.")
    if (
        isinstance(max_total_pixels, bool) or not isinstance(max_total_pixels, int)
        or max_total_pixels < 0
    ):
        raise RiggingError("El presupuesto de píxeles del render debe ser un entero positivo.")
    image_cache = image_cache if image_cache is not None else {}
    root_position = _point(data.get("root_position", [0.5, 0.72]), "root_position", 1.5)
    nodes = data.get("nodes")
    if not isinstance(nodes, list) or not nodes or len(nodes) > 64:
        raise RiggingError("El rig necesita entre 1 y 64 partes en nodes.")
    prepared: dict[str, dict] = {}
    root_ids = []
    total_image_pixels = 0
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
        if path in image_cache:
            image = image_cache[path]
            image_pixels = 0
        else:
            image, image_pixels = _load_rig_png(
                path, f"el PNG de {node_id}",
                min(_MAX_TOTAL_RIG_PIXELS, max_total_pixels) - total_image_pixels,
            )
            image_cache[path] = image
        total_image_pixels += image_pixels
        variants_data = node.get("variants", {})
        if not isinstance(variants_data, dict):
            raise RiggingError(f"variants debe ser un mapa de estados a PNG en {node_id}.")
        variants = {}
        for state, variant_relative in variants_data.items():
            if not isinstance(state, str) or not state or not isinstance(variant_relative, str):
                raise RiggingError(f"Variante facial no válida en {node_id}.")
            variant_path = (root / variant_relative).resolve()
            if root not in variant_path.parents or not variant_path.is_file() or variant_path.suffix.lower() != ".png":
                raise RiggingError(f"PNG de variante inexistente o fuera del paquete para {node_id}: {variant_relative}")
            if variant_path in image_cache:
                variants[state] = image_cache[variant_path]
                variant_pixels = 0
            else:
                variants[state], variant_pixels = _load_rig_png(
                    variant_path, f"la variante {state} de {node_id}",
                    min(_MAX_TOTAL_RIG_PIXELS, max_total_pixels) - total_image_pixels,
                )
                image_cache[variant_path] = variants[state]
            if variants[state].size != image.size:
                raise RiggingError(f"Todas las variantes de {node_id} deben tener el mismo tamaño.")
            total_image_pixels += variant_pixels
        state_frames = node.get("state_keyframes", [])
        if not isinstance(state_frames, list):
            raise RiggingError(f"state_keyframes debe ser una lista en {node_id}.")
        clean_states = []
        previous_state_at = -1.0
        for state_frame in state_frames:
            if not isinstance(state_frame, dict) or state_frame.get("state") not in variants:
                raise RiggingError(f"Cada estado de {node_id} debe referenciar una variante existente.")
            at = _finite(state_frame.get("at"), f"{node_id}.state_keyframe.at", 0, 1)
            if at <= previous_state_at:
                raise RiggingError(f"Los estados de {node_id} deben estar ordenados y no repetirse.")
            previous_state_at = at
            clean_states.append({"at": at, "state": state_frame["state"]})
        if clean_states and (clean_states[0]["at"] != 0 or clean_states[-1]["at"] != 1):
            raise RiggingError(f"Los estados de {node_id} deben cubrir at=0 y at=1.")
        action = node.get("action")
        actions = node.get("actions")
        if action is not None and actions is not None:
            raise RiggingError(f"{node_id} no puede combinar action y actions; usa solo actions.")
        if action is not None:
            if not isinstance(action, dict) or not isinstance(action.get("name"), str):
                raise RiggingError(f"action de {node_id} debe incluir name.")
            actions = [action]
        if actions is not None:
            if not isinstance(actions, list) or not 1 <= len(actions) <= 8:
                raise RiggingError(f"actions de {node_id} debe contener entre 1 y 8 acciones.")
            if "keyframes" in node:
                raise RiggingError(f"{node_id} no puede declarar keyframes y actions a la vez.")
            try:
                tracks = []
                for action_index, item in enumerate(actions):
                    if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                        raise RiggingError(
                            f"actions[{action_index}] de {node_id} debe incluir name."
                        )
                    start = _finite(
                        item.get("start", 0), f"{node_id}.actions[{action_index}].start", 0, 1
                    )
                    end = _finite(
                        item.get("end", 1), f"{node_id}.actions[{action_index}].end", 0, 1
                    )
                    if end <= start:
                        raise RiggingError(
                            f"actions[{action_index}] de {node_id}: end debe ser mayor que start."
                        )
                    local_frames = build_action_keyframes(
                        item["name"], cycles=item.get("cycles", 1),
                        amplitude=item.get("amplitude", 1.0),
                    )
                    motion_quality = item.get("motion_quality", "standard")
                    if motion_quality not in {"standard", "natural"}:
                        raise RiggingError(
                            f"actions[{action_index}].motion_quality debe ser standard o natural."
                        )
                    tracks.append((local_frames, start, end, motion_quality))
                moments = sorted({
                    0.0, 1.0,
                    *(
                        start + (end - start) * frame["at"]
                        for track, start, end, _ in tracks
                        for frame in track
                    ),
                })
                if len(moments) > 512:
                    raise RiggingError(f"actions de {node_id} generan más de 512 keyframes.")
                keyframes = []
                for moment in moments:
                    natural_motion = any(quality == "natural" for _, _, _, quality in tracks)
                    pose = {
                        "at": moment, "easing": "spline" if natural_motion else "smooth",
                        "rotation": 0.0, "x": 0.0, "y": 0.0,
                    }
                    for track, start, end, _ in tracks:
                        if moment < start:
                            continue
                        progress = min(1.0, (moment - start) / (end - start))
                        sample = _sample(track, progress)
                        for axis in ("rotation", "x", "y"):
                            pose[axis] += sample[axis]
                    # Action offsets are authored in local pixels. Root offsets
                    # are normalized fractions of the rig canvas, so convert once.
                    if parent is None:
                        pose["x"] /= width
                        pose["y"] /= height
                    keyframes.append(pose)
            except ValueError as exc:
                raise RiggingError(f"Acción no válida en {node_id}: {exc}") from exc
        else:
            keyframes = _keyframes(node.get("keyframes"), f"{node_id}.keyframes")
        if parent is None:
            for frame in keyframes:
                _finite(frame["x"], f"{node_id}.root.x", -2, 2)
                _finite(frame["y"], f"{node_id}.root.y", -2, 2)
        pivot = _point(node.get("pivot"), f"{node_id}.pivot", 4096)
        if not (0 <= pivot[0] <= image.width and 0 <= pivot[1] <= image.height):
            raise RiggingError(f"El pivote de {node_id} queda fuera de su PNG.")
        attach = None
        if parent is not None:
            attach = _point(node.get("attach"), f"{node_id}.attach", 4096)
        z = node.get("z", index)
        if isinstance(z, bool) or not isinstance(z, int) or not -1000 <= z <= 1000:
            raise RiggingError(f"z debe ser entero entre -1000 y 1000 en {node_id}.")
        follow_through = node.get("follow_through")
        if follow_through is not None:
            if parent is None or not isinstance(follow_through, dict):
                raise RiggingError(
                    f"follow_through de {node_id} solo admite un objeto en partes hijas."
                )
            follow_through = {
                "delay": _finite(
                    follow_through.get("delay", 0.06),
                    f"{node_id}.follow_through.delay", 0, 0.25,
                ),
                "strength": _finite(
                    follow_through.get("strength", 0.5),
                    f"{node_id}.follow_through.strength", 0, 1,
                ),
            }
        prepared[node_id] = {
            "id": node_id, "parent": parent, "image": image,
            "pivot": pivot, "attach": attach, "z": z,
            "keyframes": keyframes, "variants": variants,
            "state_keyframes": clean_states,
            "follow_through": follow_through,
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
        "image_pixels": total_image_pixels,
    }


def render_rig_frame(
    rig: dict, progress: float, asset_cache: dict | None = None
) -> Image.Image:
    """Render one transparent character pose, rotating only each small cut-out PNG."""
    progress = _finite(progress, "progress", 0, 1)
    width, height = rig["width"], rig["height"]
    world: dict[tuple[str, float], tuple[float, float, float]] = {}
    root_x, root_y = rig["root_position"]
    root_x, root_y = root_x * width, root_y * height

    def resolve(
        node_id: str, at_progress: float = progress
    ) -> tuple[float, float, float]:
        cache_key = (node_id, round(at_progress, 9))
        if cache_key in world:
            return world[cache_key]
        node = rig["nodes"][node_id]
        pose = _sample(node["keyframes"], at_progress)
        parent_id = node["parent"]
        if parent_id is None:
            result = (
                root_x + pose["x"] * width,
                root_y + pose["y"] * height,
                pose["rotation"],
            )
        else:
            parent_x, parent_y, parent_angle = resolve(parent_id, at_progress)
            parent = rig["nodes"][parent_id]
            dx = node["attach"][0] - parent["pivot"][0]
            dy = node["attach"][1] - parent["pivot"][1]
            angle = math.radians(parent_angle)
            attach_x = parent_x + math.cos(angle) * dx - math.sin(angle) * dy
            attach_y = parent_y + math.sin(angle) * dx + math.cos(angle) * dy
            offset_x = math.cos(angle) * pose["x"] - math.sin(angle) * pose["y"]
            offset_y = math.sin(angle) * pose["x"] + math.cos(angle) * pose["y"]
            child_angle = parent_angle + pose["rotation"]
            follow = node["follow_through"]
            if follow is not None:
                delayed_progress = max(0.0, at_progress - follow["delay"])
                delayed_parent_angle = resolve(parent_id, delayed_progress)[2]
                angular_lag = (
                    (delayed_parent_angle - parent_angle + 180.0) % 360.0
                ) - 180.0
                child_angle += angular_lag * follow["strength"]
            result = (
                attach_x + offset_x,
                attach_y + offset_y,
                child_angle,
            )
        world[cache_key] = result
        return result

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    cache = asset_cache if asset_cache is not None else {}
    transform_cache = cache.setdefault("rig-transforms", {})
    for node in sorted(rig["nodes"].values(), key=lambda item: (item["z"], item["id"])):
        pivot_x, pivot_y, angle = resolve(node["id"])
        image = node["image"]
        if node["state_keyframes"]:
            active_state = node["state_keyframes"][0]["state"]
            for state_frame in node["state_keyframes"]:
                if state_frame["at"] > progress:
                    break
                active_state = state_frame["state"]
            image = node["variants"][active_state]

        normalized_angle = round(float(angle), 3)
        cache_key = (id(node), id(image), normalized_angle)
        if normalized_angle and cache_key in transform_cache:
            rotated, rotated_pivot = transform_cache[cache_key]
        elif normalized_angle:
            # Rotate only the small transparent part, not a full 720x1280 canvas.
            rotated = image.rotate(
                -normalized_angle, resample=Image.Resampling.BICUBIC, expand=True
            )
            radians = math.radians(normalized_angle)
            cosine, sine = math.cos(radians), math.sin(radians)
            center_x, center_y = image.width / 2, image.height / 2
            rotated_pivot = (
                cosine * (node["pivot"][0] - center_x)
                - sine * (node["pivot"][1] - center_y)
                + rotated.width / 2,
                sine * (node["pivot"][0] - center_x)
                + cosine * (node["pivot"][1] - center_y)
                + rotated.height / 2,
            )
            item_bytes = rotated.width * rotated.height * 4
            cached_bytes = sum(
                value[0].width * value[0].height * 4
                for value in transform_cache.values()
            )
            while transform_cache and cached_bytes + item_bytes > _MAX_RIG_TRANSFORM_CACHE_BYTES:
                oldest_key = next(iter(transform_cache))
                evicted = transform_cache.pop(oldest_key)
                cached_bytes -= evicted[0].width * evicted[0].height * 4
            if item_bytes <= _MAX_RIG_TRANSFORM_CACHE_BYTES:
                transform_cache[cache_key] = (rotated, rotated_pivot)
        else:
            rotated = image
            rotated_pivot = node["pivot"]

        position = (
            round(pivot_x - rotated_pivot[0]),
            round(pivot_y - rotated_pivot[1]),
        )
        canvas.alpha_composite(rotated, position)
    return canvas
