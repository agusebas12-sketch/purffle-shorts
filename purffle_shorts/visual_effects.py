"""Deterministic, bounded particle and atmosphere effects for offline 2D scenes."""

from __future__ import annotations

import math
import random
import re
from typing import Any

from PIL import Image, ImageDraw


class VisualEffectsError(ValueError):
    """Invalid or excessive scene visual-effects configuration."""

_PALETTES = {
    "rain": "#9BC9E8", "snow": "#F4FAFF", "smoke": "#A9A9B2",
    "dust": "#C9A77A", "fire": "#FF8A32", "water": "#65C9F2",
    "electricity": "#9CEBFF", "magic": "#C59BFF", "energy": "#76F0D0",
    "explosion": "#FFB347", "speed_lines": "#FFFFFF", "impact": "#FFE6A3",
    "flash": "#FFFFFF",
}
_TYPES = frozenset(_PALETTES)
_MAX_EFFECTS = 16
_MAX_PARTICLES_PER_EFFECT = 256
_MAX_TOTAL_PARTICLES = 512

def _number(value: Any, label: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise VisualEffectsError(f"{label} debe ser numérico.")
    result = float(value)
    if not math.isfinite(result) or not low <= result <= high:
        raise VisualEffectsError(f"{label} fuera de rango ({low}–{high}).")
    return result

def prepare_effects(data: Any = None) -> list[dict]:
    """Validate scene effects and normalize safe defaults before frame rendering."""
    if data is None:
        data = []
    if not isinstance(data, list) or len(data) > _MAX_EFFECTS:
        raise VisualEffectsError(f"effects debe ser una lista de hasta {_MAX_EFFECTS} efectos.")
    prepared = []
    total_particles = 0
    for index, raw in enumerate(data):
        label = f"effects[{index}]"
        if not isinstance(raw, dict):
            raise VisualEffectsError(f"{label} debe ser un objeto.")
        kind = raw.get("type")
        if not isinstance(kind, str) or kind not in _TYPES:
            raise VisualEffectsError(f"{label}.type no es un efecto compatible.")
        at = _number(raw.get("at", 0), f"{label}.at", 0, 1)
        duration = _number(raw.get("duration", 1), f"{label}.duration", 0.01, 1)
        if at + duration > 1.0000001:
            raise VisualEffectsError(f"{label} termina fuera de la escena.")
        count = raw.get("count", 1 if kind == "flash" else 32)
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= _MAX_PARTICLES_PER_EFFECT:
            raise VisualEffectsError(f"{label}.count debe estar entre 1 y {_MAX_PARTICLES_PER_EFFECT}.")
        total_particles += count
        if total_particles > _MAX_TOTAL_PARTICLES:
            raise VisualEffectsError(f"La escena supera el límite de {_MAX_TOTAL_PARTICLES} partículas.")
        seed = raw.get("seed", 0)
        if isinstance(seed, bool) or not isinstance(seed, int) or not -(2**31) <= seed < 2**31:
            raise VisualEffectsError(f"{label}.seed debe ser un entero de 32 bits.")
        region = raw.get("region", {})
        if not isinstance(region, dict):
            raise VisualEffectsError(f"{label}.region debe ser un objeto.")
        x = _number(region.get("x", 0), f"{label}.region.x", 0, 1)
        y = _number(region.get("y", 0), f"{label}.region.y", 0, 1)
        rw = _number(region.get("width", 1), f"{label}.region.width", 0.01, 1)
        rh = _number(region.get("height", 1), f"{label}.region.height", 0.01, 1)
        if x + rw > 1.0000001 or y + rh > 1.0000001:
            raise VisualEffectsError(f"{label}.region queda fuera del lienzo.")
        color = raw.get("color", _PALETTES[kind])
        if not isinstance(color, str) or re.fullmatch(r"#[0-9a-fA-F]{6}", color) is None:
            raise VisualEffectsError(f"{label}.color debe ser un color hexadecimal #RRGGBB.")
        prepared.append({
            "type": kind, "at": at, "duration": duration, "count": count,
            "seed": seed, "opacity": _number(raw.get("opacity", 0.72), f"{label}.opacity", 0, 1),
            "size": _number(raw.get("size", 3), f"{label}.size", 1, 64),
            "speed": _number(raw.get("speed", 1), f"{label}.speed", 0, 3),
            "direction": _number(raw.get("direction", 0), f"{label}.direction", -180, 180),
            "color": color,
            "region": {"x": x, "y": y, "width": rw, "height": rh},
        })
    return prepared

def render_effects(frame: Image.Image, effects: list[dict], progress: float) -> Image.Image:
    """Composite reproducible particles at normalized scene time onto an RGB/RGBA frame."""
    if not effects:
        return frame
    width, height = frame.size
    overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")
    for effect in effects:
        local = (progress - effect["at"]) / effect["duration"]
        if not 0 <= local <= 1 or effect["opacity"] <= 0:
            continue
        envelope = min(1.0, local * 8 + 0.05, (1 - local) * 8 + 0.05)
        alpha = round(255 * effect["opacity"] * envelope)
        red, green, blue = tuple(bytes.fromhex(effect["color"][1:]))
        color = (red, green, blue, alpha)
        region = effect["region"]
        left, top = region["x"] * width, region["y"] * height
        rw, rh = region["width"] * width, region["height"] * height
        kind = effect["type"]
        if kind == "flash":
            draw.rectangle((left, top, left + rw, top + rh), fill=color)
            continue
        rng = random.Random(effect["seed"])
        direction = math.radians(effect["direction"])
        for _ in range(effect["count"]):
            px, py = rng.random(), rng.random()
            phase = rng.random() * math.tau
            base_x, base_y = left + px * rw, top + py * rh
            size = effect["size"] * (0.55 + rng.random() * 0.9)
            speed = effect["speed"]
            if kind in {"rain", "snow", "water"}:
                x = left + ((px + math.sin(phase + local * 4) * local * 0.08) % 1) * rw
                y = top + ((py + local * speed * (1.0 if kind == "rain" else 0.42)) % 1) * rh
                if kind == "snow":
                    radius = max(1, round(size))
                    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)
                else:
                    length = size * (4 if kind == "rain" else 2)
                    dx, dy = math.sin(direction) * length, math.cos(direction) * length
                    draw.line((x, y, x-dx, y+dy), fill=color, width=max(1, round(size / 2)))
            elif kind in {"smoke", "dust", "fire", "explosion"}:
                x = base_x + math.sin(phase + local * 5) * local * rw * 0.12
                y = base_y - local * speed * rh * (0.55 if kind == "smoke" else 0.35)
                radius = size * (0.7 + local * (1.8 if kind in {"smoke", "explosion"} else 0.8))
                particle = (red, green, blue, round(alpha * (1 - local * 0.55)))
                draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=particle)
            else:
                center_x, center_y = left + rw / 2, top + rh / 2
                angle = phase + direction + (local - 0.5) * (0.8 if kind == "speed_lines" else 0)
                distance = local * math.hypot(rw, rh) * 0.42 * speed + rng.random() * size
                x, y = center_x + math.cos(angle) * distance, center_y + math.sin(angle) * distance
                length = size * (3.5 if kind in {"speed_lines", "electricity"} else 2.2)
                draw.line((x, y, x + math.cos(angle)*length, y + math.sin(angle)*length),
                          fill=color, width=max(1, round(size / 2)))
    return Image.alpha_composite(frame.convert("RGBA"), overlay).convert(frame.mode)
