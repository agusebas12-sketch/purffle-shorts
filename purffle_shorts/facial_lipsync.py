"""Offline Spanish dialogue-to-viseme timing for the native Godot face controller.

This is a deterministic grapheme-to-viseme approximation. It does not claim phoneme
recognition: callers may provide measured word timestamps to improve alignment.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

_TOKEN_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+|[,;:.!?…]")
_VOWELS = {"a": "A", "á": "A", "e": "E", "é": "E", "i": "I", "í": "I",
           "o": "O", "ó": "O", "u": "U", "ú": "U", "ü": "U"}


class FacialLipSyncError(ValueError):
    """Invalid transcript or word-level timing for facial animation."""


def _word_visemes(word: str) -> list[tuple[str, float]]:
    """Map Spanish spelling to broad visible mouth shapes and relative durations."""
    source = unicodedata.normalize("NFC", word.lower())
    result: list[tuple[str, float]] = []
    i = 0
    while i < len(source):
        pair = source[i:i + 2]
        if pair in {"ch", "rr", "ll"}:
            result.append(({"ch": "CH", "rr": "R", "ll": "L"}[pair], 0.85))
            i += 2
            continue
        char = source[i]
        if char == "h":
            i += 1
            continue
        if char == "u" and i > 0 and source[i - 1] == "q":
            i += 1
            continue
        if char == "u" and i > 0 and source[i - 1] == "g" and i + 1 < len(source) and source[i + 1] in "eiéí":
            i += 1
            continue
        if char in _VOWELS:
            result.append((_VOWELS[char], 1.35))
        elif char in "mbp":
            result.append(("M", 0.72))
        elif char in "fv":
            result.append(("F", 0.82))
        elif char == "l":
            result.append(("L", 0.82))
        elif char in "szx" or (char == "c" and i + 1 < len(source) and source[i + 1] in "eiéí"):
            result.append(("S", 0.78))
        elif char in "r":
            result.append(("R", 0.82))
        elif char in "ñn":
            result.append(("N", 0.78))
        elif char in "c k q g j y d t":
            result.append(("N", 0.72))
        else:
            result.append(("N", 0.72))
        i += 1
    return result


def probe_audio_duration(audio_path: str | Path, *, ffprobe: str | None = None) -> float:
    """Read the real audio duration locally with FFprobe."""
    path = Path(audio_path).expanduser().resolve()
    if not path.is_file():
        raise FacialLipSyncError(f"No existe el audio para sincronizar: {path}")
    binary = ffprobe or shutil.which("ffprobe")
    if not binary:
        raise FacialLipSyncError("FFprobe es necesario para medir la duración del audio local.")
    result = subprocess.run(
        [binary, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    try:
        duration = float(result.stdout.strip())
    except (TypeError, ValueError) as exc:
        raise FacialLipSyncError("FFprobe no pudo medir la duración del audio.") from exc
    if result.returncode or not 0.1 <= duration <= 900:
        raise FacialLipSyncError("La duración del audio está fuera del rango permitido o FFprobe falló.")
    return duration


def _validate_word_timings(word_timings: list[dict[str, Any]], duration: float) -> list[dict[str, Any]]:
    if not isinstance(word_timings, list) or len(word_timings) > 20_000:
        raise FacialLipSyncError("word_timings debe ser una lista de hasta 20000 palabras.")
    cleaned = []
    previous_end = 0.0
    for index, item in enumerate(word_timings):
        if not isinstance(item, dict) or not isinstance(item.get("word"), str) or not item["word"].strip():
            raise FacialLipSyncError(f"word_timings[{index}] necesita word.")
        try:
            start, end = float(item["start"]), float(item["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise FacialLipSyncError(f"word_timings[{index}] necesita start/end numéricos.") from exc
        if not (0 <= start < end <= duration + 0.001) or start < previous_end - 0.001:
            raise FacialLipSyncError("Los tiempos de palabra deben estar ordenados y dentro del audio, sin solaparse.")
        cleaned.append({"word": item["word"], "start": start, "end": min(end, duration)})
        previous_end = end
    return cleaned


def build_spanish_viseme_timeline(
    text: str,
    duration: float,
    *,
    word_timings: list[dict[str, Any]] | None = None,
    weight: float = 0.88,
) -> list[dict[str, Any]]:
    """Build time-coded visemes from Spanish text and an audio duration.

    With word_timings, each word is fitted to its measured interval. Without them,
    word intervals are estimated across the speech duration with punctuation pauses.
    """
    if not isinstance(text, str) or not text.strip() or len(text) > 20_000:
        raise FacialLipSyncError("El texto del diálogo debe contener entre 1 y 20000 caracteres.")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0.1 <= float(duration) <= 900:
        raise FacialLipSyncError("La duración del audio debe estar entre 0,1 y 900 segundos.")
    if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 0 < float(weight) <= 1:
        raise FacialLipSyncError("El peso facial debe estar entre 0 y 1.")
    duration = float(duration)
    tokens = _TOKEN_RE.findall(text)
    words = [token for token in tokens if token[0].isalpha()]
    punctuation_count = sum(1 for token in tokens if not token[0].isalpha())
    if not words:
        raise FacialLipSyncError("El texto no contiene palabras pronunciables.")

    measured = _validate_word_timings(word_timings, duration) if word_timings is not None else []
    if measured:
        if len(measured) != len(words):
            raise FacialLipSyncError("La cantidad de word_timings debe coincidir con las palabras del texto.")
        for expected, actual in zip(words, measured, strict=True):
            if expected.casefold() != actual["word"].strip().casefold():
                raise FacialLipSyncError(f"Desajuste de transcripción: se esperaba {expected!r}, llegó {actual['word']!r}.")

    # Keep a little head/tail room for natural rests when no measured alignment exists.
    speech_start = min(0.08, duration * 0.03)
    speech_end = max(speech_start + 0.04, duration - min(0.12, duration * 0.04))
    available = speech_end - speech_start
    phonetics = [_word_visemes(word) for word in words]
    if any(not items for items in phonetics):
        raise FacialLipSyncError("No se pudieron derivar visemas de una palabra.")

    if measured:
        intervals = [(item["start"], item["end"]) for item in measured]
    else:
        pause_budget = min(available * 0.16, punctuation_count * 0.10)
        speaking_budget = max(0.05, available - pause_budget)
        totals = [sum(weighting for _, weighting in items) for items in phonetics]
        total = sum(totals)
        pauses = []
        word_positions = [index for index, token in enumerate(tokens) if token[0].isalpha()]
        for left, right in zip(word_positions, word_positions[1:]):
            between = tokens[left + 1:right]
            pause = 0.0
            if any(token in {",", ";", ":"} for token in between):
                pause = 0.045
            if any(token in {".", "!", "?", "…"} for token in between):
                pause = 0.095
            pauses.append(pause)
        pause_scale = min(1.0, available * 0.16 / max(sum(pauses), 0.001))
        pauses = [pause * pause_scale for pause in pauses]
        speaking_budget = max(0.05, available - sum(pauses))
        totals = [sum(weighting for _, weighting in items) for items in phonetics]
        total = sum(totals)
        cursor = speech_start
        intervals = []
        for index, amount in enumerate(totals):
            span = speaking_budget * amount / total
            intervals.append((cursor, cursor + span))
            cursor += span
            if index < len(words) - 1:
                cursor += pauses[index]

    cues: list[dict[str, Any]] = []
    for items, (word_start, word_end) in zip(phonetics, intervals, strict=True):
        total = sum(amount for _, amount in items)
        cursor = word_start
        for index, (viseme, amount) in enumerate(items):
            end = word_end if index == len(items) - 1 else cursor + (word_end - word_start) * amount / total
            if end - cursor >= 0.018:
                cue = {"start": round(cursor, 4), "end": round(end, 4), "viseme": viseme, "weight": float(weight)}
                if cues and cues[-1]["viseme"] == viseme and abs(cues[-1]["end"] - cue["start"]) < 0.002:
                    cues[-1]["end"] = cue["end"]
                else:
                    cues.append(cue)
            cursor = end
    return cues
