"""Offline 2D cut-out animation renderer for Purffle.

Composites supplied transparent character sprites over scene backgrounds and interpolates
position/scale/rotation keyframes. It is genuine per-frame character-layer motion, not
generative AI animation. All assets are user-supplied; no network, API, or publishing.
"""
from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from .animation_actions import build_spanish_viseme_keyframes
from .camera_motion import CameraMotionError, apply_camera, camera_pose, prepare_camera
from .motion_easing import ease_progress, sample_spline, validate_easing
from .rigging import RiggingError, prepare_rig, render_rig_frame
from .visual_effects import VisualEffectsError, prepare_effects, render_effects

_MAX_TOTAL_MANIFEST_RIG_PIXELS = 64 * 1024 * 1024


class MotionRenderError(ValueError):
    """Invalid motion manifest or unavailable local rendering dependency."""


def _number(value: Any, label: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MotionRenderError(f"{label} debe ser numérico.")
    result = float(value)
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise MotionRenderError(f"{label} fuera de rango ({minimum}–{maximum}).")
    return result


def apply_audio_timing(data: dict, timing: dict) -> dict:
    """Return a motion manifest aligned to measured Qwen3 dialogue and scene timings."""
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise MotionRenderError("Se requiere un manifiesto motion schema_version=1.")
    if not isinstance(timing, dict):
        raise MotionRenderError("El archivo de timing de audio debe ser un objeto JSON.")
    motion_scenes = data.get("scenes")
    audio_scenes = timing.get("scenes")
    dialogue = timing.get("dialogue")
    if not isinstance(motion_scenes, list) or not motion_scenes:
        raise MotionRenderError("El manifiesto de movimiento necesita escenas.")
    if any(not isinstance(scene, dict) for scene in motion_scenes):
        raise MotionRenderError("Cada escena del manifiesto de movimiento debe ser un objeto.")
    if not isinstance(audio_scenes, list) or len(audio_scenes) != len(motion_scenes):
        raise MotionRenderError("El timing de audio debe contener exactamente las mismas escenas que el manifiesto.")
    if not isinstance(dialogue, list):
        raise MotionRenderError(
            "El timing no contiene dialogue con tiempos por intervención. "
            "Vuelve a generar el audio con la versión actual de Purffle."
        )

    aligned = copy.deepcopy(data)
    ordered_timings: list[dict] = [None] * len(motion_scenes)
    for entry in audio_scenes:
        if not isinstance(entry, dict):
            raise MotionRenderError("Cada escena del timing de audio debe ser un objeto.")
        raw_index = entry.get("scene_index")
        if isinstance(raw_index, bool) or not isinstance(raw_index, (int, float)) or not float(raw_index).is_integer():
            raise MotionRenderError("scene_index del timing debe ser un entero.")
        index = int(raw_index)
        if not 0 <= index < len(motion_scenes) or ordered_timings[index] is not None:
            raise MotionRenderError("scene_index del timing está fuera de rango o repetido.")
        start = _number(entry.get("start"), f"audio_timing.scenes[{index}].start", 0, 86400)
        duration = _number(entry.get("duration"), f"audio_timing.scenes[{index}].duration", 0.5, 900)
        ordered_timings[index] = {"start": start, "duration": duration}

    cursor = 0.0
    for index, entry in enumerate(ordered_timings):
        if entry is None:
            raise MotionRenderError(f"Falta el timing de la escena {index}.")
        if abs(entry["start"] - cursor) > 0.05:
            raise MotionRenderError("Los tiempos de escena de audio no son contiguos o están desordenados.")
        aligned["scenes"][index]["duration"] = entry["duration"]
        if "animation_duration" in aligned["scenes"][index]:
            if _number(
                aligned["scenes"][index]["animation_duration"],
                f"scene[{index}].animation_duration", 0.5, 900,
            ) > entry["duration"]:
                raise MotionRenderError(
                    f"animation_duration de la escena {index} supera la duración medida del audio."
                )
        aligned["scenes"][index]["dialogue"] = []
        cursor = entry["start"] + entry["duration"]

    declared_total = _number(timing.get("duration"), "audio_timing.duration", 0.5, 900)
    if abs(declared_total - cursor) > 0.05:
        raise MotionRenderError("La duración total del timing no coincide con sus escenas.")

    for line_index, line in enumerate(dialogue):
        if not isinstance(line, dict):
            raise MotionRenderError(f"dialogue[{line_index}] debe ser un objeto.")
        raw_index = line.get("scene_index")
        if isinstance(raw_index, bool) or not isinstance(raw_index, (int, float)) or not float(raw_index).is_integer():
            raise MotionRenderError(f"dialogue[{line_index}].scene_index debe ser un entero.")
        index = int(raw_index)
        if not 0 <= index < len(ordered_timings):
            raise MotionRenderError(f"dialogue[{line_index}] referencia una escena inexistente.")
        speaker = line.get("character_id")
        text = line.get("text")
        if not isinstance(speaker, str) or not speaker.strip():
            raise MotionRenderError(f"dialogue[{line_index}] necesita character_id.")
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise MotionRenderError(f"dialogue[{line_index}] necesita texto de 1 a 2000 caracteres.")
        start = _number(line.get("start"), f"dialogue[{line_index}].start", 0, 86400)
        end = _number(line.get("end"), f"dialogue[{line_index}].end", 0, 86400)
        scene_timing = ordered_timings[index]
        scene_end = scene_timing["start"] + scene_timing["duration"]
        if end <= start or start < scene_timing["start"] - 0.05 or end > scene_end + 0.05:
            raise MotionRenderError(f"dialogue[{line_index}] queda fuera de los límites de su escena.")
        aligned["scenes"][index]["dialogue"].append({
            "speaker": speaker, "text": text, "start": start, "end": end,
        })

    for index, scene in enumerate(aligned["scenes"]):
        if len(scene["dialogue"]) > 500:
            raise MotionRenderError(f"La escena {index} supera el límite de 500 intervenciones.")
        intervals: dict[str, list[tuple[float, float]]] = {}
        for line in scene["dialogue"]:
            intervals.setdefault(line["speaker"], []).append((line["start"], line["end"]))
        for speaker, spans in intervals.items():
            spans.sort()
            if any(current[0] < previous[1] for previous, current in zip(spans, spans[1:])):
                raise MotionRenderError(
                    f"Las intervenciones de {speaker} se solapan en la escena {index}."
                )
    return aligned


def _validated_easing(value: Any, label: str) -> str:
    try:
        return validate_easing(value)
    except ValueError as exc:
        raise MotionRenderError(f"{label}: {exc}") from exc


def _keyframes(layer: dict) -> list[dict]:
    frames = layer.get("keyframes")
    if not isinstance(frames, list) or len(frames) < 2:
        raise MotionRenderError("Cada personaje necesita al menos dos keyframes.")
    previous = -1.0
    clean = []
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise MotionRenderError("Keyframe no válido.")
        at = _number(frame.get("at"), "keyframe.at", 0, 1)
        if at <= previous:
            raise MotionRenderError("Los keyframes deben estar ordenados y no repetirse.")
        previous = at
        clean_frame = {
            "at": at,
            "easing": _validated_easing(frame.get("easing", "smooth"), "keyframe.easing"),
            "x": _number(frame.get("x"), "keyframe.x", -1, 2),
            "y": _number(frame.get("y"), "keyframe.y", -1, 2),
            "scale": _number(frame.get("scale", 1), "keyframe.scale", 0.05, 4),
            "rotation": _number(frame.get("rotation", 0), "keyframe.rotation", -180, 180),
        }
        path = frame.get("path")
        if path is not None:
            if index == len(frames) - 1:
                raise MotionRenderError("El último keyframe no puede definir una trayectoria.")
            if not isinstance(path, dict) or path.get("type") != "quadratic":
                raise MotionRenderError("path debe ser un objeto con type='quadratic'.")
            control = path.get("control")
            if not isinstance(control, list) or len(control) != 2:
                raise MotionRenderError("path.control debe contener [x, y].")
            clean_frame["path"] = {
                "type": "quadratic",
                "control": [
                    _number(control[0], "path.control.x", -1, 2),
                    _number(control[1], "path.control.y", -1, 2),
                ],
            }
        clean.append(clean_frame)
    if clean[0]["at"] != 0 or clean[-1]["at"] != 1:
        raise MotionRenderError("Los keyframes deben cubrir toda la escena: at=0 y at=1.")
    return clean


def _asset_path(base: Path, relative: str, label: str) -> Path:
    root = base.resolve()
    candidate = (root / relative).resolve()
    if candidate != root and root not in candidate.parents:
        raise MotionRenderError(f"Ruta de {label} fuera de la carpeta del manifiesto.")
    return candidate


def validate_manifest(data: dict, base: Path) -> tuple[int, int, int, list[dict]]:
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise MotionRenderError("Se requiere un manifiesto motion schema_version=1.")
    width = data.get("width", 720)
    height = data.get("height", 1280)
    fps = data.get("fps", 24)
    if not isinstance(width, int) or not isinstance(height, int) or width < 160 or height < 160 or width > 1920 or height > 1920:
        raise MotionRenderError("Resolución no válida (160–1920 px por lado).")
    if not isinstance(fps, int) or not 12 <= fps <= 30:
        raise MotionRenderError("FPS debe estar entre 12 y 30.")
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise MotionRenderError("El manifiesto necesita al menos una escena.")
    total = 0.0
    prepared = []
    rig_image_cache: dict[Path, Image.Image] = {}
    total_rig_image_pixels = 0
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise MotionRenderError(f"Escena {index} no válida.")
        duration = _number(scene.get("duration"), f"scene[{index}].duration", 0.5, 900)
        scene_start = total
        total += duration
        if total > 900:
            raise MotionRenderError("La duración total supera 15 minutos.")
        background = _asset_path(base, str(scene.get("background", "")), "fondo")
        if not background.is_file() or background.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise MotionRenderError(f"Fondo de escena inexistente o no compatible: {background}")
        layers = scene.get("layers", [])
        if not isinstance(layers, list):
            raise MotionRenderError("layers debe ser una lista.")
        clean_layers = []
        for layer in layers:
            if not isinstance(layer, dict):
                raise MotionRenderError("Capa de personaje no válida.")
            rig_data = layer.get("rig")
            if rig_data is not None:
                if "sprite" in layer or layer.get("variants") or layer.get("state_keyframes"):
                    raise MotionRenderError("Una capa rig no puede combinarse con sprite ni variantes clásicas.")
                if not isinstance(rig_data, dict):
                    raise MotionRenderError("rig debe ser un objeto JSON.")
                rig_data = copy.deepcopy(rig_data)
                lip_sync_node = layer.get("lip_sync_node")
                if lip_sync_node is not None:
                    if not isinstance(lip_sync_node, str) or not lip_sync_node.strip():
                        raise MotionRenderError("lip_sync_node debe ser el id de una parte de la boca.")
                    dialogue = scene.get("dialogue", [])
                    if not isinstance(dialogue, list):
                        raise MotionRenderError("dialogue debe ser una lista de intervenciones temporizadas.")
                    for line_index, line in enumerate(dialogue):
                        if not isinstance(line, dict) or not isinstance(line.get("speaker"), str) or not line["speaker"].strip() or not isinstance(line.get("text"), str):
                            raise MotionRenderError(f"dialogue[{line_index}] necesita speaker y text válidos.")
                        _number(line.get("start"), f"dialogue[{line_index}].start", 0, 86400)
                        _number(line.get("end"), f"dialogue[{line_index}].end", 0, 86400)
                        if line["end"] <= line["start"]:
                            raise MotionRenderError(f"dialogue[{line_index}].end debe ser posterior a start.")
                    intervals_by_speaker: dict[str, list[tuple[float, float]]] = {}
                    for line in dialogue:
                        intervals_by_speaker.setdefault(line["speaker"], []).append(
                            (float(line["start"]), float(line["end"]))
                        )
                    for speaker_id, intervals in intervals_by_speaker.items():
                        intervals.sort()
                        if any(current[0] < previous[1] for previous, current in zip(intervals, intervals[1:])):
                            raise MotionRenderError(
                                f"Las intervenciones de {speaker_id} se solapan; no se puede sincronizar una sola boca."
                            )
                    speaker = layer.get("lip_sync_speaker")
                    if not isinstance(speaker, str) or not speaker.strip():
                        raise MotionRenderError(
                            "Una boca con lip_sync_node necesita lip_sync_speaker para no mezclar personajes."
                        )
                    dialogue = [
                        line for line in dialogue
                        if isinstance(line, dict) and line.get("speaker") == speaker
                    ]
                    mouth_nodes = [node for node in rig_data.get("nodes", []) if isinstance(node, dict) and node.get("id") == lip_sync_node]
                    if len(mouth_nodes) != 1:
                        raise MotionRenderError(f"lip_sync_node inexistente o ambiguo: {lip_sync_node}")
                    try:
                        mouth_nodes[0]["state_keyframes"] = build_spanish_viseme_keyframes(
                            dialogue, scene_start=scene_start, scene_duration=duration
                        )
                    except ValueError as exc:
                        raise MotionRenderError(f"No se pudo preparar el lip-sync aproximado: {exc}") from exc
                try:
                    rig = prepare_rig(
                        rig_data, base, image_cache=rig_image_cache,
                        max_total_pixels=(
                            _MAX_TOTAL_MANIFEST_RIG_PIXELS - total_rig_image_pixels
                        ),
                    )
                    total_rig_image_pixels += rig["image_pixels"]
                except RiggingError as exc:
                    raise MotionRenderError(f"Rig 2D no válido: {exc}") from exc
                clean_layers.append({
                    "sprite": None, "rig": rig, "keyframes": _keyframes(layer),
                    "variants": {}, "state_keyframes": [],
                    "parallax": _number(layer.get("parallax", 1), "layer.parallax", 0, 2),
                })
                continue
            sprite = _asset_path(base, str(layer.get("sprite", "")), "sprite")
            if not sprite.is_file() or sprite.suffix.lower() != ".png":
                raise MotionRenderError(f"Sprite PNG inexistente: {sprite}")
            variants_data = layer.get("variants", {})
            if not isinstance(variants_data, dict):
                raise MotionRenderError("variants debe ser un mapa de estados a archivos PNG.")
            variants = {}
            for state, relative_path in variants_data.items():
                if not isinstance(state, str) or not state or not isinstance(relative_path, str):
                    raise MotionRenderError("Cada variante necesita un nombre de estado y una ruta PNG.")
                variant_path = _asset_path(base, relative_path, "variante")
                if not variant_path.is_file() or variant_path.suffix.lower() != ".png":
                    raise MotionRenderError(f"Sprite de variante inexistente: {variant_path}")
                variants[state] = variant_path
            state_frames = layer.get("state_keyframes", [])
            if not isinstance(state_frames, list):
                raise MotionRenderError("state_keyframes debe ser una lista.")
            clean_states = []
            previous_state_at = -1.0
            for state_frame in state_frames:
                if not isinstance(state_frame, dict) or state_frame.get("state") not in variants:
                    raise MotionRenderError("Cada estado facial debe referenciar una variante existente.")
                at = _number(state_frame.get("at"), "state_keyframe.at", 0, 1)
                if at <= previous_state_at:
                    raise MotionRenderError("Los estados faciales deben estar ordenados y no repetirse.")
                previous_state_at = at
                clean_states.append({"at": at, "state": state_frame["state"]})
            if clean_states and (clean_states[0]["at"] != 0 or clean_states[-1]["at"] != 1):
                raise MotionRenderError("Los estados faciales deben cubrir la escena: at=0 y at=1.")
            clean_layers.append({
                "sprite": sprite, "rig": None, "keyframes": _keyframes(layer),
                "variants": variants, "state_keyframes": clean_states,
                "parallax": _number(layer.get("parallax", 1), "layer.parallax", 0, 2),
            })
        animation_duration = _number(
            scene.get("animation_duration", duration),
            f"scene[{index}].animation_duration", 0.5, duration,
        )
        background_parallax = _number(
            scene.get("background_parallax", 1),
            f"scene[{index}].background_parallax", 0, 2,
        )
        try:
            camera = prepare_camera(scene.get("camera"))
        except CameraMotionError as exc:
            raise MotionRenderError(f"Cámara no válida en escena {index}: {exc}") from exc
        try:
            effects = prepare_effects(scene.get("effects"))
        except VisualEffectsError as exc:
            raise MotionRenderError(f"Efectos no válidos en escena {index}: {exc}") from exc
        prepared.append({
            "duration": duration, "animation_duration": animation_duration,
            "background": background, "background_parallax": background_parallax,
            "layers": clean_layers, "camera": camera, "effects": effects,
        })
    return width, height, fps, prepared


def _pose(frames: list[dict], progress: float) -> dict:
    for left, right in zip(frames, frames[1:]):
        if left["at"] <= progress <= right["at"]:
            span = right["at"] - left["at"]
            easing = left.get("easing", "smooth")
            if easing == "spline" and left.get("path") is None:
                pose = sample_spline(frames, progress, ("x", "y", "scale", "rotation"))
            else:
                t = (progress - left["at"]) / span
                t = ease_progress(t, easing)
                pose = {
                    key: left[key] + (right[key] - left[key]) * t
                    for key in ("x", "y", "scale", "rotation")
                }
            path = left.get("path")
            if path is not None:
                control_x, control_y = path["control"]
                inverse = 1.0 - t
                pose["x"] = inverse * inverse * left["x"] + 2 * inverse * t * control_x + t * t * right["x"]
                pose["y"] = inverse * inverse * left["y"] + 2 * inverse * t * control_y + t * t * right["y"]
            return pose
    return frames[-1]


def _cached_image(cache: dict, key: tuple, path: Path, mode: str) -> Image.Image:
    """Load and decode an image once per render, retaining only converted pixels."""
    if key not in cache:
        with Image.open(path) as source:
            cache[key] = source.convert(mode)
    return cache[key]


def compose_frame(
    background_path: Path,
    layers: list[dict],
    progress: float,
    size: tuple[int, int],
    asset_cache: dict | None = None,
    camera: dict | None = None,
    effects: list[dict] | None = None,
    background_parallax: float = 1.0,
) -> Image.Image:
    """Compose one frame, optionally reusing decoded and resized source assets."""
    width, height = size
    cache = asset_cache if asset_cache is not None else {}
    camera_sample = camera_pose(camera, progress, size) if camera is not None else {"x": 0.0, "y": 0.0, "zoom": 1.0, "rotation": 0.0}
    # Sprite assets are authored against an orientation-matched 720x1280
    # portrait or 1280x720 landscape canvas. Using portrait dimensions for
    # landscape output incorrectly shrinks every character to 56.25% at 16:9.
    if width >= height:
        scale_factor = min(width / 1280, height / 720)
    else:
        scale_factor = min(width / 720, height / 1280)

    background_key = ("background", background_path.resolve(), size)
    if background_key not in cache:
        background = _cached_image(
            cache, ("background-source", background_path.resolve()), background_path, "RGB"
        )
        # Fill the output canvas without distorting the source artwork.
        # Center-crop excess edges when the source and output aspect ratios differ.
        cache[background_key] = ImageOps.fit(
            background, size, method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        ).convert("RGBA")
    canvas = cache[background_key].copy()
    background_shift_x = (background_parallax - 1.0) * camera_sample["x"] * width
    background_shift_y = (background_parallax - 1.0) * camera_sample["y"] * height
    if background_shift_x or background_shift_y:
        canvas = canvas.transform(
            size, Image.Transform.AFFINE,
            (1, 0, -background_shift_x, 0, 1, -background_shift_y),
            resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0),
        )
    # Apply the background's differential zoom and roll before the global
    # camera transform at the end of composition. The two transforms combine
    # to an effective camera response of zoom**background_parallax and
    # rotation*background_parallax. At the default factor 1 this is a no-op.
    background_zoom = camera_sample["zoom"] ** (background_parallax - 1.0)
    background_angle = math.radians(
        camera_sample["rotation"] * (background_parallax - 1.0)
    )
    if abs(background_zoom - 1.0) > 1e-9 or abs(background_angle) > 1e-9:
        cosine, sine = math.cos(background_angle), math.sin(background_angle)
        center_x, center_y = width / 2, height / 2
        a, b = cosine / background_zoom, sine / background_zoom
        d, e = -sine / background_zoom, cosine / background_zoom
        c = center_x - (cosine * center_x + sine * center_y) / background_zoom
        f = center_y - (-sine * center_x + cosine * center_y) / background_zoom
        canvas = canvas.transform(
            size, Image.Transform.AFFINE, (a, b, c, d, e, f),
            resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0),
        )

    for layer in layers:
        is_rig = layer.get("rig") is not None
        if is_rig:
            sprite_path = None
            sprite = render_rig_frame(layer["rig"], progress, cache)
            layer_scale_factor = min(
                width / layer["rig"]["width"], height / layer["rig"]["height"]
            )
        else:
            sprite_path = layer["sprite"]
            layer_scale_factor = scale_factor
            if layer.get("state_keyframes"):
                active_state = layer["state_keyframes"][0]["state"]
                for state_frame in layer["state_keyframes"]:
                    if state_frame["at"] > progress:
                        break
                    active_state = state_frame["state"]
                sprite_path = layer["variants"][active_state]
            sprite = _cached_image(
                cache, ("sprite", sprite_path.resolve()), sprite_path, "RGBA"
            )
        pose = _pose(layer["keyframes"], progress)
        parallax = layer.get("parallax", 1.0)
        # Camera zoom and roll are global by default. The depth factor adds a
        # differential response so distant layers move less and foreground
        # layers move more, while parallax=1 remains pixel-identical.
        depth_scale = camera_sample["zoom"] ** (parallax - 1.0)
        target_width = max(1, round(
            sprite.width * pose["scale"] * layer_scale_factor * depth_scale
        ))
        target_height = max(1, round(
            sprite.height * pose["scale"] * layer_scale_factor * depth_scale
        ))
        # Normalize floating-point interpolation noise so an unchanged pose
        # maps to the same cache entry on every frame.
        rotation = round(
            float(pose["rotation"]) - camera_sample["rotation"] * (parallax - 1.0), 6
        )
        if is_rig:
            # A rig is different at nearly every frame. Never retain full-canvas
            # RGBA poses in the sprite cache; cache only small rotated body-part PNGs.
            transformed = sprite
            if (target_width, target_height) != sprite.size:
                transformed = transformed.resize(
                    (target_width, target_height), Image.Resampling.LANCZOS
                )
            if rotation:
                transformed = transformed.rotate(
                    rotation, resample=Image.Resampling.BICUBIC, expand=True
                )
        else:
            transform_key = (
                str(sprite_path.resolve()), target_width, target_height, rotation,
            )
            transform_cache = cache.setdefault("sprite-transforms", {})
            if transform_key not in transform_cache:
                transformed = sprite.resize(
                    (target_width, target_height), Image.Resampling.LANCZOS
                )
                if rotation:
                    transformed = transformed.rotate(
                        rotation, resample=Image.Resampling.BICUBIC, expand=True
                    )
                if len(transform_cache) >= 32:
                    transform_cache.pop(next(iter(transform_cache)))
                transform_cache[transform_key] = transformed
            transformed = transform_cache[transform_key]
        # The final camera transform moves every pixel by -camera offset. Apply
        # the differential offset here so each layer travels at its authored
        # depth while the default factor (1) remains unchanged.
        center_x = round(pose["x"] * width + (parallax - 1.0) * camera_sample["x"] * width)
        center_y = round(pose["y"] * height + (parallax - 1.0) * camera_sample["y"] * height)
        canvas.alpha_composite(
            transformed, (center_x - transformed.width // 2, center_y - transformed.height // 2)
        )
    rendered = canvas.convert("RGB")
    if effects:
        rendered = render_effects(rendered, effects, progress)
    if camera is not None:
        rendered = apply_camera(rendered, camera, progress)
    return rendered

def render_motion_manifest(
    manifest_path: str | Path, output_path: str | Path, *,
    audio_timing_path: str | Path | None = None,
) -> Path:
    """Render a motion manifest to MP4 with the local FFmpeg binary."""
    manifest_path = Path(manifest_path).expanduser().resolve()
    requested_output = Path(output_path).expanduser()
    if requested_output.exists() or requested_output.is_symlink():
        raise MotionRenderError(
            f"El vídeo de salida ya existe; no se sobrescribirá: {requested_output}"
        )
    output_path = requested_output.resolve()
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MotionRenderError(f"No se pudo leer el manifiesto: {exc}") from exc
    if audio_timing_path is not None:
        timing_path = Path(audio_timing_path).expanduser().resolve()
        try:
            timing = json.loads(timing_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MotionRenderError(f"No se pudo leer el timing de audio: {exc}") from exc
        data = apply_audio_timing(data, timing)
    width, height, fps, scenes = validate_manifest(data, manifest_path.parent)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise MotionRenderError("FFmpeg no está instalado. Instálalo localmente para renderizar.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-n", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
        "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", str(output_path),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        assert process.stdin is not None
        # Keep decoded source images and size-specific backgrounds for the full render.
        asset_cache: dict = {}
        for scene in scenes:
            count = max(1, round(scene["duration"] * fps))
            animation_frames = max(1, round(scene["animation_duration"] * fps))
            for index in range(count):
                progress = min(index / max(1, animation_frames - 1), 1.0)
                frame = compose_frame(
                    scene["background"], scene["layers"], progress,
                    (width, height), asset_cache, scene["camera"], scene["effects"],
                    background_parallax=scene["background_parallax"],
                )
                process.stdin.write(frame.tobytes())
        process.stdin.close()
        stderr = process.stderr.read().decode("utf-8", errors="replace") if process.stderr else ""
        code = process.wait()
    except Exception:
        process.kill()
        process.wait()
        raise
    if code != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
        raise MotionRenderError("FFmpeg no pudo crear el vídeo: " + stderr[-1200:])
    return output_path
