"""Reusable deterministic character actions and approximate Spanish viseme cues.

Viseme timing is estimated from text within supplied dialogue intervals. It is
not phoneme-level forced alignment; callers should replace it with measured
phoneme timestamps when those become available.
"""
from __future__ import annotations

import math
from typing import Any


class AnimationActionError(ValueError):
    """Invalid reusable action or dialogue timing."""


def _number(value: Any, label: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AnimationActionError(f"{label} debe ser numérico.")
    result = float(value)
    if not math.isfinite(result) or not low <= result <= high:
        raise AnimationActionError(f"{label} fuera de rango ({low}–{high}).")
    return result


def build_action_keyframes(
    name: str, *, cycles: int = 1, amplitude: float = 1.0
) -> list[dict[str, float]]:
    """Build normalized transform keyframes for a reusable body action."""
    if isinstance(cycles, bool) or not isinstance(cycles, int) or not 1 <= cycles <= 20:
        raise AnimationActionError("cycles debe ser un entero entre 1 y 20.")
    amplitude = _number(amplitude, "amplitude", -2.0, 2.0)
    if abs(amplitude) < 0.05:
        raise AnimationActionError("abs(amplitude) debe ser al menos 0.05.")
    # Each pose is (progress, rotation_degrees, local_x, local_y). Assign
    # tracks to suitable rig parts to compose a full-body performance.
    patterns = {
        "breathing": [(0, 0, 0, 0), (0.25, 0, 0, -1.2), (0.5, 0, 0, -2.0), (0.75, 0, 0, -1.2), (1, 0, 0, 0)],
        "head_nod": [(0, 0, 0, 0), (0.28, 8, 0, 0), (0.55, -3, 0, 0), (0.78, 2, 0, 0), (1, 0, 0, 0)],
        "look_left": [(0, 0, 0, 0), (0.3, -18, 0, 0), (0.72, -18, 0, 0), (1, 0, 0, 0)],
        "look_right": [(0, 0, 0, 0), (0.3, 18, 0, 0), (0.72, 18, 0, 0), (1, 0, 0, 0)],
        "wave": [(0, -18, 0, 0), (0.2, 42, 0, 0), (0.4, -28, 0, 0), (0.6, 42, 0, 0), (0.8, -28, 0, 0), (1, -18, 0, 0)],
        "idle_sway": [(0, -1.5, 0, 0), (0.25, 0, 0, 0), (0.5, 1.5, 0, 0), (0.75, 0, 0, 0), (1, -1.5, 0, 0)],
        # Restrained everyday performances for dialogue-led human scenes.
        "natural_idle": [(0, 0, 0, 0), (0.25, 0.2, 0.1, -0.15), (0.5, -0.15, -0.08, 0.05), (0.75, 0.1, 0.06, 0.12), (1, 0, 0, 0)],
        "natural_breathing": [(0, 0, 0, 0), (0.25, 0, 0, -0.35), (0.5, 0, 0, -0.6), (0.75, 0, 0, -0.35), (1, 0, 0, 0)],
        "natural_conversation": [(0, 0, 0, 0), (0.3, 0.8, 0.1, -0.08), (0.6, 1.4, 0.2, -0.12), (0.85, 0.4, 0.05, 0), (1, 0, 0, 0)],
        "natural_walk": [(0, -4, 0, 0.3), (0.25, 4, 0, -0.3), (0.5, -4, 0, 0.3), (0.75, 4, 0, -0.3), (1, -4, 0, 0.3)],
        "natural_turn": [(0, 0, 0, 0), (0.3, -1.5, 0.08, 0), (0.7, 2.5, 0.12, 0), (1, 0, 0, 0)],
        "natural_reach": [(0, 0, 0, 0), (0.35, -2.5, 0.35, -0.3), (0.75, -2.5, 0.35, -0.3), (1, 0, 0, 0)],
        "walk": [(0, -18, 0, 0), (0.25, 18, 0, 0), (0.5, -18, 0, 0), (0.75, 18, 0, 0), (1, -18, 0, 0)],
        "run": [(0, -32, 0, 0), (0.25, 32, 0, 0), (0.5, -32, 0, 0), (0.75, 32, 0, 0), (1, -32, 0, 0)],
        "gesture": [(0, -8, 0, 0), (0.25, 18, 0, 0), (0.55, 35, 0, 0), (0.8, 12, 0, 0), (1, -8, 0, 0)],
        "crouch": [(0, 0, 0, 0), (0.25, 0, 0, 5), (0.65, 0, 0, 5), (1, 0, 0, 0)],
        "jump": [(0, 0, 0, 0), (0.18, 0, 0, 4), (0.48, 0, 0, -18), (0.72, 0, 0, -12), (1, 0, 0, 0)],
        "land": [(0, 0, 0, -12), (0.28, 0, 0, 0), (0.42, 0, 0, 5), (0.68, 0, 0, 2), (1, 0, 0, 0)],
        "recoil": [(0, 0, 0, 0), (0.16, -8, -5, 2), (0.42, 5, 3, 0), (0.7, 1, 1, 0), (1, 0, 0, 0)],
        "flinch": [(0, 0, 0, 0), (0.12, -12, -2, -2), (0.3, 8, 1, 0), (0.58, -3, 0, 0), (1, 0, 0, 0)],
        "reach": [(0, 0, 0, 0), (0.28, -12, 2, -2), (0.72, -12, 2, -2), (1, 0, 0, 0)],
        "point": [(0, -8, 0, 0), (0.3, 24, 0, -1), (0.78, 24, 0, -1), (1, -8, 0, 0)],
        "shrug": [(0, 0, 0, 0), (0.28, -14, 0, -2), (0.68, -14, 0, -2), (1, 0, 0, 0)],
        "turn": [(0, 0, 0, 0), (0.25, -12, 0, 0), (0.58, 24, 0, 0), (0.82, 8, 0, 0), (1, 0, 0, 0)],
        "stumble": [(0, 0, 0, 0), (0.18, -18, -4, 2), (0.38, 15, 5, 0), (0.62, -10, -2, 1), (1, 0, 0, 0)],
        "fall": [(0, 0, 0, 0), (0.2, -8, -1, 1), (0.72, 58, 2, 16), (1, 58, 2, 16)],
        "cheer": [(0, -5, 0, 0), (0.2, 8, 0, -3), (0.48, -5, 0, -5), (0.72, 8, 0, -3), (1, -5, 0, 0)],
    }
    if name not in patterns:
        raise AnimationActionError(f"Acción desconocida: {name}")
    pattern = patterns[name]
    result = []
    for cycle in range(cycles):
        for index, (local_at, rotation, x, y) in enumerate(pattern):
            if cycle and index == 0:
                continue
            result.append({
                "at": (cycle + local_at) / cycles,
                "rotation": rotation * amplitude,
                "x": x * amplitude,
                "y": y * amplitude,
            })
    result[0]["at"] = 0.0
    result[-1]["at"] = 1.0
    return result


def build_blink_keyframes(
    blink_at: list[float], *, closed_duration: float = 0.045
) -> list[dict[str, Any]]:
    """Create eye-state changes at normalized scene positions."""
    closed_duration = _number(closed_duration, "closed_duration", 0.005, 0.2)
    if not isinstance(blink_at, list):
        raise AnimationActionError("blink_at debe ser una lista.")
    moments = sorted(_number(item, "blink_at", 0, 1) for item in blink_at)
    if len(set(moments)) != len(moments):
        raise AnimationActionError("Los parpadeos no pueden repetirse en el mismo instante.")
    frames = [{"at": 0.0, "state": "open"}]
    for moment in moments:
        if moment <= 0 or moment + closed_duration >= 1:
            raise AnimationActionError("Cada parpadeo debe quedar dentro de la escena.")
        if frames[-1]["at"] >= moment:
            raise AnimationActionError("Los parpadeos se solapan.")
        frames.append({"at": moment, "state": "closed"})
        frames.append({"at": moment + closed_duration, "state": "open"})
    if frames[-1]["at"] < 1:
        frames.append({"at": 1.0, "state": "open"})
    return frames


_VOWELS = {
    "a": "open", "á": "open",
    "e": "wide", "é": "wide", "i": "wide", "í": "wide", "y": "wide",
    "o": "round", "ó": "round", "u": "round", "ú": "round", "ü": "round",
}
_CLOSED = set("bmp")
_TEETH = set("fv")


def _grapheme_visemes(text: str) -> list[tuple[str, float]]:
    """Approximate viseme sequence from Spanish spelling, weighted by duration."""
    sequence: list[tuple[str, float]] = []
    for char in text.lower():
        if char in _VOWELS:
            state, weight = _VOWELS[char], 1.0
        elif char in _CLOSED:
            state, weight = "closed", 0.55
        elif char in _TEETH:
            state, weight = "teeth", 0.6
        elif char.isalpha() or char in "ñ":
            state, weight = "open", 0.45
        elif char.isspace():
            state, weight = "closed", 0.3
        else:
            continue
        if sequence and sequence[-1][0] == state:
            previous, old_weight = sequence[-1]
            sequence[-1] = (previous, old_weight + weight)
        else:
            sequence.append((state, weight))
    return sequence or [("closed", 1.0)]


def build_spanish_viseme_keyframes(
    dialogue_lines: list[dict[str, Any]],
    *,
    scene_start: float,
    scene_duration: float,
) -> list[dict[str, Any]]:
    """Map line-level audio timings to approximate mouth states for one scene.

    Each line must contain text, start, and end in absolute seconds. Times are
    clipped to the scene. The result always covers normalized progress 0..1.
    """
    scene_start = _number(scene_start, "scene_start", 0, 86400)
    scene_duration = _number(scene_duration, "scene_duration", 0.05, 900)
    if not isinstance(dialogue_lines, list):
        raise AnimationActionError("dialogue_lines debe ser una lista.")
    if len(dialogue_lines) > 500:
        raise AnimationActionError("Una escena no puede contener más de 500 intervenciones.")
    scene_end = scene_start + scene_duration
    cues: list[tuple[float, str]] = [(0.0, "closed"), (1.0, "closed")]
    for index, line in enumerate(dialogue_lines):
        if not isinstance(line, dict) or not isinstance(line.get("text"), str):
            raise AnimationActionError(f"Diálogo {index} necesita texto.")
        if len(line["text"]) > 2000:
            raise AnimationActionError(f"Diálogo {index}: el texto supera 2000 caracteres.")
        start = _number(line.get("start"), f"dialogue[{index}].start", 0, 86400)
        end = _number(line.get("end"), f"dialogue[{index}].end", 0, 86400)
        if end <= start:
            raise AnimationActionError(f"Diálogo {index}: end debe ser posterior a start.")
        clipped_start, clipped_end = max(start, scene_start), min(end, scene_end)
        if clipped_end <= clipped_start:
            continue
        sequence = _grapheme_visemes(line["text"])
        total_weight = sum(weight for _, weight in sequence)
        cursor = clipped_start
        span = clipped_end - clipped_start
        for state, weight in sequence:
            cues.append(((cursor - scene_start) / scene_duration, state))
            cursor += span * weight / total_weight
            cues.append(((min(cursor, clipped_end) - scene_start) / scene_duration, "closed"))
    # Sort and collapse duplicate timestamps deterministically; the last state wins.
    collapsed: dict[float, str] = {}
    for at, state in sorted(cues, key=lambda item: item[0]):
        collapsed[round(min(1.0, max(0.0, at)), 6)] = state
    frames = [{"at": at, "state": state} for at, state in sorted(collapsed.items())]
    if frames[0]["at"] != 0:
        frames.insert(0, {"at": 0.0, "state": "closed"})
    if frames[-1]["at"] != 1:
        frames.append({"at": 1.0, "state": "closed"})
    if len(frames) == 1:
        frames.append({"at": 1.0, "state": "closed"})
    return frames



def build_facial_expression_tracks(
    beats: list[dict[str, Any]],
    *,
    neutral_states: dict[str, str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Build synchronized, per-part facial state timelines from expression beats.

    Each beat is {"at": 0.4, "states": {"eyes": "wide", "brows": "raised"}}.
    Channel names map directly to rig node IDs; state names map to that node's
    authored PNG variants. Channels not mentioned in a beat keep their state.
    The returned tracks always cover normalized progress 0..1 and hold the last
    authored expression through the end of the scene.
    """
    if not isinstance(beats, list) or not 1 <= len(beats) <= 100:
        raise AnimationActionError("beats debe contener entre 1 y 100 momentos.")
    if neutral_states is None:
        neutral_states = {}
    if not isinstance(neutral_states, dict):
        raise AnimationActionError("neutral_states debe ser un mapa de partes a estados.")
    current: dict[str, str] = {}
    for channel, state in neutral_states.items():
        if (
            not isinstance(channel, str) or not channel.strip() or len(channel) > 64
            or not isinstance(state, str) or not state.strip() or len(state) > 64
        ):
            raise AnimationActionError("Cada estado neutral necesita parte y estado válidos.")
        current[channel] = state

    normalized_beats: list[tuple[float, dict[str, str]]] = []
    previous_at = -1.0
    for index, beat in enumerate(beats):
        if not isinstance(beat, dict) or not isinstance(beat.get("states"), dict):
            raise AnimationActionError(f"beats[{index}] necesita un mapa states.")
        at = _number(beat.get("at"), f"beats[{index}].at", 0, 1)
        if at <= previous_at:
            raise AnimationActionError("Los momentos de expresión deben estar ordenados y no repetirse.")
        previous_at = at
        states = beat["states"]
        if not 1 <= len(states) <= 16:
            raise AnimationActionError(f"beats[{index}].states debe incluir entre 1 y 16 partes.")
        clean: dict[str, str] = {}
        for channel, state in states.items():
            if (
                not isinstance(channel, str) or not channel.strip() or len(channel) > 64
                or not isinstance(state, str) or not state.strip() or len(state) > 64
            ):
                raise AnimationActionError(f"Parte o estado no válido en beats[{index}].")
            clean[channel] = state
            current.setdefault(channel, "neutral")
        normalized_beats.append((at, clean))

    tracks = {
        channel: [{"at": 0.0, "state": state}]
        for channel, state in current.items()
    }
    for at, states in normalized_beats:
        for channel, state in states.items():
            track = tracks[channel]
            if track[-1]["at"] == at:
                track[-1]["state"] = state
            elif track[-1]["state"] != state:
                track.append({"at": at, "state": state})
    for track in tracks.values():
        if track[-1]["at"] < 1.0:
            track.append({"at": 1.0, "state": track[-1]["state"]})
    return tracks
