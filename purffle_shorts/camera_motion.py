"""Deterministic offline camera tracks and impact shake for 2D anime scenes."""
from __future__ import annotations

import math
from typing import Any

from PIL import Image

from .motion_easing import ease_progress, validate_easing


class CameraMotionError(ValueError):
    """Invalid camera track or impact event."""


def _finite(value: Any, label: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CameraMotionError(f"{label} debe ser numérico.")
    result = float(value)
    if not math.isfinite(result) or not low <= result <= high:
        raise CameraMotionError(f"{label} fuera de rango ({low}–{high}).")
    return result


def _camera_easing(value: Any, index: int) -> str:
    try:
        return validate_easing(value)
    except ValueError as exc:
        raise CameraMotionError(f"camera.keyframes[{index}].easing: {exc}") from exc


def prepare_camera(data: Any = None) -> dict:
    """Validate a normalized camera track. Missing camera data means a static shot."""
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise CameraMotionError("camera debe ser un objeto JSON.")
    raw_frames = data.get("keyframes", [
        {"at": 0, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
        {"at": 1, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
    ])
    if not isinstance(raw_frames, list) or len(raw_frames) < 2 or len(raw_frames) > 128:
        raise CameraMotionError("camera.keyframes necesita entre 2 y 128 poses.")
    frames = []
    previous = -1.0
    for index, frame in enumerate(raw_frames):
        if not isinstance(frame, dict):
            raise CameraMotionError(f"camera.keyframes[{index}] no es un objeto.")
        at = _finite(frame.get("at"), f"camera.keyframes[{index}].at", 0, 1)
        if at <= previous:
            raise CameraMotionError("Los keyframes de cámara deben estar ordenados y no repetirse.")
        previous = at
        frames.append({
            "at": at,
            "easing": _camera_easing(frame.get("easing", "smooth"), index),
            "x": _finite(frame.get("x", 0), "camera.x", -0.5, 0.5),
            "y": _finite(frame.get("y", 0), "camera.y", -0.5, 0.5),
            "zoom": _finite(frame.get("zoom", 1), "camera.zoom", 1, 3),
            "rotation": _finite(frame.get("rotation", 0), "camera.rotation", -15, 15),
        })
    if frames[0]["at"] != 0 or frames[-1]["at"] != 1:
        raise CameraMotionError("Los keyframes de cámara deben cubrir at=0 y at=1.")

    raw_events = data.get("shake_events", [])
    if not isinstance(raw_events, list) or len(raw_events) > 64:
        raise CameraMotionError("camera.shake_events debe contener como máximo 64 impactos.")
    events = []
    for index, event in enumerate(raw_events):
        if not isinstance(event, dict):
            raise CameraMotionError(f"camera.shake_events[{index}] no es un objeto.")
        event_at = _finite(event.get("at"), f"shake[{index}].at", 0, 1)
        event_duration = _finite(event.get("duration"), f"shake[{index}].duration", 0.01, 0.5)
        if event_at + event_duration > 1:
            raise CameraMotionError(f"shake[{index}] termina fuera de la escena.")
        events.append({
            "at": event_at,
            "duration": event_duration,
            "amplitude": _finite(event.get("amplitude"), f"shake[{index}].amplitude", 0, 40),
            "frequency": _finite(event.get("frequency", 12), f"shake[{index}].frequency", 1, 30),
        })
    return {"keyframes": frames, "shake_events": events}


def camera_pose(camera: dict, progress: float, size: tuple[int, int]) -> dict[str, float]:
    """Sample a camera track and add deterministic, smoothly decaying impact shake."""
    progress = _finite(progress, "progress", 0, 1)
    width, height = size
    frames = camera["keyframes"]
    pose = {key: frames[-1][key] for key in ("x", "y", "zoom", "rotation")}
    for left, right in zip(frames, frames[1:]):
        if left["at"] <= progress <= right["at"]:
            t = (progress - left["at"]) / (right["at"] - left["at"])
            t = ease_progress(t, left.get("easing", "smooth"))
            pose = {
                key: left[key] + (right[key] - left[key]) * t
                for key in ("x", "y", "zoom", "rotation")
            }
            break
    shake_x = shake_y = 0.0
    for event in camera["shake_events"]:
        local = (progress - event["at"]) / event["duration"]
        if 0 < local < 1 and event["amplitude"]:
            envelope = math.sin(math.pi * local) ** 2
            phase = 2 * math.pi * event["frequency"] * local
            shake_x += event["amplitude"] * envelope * math.sin(phase)
            shake_y += event["amplitude"] * 0.65 * envelope * math.cos(phase * 0.91)
    pose["x"] += shake_x / max(1, width)
    pose["y"] += shake_y / max(1, height)
    return pose


def apply_camera(
    frame: Image.Image, camera: dict, progress: float,
) -> Image.Image:
    """Apply pan, zoom, rotation and impact shake using one inverse affine transform."""
    pose = camera_pose(camera, progress, frame.size)
    zoom = pose["zoom"]
    angle = math.radians(pose["rotation"])
    cosine, sine = math.cos(angle), math.sin(angle)
    width, height = frame.size
    center_x, center_y = width / 2, height / 2
    offset_x, offset_y = pose["x"] * width, pose["y"] * height
    a, b = cosine / zoom, sine / zoom
    d, e = -sine / zoom, cosine / zoom
    c = center_x - (cosine * (center_x + offset_x) + sine * (center_y + offset_y)) / zoom
    f = center_y - (-sine * (center_x + offset_x) + cosine * (center_y + offset_y)) / zoom
    if (
        abs(a - 1) < 1e-9 and abs(b) < 1e-9 and abs(c) < 1e-9
        and abs(d) < 1e-9 and abs(e - 1) < 1e-9 and abs(f) < 1e-9
    ):
        return frame
    return frame.transform(
        frame.size, Image.Transform.AFFINE, (a, b, c, d, e, f),
        resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0),
    )
