"""Deterministic, original procedural soundtrack assets for Purffle episodes.

Uses only the Python standard library. No samples, network access, models or
third-party audio packages are used.
"""
from __future__ import annotations

import math
import random
import wave
from pathlib import Path

SAMPLE_RATE = 24000
DURATION = 45.0


def _write_stereo(path: Path, duration: float, render_sample) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite soundtrack asset: {path}")
    frames = bytearray()
    total = round(SAMPLE_RATE * duration)
    for index in range(total):
        left, right = render_sample(index / SAMPLE_RATE, index)
        left_i = max(-32767, min(32767, round(left * 32767)))
        right_i = max(-32767, min(32767, round(right * 32767)))
        frames.extend((left_i & 255, (left_i >> 8) & 255,
                       right_i & 255, (right_i >> 8) & 255))
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes(frames)
    return path


def _envelope(t: float, duration: float, attack: float, release: float) -> float:
    return min(1.0, t / max(attack, 1e-6), (duration - t) / max(release, 1e-6)).__class__(
        max(0.0, min(1.0, t / max(attack, 1e-6), (duration - t) / max(release, 1e-6)))
    )


def _score_sample(t: float, _index: int) -> tuple[float, float]:
    # Three harmonic chapters: D-minor radio mystery, suspended photo reveal,
    # then a G-minor/A-suspended threshold cadence.
    if t < 15:
        notes = (73.42, 110.00, 146.83, 220.00)
        blend = 0.0
    elif t < 30:
        notes = (58.27, 87.31, 130.81, 174.61)
        blend = 0.35
    else:
        notes = (98.00, 146.83, 196.00, 220.00)
        blend = 0.7
    fade_in = min(1.0, t / 2.8)
    fade_out = min(1.0, (DURATION - t) / 2.0)
    movement = 0.82 + 0.18 * math.sin(2 * math.pi * 0.075 * t)
    pad = 0.0
    for i, frequency in enumerate(notes):
        detune = 1.0 + (0.0015 if i % 2 else -0.001)
        phase = 2 * math.pi * frequency * detune * t
        pad += math.sin(phase + i * 0.31) * (0.32 if i < 2 else 0.19)
    pad *= 0.115 * movement * fade_in * fade_out

    # A restrained, slow ostinato gives forward motion without masking speech.
    pulse_phase = (t % 3.2) / 3.2
    pulse_env = math.exp(-pulse_phase * 5.2)
    pulse_freq = (293.66, 349.23, 440.0)[int(t // 3.2) % 3]
    pulse = math.sin(2 * math.pi * pulse_freq * t) * pulse_env * 0.025
    low = math.sin(2 * math.pi * (36.7 + 1.2 * math.sin(t * 0.19)) * t) * 0.035

    # Small bell-like notes every 7.5 seconds, with a different voicing per act.
    beat = t % 7.5
    bell_env = math.exp(-beat * 1.8) if beat < 1.8 else 0.0
    bell_freq = (587.33, 698.46, 783.99)[int(t // 7.5) % 3]
    bell = (math.sin(2 * math.pi * bell_freq * t)
            + 0.35 * math.sin(2 * math.pi * bell_freq * 2.01 * t)) * bell_env * 0.022

    # Gentle stereo width from phase offsets; no hard panning.
    left = pad + pulse + low + bell
    right = pad * 0.94 + pulse * 0.78 + low * 0.92 + bell * 1.08
    return left, right


def _noise_effect(path: Path, duration: float, seed: int, kind: str) -> Path:
    rng = random.Random(seed)

    def render(t: float, _index: int) -> tuple[float, float]:
        progress = t / duration
        noise = rng.uniform(-1.0, 1.0)
        if kind == "radio":
            env = min(1.0, t / 0.08) * math.exp(-t * 1.15)
            carrier = math.sin(2 * math.pi * (730 + 95 * math.sin(t * 11)) * t)
            sample = (noise * 0.24 + carrier * 0.16) * env
        elif kind == "whoosh":
            env = math.sin(math.pi * progress) ** 1.7
            sweep = math.sin(2 * math.pi * (105 - 62 * progress) * t)
            sample = (noise * 0.12 + sweep * 0.24) * env
        else:
            env = math.exp(-t * 2.5)
            low = math.sin(2 * math.pi * 54 * t)
            sample = (low * 0.34 + noise * 0.06) * env
        return sample, sample * 0.91

    return _write_stereo(path, duration, render)


def _tone_effect(path: Path, duration: float, frequencies: tuple[float, ...]) -> Path:
    def render(t: float, _index: int) -> tuple[float, float]:
        envelope = math.exp(-t * 2.2) * min(1.0, t / 0.015)
        sample = sum(math.sin(2 * math.pi * f * t) / (i + 1)
                     for i, f in enumerate(frequencies))
        sample *= 0.16 * envelope
        return sample, sample * 0.88

    return _write_stereo(path, duration, render)


def generate_e001_soundtrack(output_dir: str | Path) -> dict[str, Path]:
    """Create one 45-second original score and five authored sound effects."""
    root = Path(output_dir).expanduser().resolve()
    if root.exists():
        raise FileExistsError(f"Refusing to reuse existing soundtrack directory: {root}")
    root.mkdir(parents=True)
    assets = {
        "music": _write_stereo(root / "score-e001.wav", DURATION, _score_sample),
        "radio_tuning": _noise_effect(root / "fx-radio-tuning.wav", 2.4, 101, "radio"),
        "radio_lock": _tone_effect(root / "fx-radio-lock.wav", 1.2, (880.0, 1320.0, 1760.0)),
        "photo_reveal": _tone_effect(root / "fx-photo-reveal.wav", 2.0, (659.25, 987.77, 1318.51)),
        "coordinate_pulse": _tone_effect(root / "fx-coordinate-pulse.wav", 1.4, (110.0, 440.0, 880.0)),
        "threshold_whoosh": _noise_effect(root / "fx-threshold-whoosh.wav", 2.6, 303, "whoosh"),
    }
    return assets
