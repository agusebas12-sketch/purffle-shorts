"""Shared deterministic interpolation curves for character and camera motion."""
from __future__ import annotations

import math
from typing import Any

EASING_NAMES = frozenset({"smooth", "linear", "ease_in", "ease_out", "ease_in_out", "hold", "spline"})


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


def sample_spline(frames: list[dict], progress: float, keys: tuple[str, ...]) -> dict[str, float]:
    """Sample C1-continuous cubic Hermite motion across non-uniform keyframe times."""
    t = min(1.0, max(0.0, float(progress)))
    for index, (left, right) in enumerate(zip(frames, frames[1:])):
        if left["at"] <= t <= right["at"]:
            t0, t1 = float(left["at"]), float(right["at"])
            span = t1 - t0
            u = (t - t0) / span
            previous = frames[max(0, index - 1)]
            following = frames[min(len(frames) - 1, index + 2)]
            u2, u3 = u * u, u * u * u
            h00, h10 = 2*u3 - 3*u2 + 1, u3 - 2*u2 + u
            h01, h11 = -2*u3 + 3*u2, u3 - u2
            result = {}
            for key in keys:
                y0, y1 = float(left[key]), float(right[key])
                m0 = ((y1-y0)/span if index == 0 else
                      (y1-float(previous[key]))/(t1-float(previous["at"])))
                m1 = ((y1-y0)/span if index+1 == len(frames)-1 else
                      (float(following[key])-y0)/(float(following["at"])-t0))
                result[key] = h00*y0 + h10*span*m0 + h01*y1 + h11*span*m1
            return result
    return {key: float(frames[-1][key]) for key in keys}
