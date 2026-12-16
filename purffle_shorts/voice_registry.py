"""Persistent, series-wide character voice identities.

The registry is deliberately separate from episode audio plans so voice identity
survives new episodes and can be remapped when a TTS engine changes.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class VoiceRegistryError(ValueError):
    """Invalid or unsupported series voice registry."""


def validate_voice_registry(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise VoiceRegistryError("voice-registry.json requiere schema_version=1.")
    characters = data.get("characters")
    if not isinstance(characters, dict) or not characters:
        raise VoiceRegistryError("El registro necesita characters como mapa de identidades.")
    clean: dict[str, Any] = {}
    for character_id, row in characters.items():
        if not isinstance(character_id, str) or not character_id.strip() or not isinstance(row, dict):
            raise VoiceRegistryError("Identidad de personaje no válida.")
        voice_id = row.get("voice_id")
        engine = row.get("engine", "edge_tts")
        if not isinstance(voice_id, str) or not voice_id.strip() or len(voice_id) > 160:
            raise VoiceRegistryError(f"voice_id no válido para {character_id}.")
        if not isinstance(engine, str) or not engine.strip() or len(engine) > 80:
            raise VoiceRegistryError(f"Motor de voz no válido para {character_id}.")
        locale = row.get("locale", "es-MX")
        if not isinstance(locale, str) or not locale.strip() or len(locale) > 32:
            raise VoiceRegistryError(f"Locale no válido para {character_id}.")
        reference_audio = row.get("reference_audio")
        if reference_audio is not None and (
            not isinstance(reference_audio, str) or not reference_audio.strip()
            or Path(reference_audio).is_absolute() or ".." in Path(reference_audio).parts
        ):
            raise VoiceRegistryError(f"reference_audio debe ser una ruta relativa segura para {character_id}.")
        if engine == "qwen3_tts_cpp":
            seed = row.get("seed")
            reference_text = row.get("reference_text")
            if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= 2147483647:
                raise VoiceRegistryError(f"seed debe ser un entero no negativo para {character_id}.")
            if not isinstance(reference_text, str) or not reference_text.strip() or len(reference_text) > 1000:
                raise VoiceRegistryError(f"reference_text no válido para {character_id}.")
            if not reference_audio:
                raise VoiceRegistryError(f"El personaje {character_id} usa Qwen3-TTS pero no tiene reference_audio.")
        if engine == "chatterbox":
            model = row.get("model", "multilingual-v3")
            if model != "multilingual-v3":
                raise VoiceRegistryError(f"Modelo Chatterbox no compatible para {character_id}: {model}.")
            for key, default in (("exaggeration", 0.5), ("cfg_weight", 0.5)):
                value = row.get(key, default)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                    raise VoiceRegistryError(f"{key} debe estar entre 0 y 1 para {character_id}.")
        prosody = row.get("prosody", {})
        if not isinstance(prosody, dict):
            raise VoiceRegistryError(f"prosody debe ser un objeto para {character_id}.")
        clean[character_id] = {
            **row,
            "voice_id": voice_id.strip(),
            "engine": engine.strip(),
            "locale": locale.strip(),
            "prosody": dict(prosody),
        }
    return {"schema_version": 1, **{k: v for k, v in data.items() if k != "characters"}, "characters": clean}


def find_voice_registry(audio_plan_path: str | Path) -> Path | None:
    """Find the series registry above an episode's production directory."""
    current = Path(audio_plan_path).expanduser().resolve().parent
    for parent in (current, *current.parents):
        # Prefer the Qwen3-specific registry so an older local voice-registry.json
        # can remain untouched during migration and coexist as a legacy fallback.
        for filename in ("qwen3-voice-registry.json", "voice-registry.json"):
            candidate = parent / filename
            if candidate.is_file():
                return candidate
    return None


def load_voice_registry(path: str | Path) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VoiceRegistryError(f"No se pudo leer el registro de voces: {exc}") from exc
    return validate_voice_registry(raw)


def apply_voice_registry(
    audio_plan: dict[str, Any], registry: dict[str, Any],
) -> dict[str, Any]:
    """Apply stable character assignments without mutating the caller's plan."""
    validated = validate_voice_registry(registry)
    result = json.loads(json.dumps(audio_plan))
    rows = result.get("voices")
    if not isinstance(rows, list):
        raise VoiceRegistryError("audio-plan.json no contiene voices.")
    identities = validated["characters"]
    for row in rows:
        if not isinstance(row, dict):
            raise VoiceRegistryError("Entrada de voz no válida en audio-plan.json.")
        character_id = row.get("character_id")
        identity = identities.get(character_id)
        if identity is None:
            continue
        if identity["engine"] not in {"edge_tts", "chatterbox", "qwen3_tts_cpp"}:
            raise VoiceRegistryError(f"Motor de voz no compatible para {character_id}: {identity['engine']}.")
        if identity["engine"] in {"chatterbox", "qwen3_tts_cpp"} and not identity.get("reference_audio"):
            raise VoiceRegistryError(
                f"El personaje {character_id} usa un motor basado en referencia pero no tiene reference_audio; "
                "añade una grabación propia o autorizada en la carpeta de la serie."
            )
        row["voice"] = identity["voice_id"]
        row["prosody"] = {**row.get("prosody", {}), **identity["prosody"]}
        row["voice_identity"] = {
            "engine": identity["engine"],
            "locale": identity["locale"],
            "model": identity.get("model"),
            "reference_audio": identity.get("reference_audio"),
            "reference_text": identity.get("reference_text"),
            "seed": identity.get("seed"),
            "style": identity.get("style"),
            "exaggeration": identity.get("exaggeration", 0.5),
            "cfg_weight": identity.get("cfg_weight", 0.5),
        }
    return result
