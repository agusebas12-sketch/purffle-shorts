"""Shared deterministic interpolation curves for character and camera motion."""
from __future__ import annotations

import math
from typing import Any

EASING_NAMES = frozenset({"smooth", "linear", "ease_in", "ease_out", "ease_in_out", "hold"})


def validate_easing(value: Any) -> str:
    """Return a supported easing name or raise ValueError for malformed input."""
    if not isinstance(value, str) or value not in EASING_NAMES:
        choices = ", ".join(sorted(EASING_NAMES))
        raise ValueError(f"debe ser una de estas curvas: {choices}.")
    return value


def ease_progress(progress: float, easing: str = "smooth") -> float:
    """Map normalized segment progress through a deterministic easing curve."""
    easing = validate_easing(easing)
    t = min(1.0, max(0.0, float(progress)))
    if easing == "linear":
        return t
    if easing == "ease_in":
        return t * t
    if easing == "ease_out":
        return 1.0 - (1.0 - t) ** 2
    if easing == "ease_in_out":
        return 0.5 - 0.5 * math.cos(math.pi * t)
    if easing == "hold":
        return 1.0 if t >= 1.0 else 0.0
    return t * t * (3.0 - 2.0 * t)
