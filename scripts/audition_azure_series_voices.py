#!/usr/bin/env python3
"""Create a capped, isolated Azure Speech audition for the season cast.

Requires an Azure Speech F0 resource. The command refuses to run unless the
operator explicitly confirms F0, uses only a small fixed audition script, and
writes to a new directory. It never changes the voice registry, episode plans,
approved audio, timing files, or publishing state.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
from pathlib import Path
from typing import Any

import requests

MODEL = "Azure Speech Neural TTS"
OUTPUT_FORMAT = "audio-24khz-48kbitrate-mono-mp3"
MAX_AUDITION_CHARACTERS = 1_400
REQUEST_TIMEOUT_SECONDS = 60

CHARACTERS: dict[str, dict[str, Any]] = {
    "mara": {
        "voice": "es-MX-DaliaNeural",
        "style": "cheerful",
        "rate": "-4%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "line": "¿Por eso aparecen símbolos cuando llueve?",
    },
    "teo": {
        "voice": "es-MX-JorgeNeural",
        "style": "chat",
        "rate": "+3%",
        "pitch": "+2Hz",
        "volume": "+0%",
        "line": "Entonces, ¿quién está recordando algo que aún no ha ocurrido?",
    },
    "ines": {
        "voice": "es-MX-BeatrizNeural",
        "style": None,
        "rate": "-8%",
        "pitch": "-1Hz",
        "volume": "+0%",
        "line": "Son fragmentos de recuerdos. Seguid las marcas, pero no las toquéis.",
    },
    "madre": {
        "voice": "es-MX-CarlotaNeural",
        "style": None,
        "rate": "-8%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "line": "No confíes en la primera luz.",
    },
}
COMPARISON_LINE = "La ciudad recuerda lo que nosotros olvidamos."
ALLOWED_STYLES = {
    "es-MX-DaliaNeural": {"cheerful", "sad", "whispering"},
    "es-MX-JorgeNeural": {"chat", "cheerful", "excited", "sad", "whispering"},
    "es-MX-BeatrizNeural": set(),
    "es-MX-CarlotaNeural": set(),
}


class AzureAuditionError(RuntimeError):
    """Invalid configuration or failed Azure Speech audition request."""


def build_ssml(
    text: str,
    *,
    voice: str,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    volume: str = "+0%",
    style: str | None = None,
) -> str:
    """Build safe Mexican-Spanish SSML for one supported cast voice."""
    if voice not in ALLOWED_STYLES:
        raise AzureAuditionError(f"Voz mexicana no admitida en esta audición: {voice}")
    if not isinstance(text, str) or not text.strip():
        raise AzureAuditionError("El texto de audición está vacío.")
    if not re.fullmatch(r"[+-]\\d{1,2}%", rate):
        raise AzureAuditionError("rate debe ser un porcentaje SSML válido.")
    if not re.fullmatch(r"[+-]\\d{1,2}(?:\\.\\d+)?(?:Hz|%)", pitch):
        raise AzureAuditionError("pitch debe ser un valor SSML válido.")
    if not re.fullmatch(r"[+-]\\d{1,3}%", volume):
        raise AzureAuditionError("volume debe ser un porcentaje SSML válido.")
    if style is not None and style not in ALLOWED_STYLES[voice]:
        raise AzureAuditionError(f"El estilo {style!r} no está admitido para {voice}.")
    spoken = html.escape(text.strip(), quote=False)
    if style:
        spoken = f'<mstts:express-as style="{style}">{spoken}</mstts:express-as>'
    return (
        '<speak version="1.0" xml:lang="es-MX" '
        'xmlns="http://www.w3.org/2001/10/synthesis" '
        'xmlns:mstts="https://www.w3.org/2001/mstts">'
        f'<voice name="{voice}"><prosody rate="{rate}" pitch="{pitch}" volume="{volume}">'
        f'{spoken}</prosody></voice></speak>'
    )


def synthesize(
    text: str,
    destination: Path,
    *,
    voice: str,
    region: str,
    subscription_key: str,
    rate: str,
    pitch: str,
    volume: str,
    style: str | None,
    session: Any = requests,
) -> int:
    """Request one MP3 clip; return the number of source characters sent."""
    if not re.fullmatch(r"[a-z0-9-]{2,30}", region):
        raise AzureAuditionError("AZURE_SPEECH_REGION no parece una región válida.")
    ssml = build_ssml(
        text, voice=voice, rate=rate, pitch=pitch, volume=volume, style=style,
    )
    endpoint = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    headers = {
        "Ocp-Apim-Subscription-Key": subscription_key,
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": OUTPUT_FORMAT,
        "User-Agent": "Purffle-Series-Voice-Audition",
    }
    try:
        response = session.post(
            endpoint, data=ssml.encode("utf-8"), headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise AzureAuditionError("No se pudo conectar con Azure Speech.") from exc
    if response.status_code != 200:
        raise AzureAuditionError(
            f"Azure Speech devolvió HTTP {response.status_code}; "
            "comprueba la región, la clave y la cuota F0."
        )
    audio = getattr(response, "content", b"")
    if not isinstance(audio, bytes) or not audio:
        raise AzureAuditionError("Azure Speech no devolvió audio.")
    content_type = str(getattr(response, "headers", {}).get("Content-Type", "")).lower()
    if content_type and "audio" not in content_type:
        raise AzureAuditionError("Azure Speech devolvió un contenido que no es audio.")
    destination.write_bytes(audio)
    return len(text)


def create_auditions(
    output: Path,
    *,
    subscription_key: str,
    region: str,
    session: Any = requests,
) -> dict[str, Any]:
    """Generate eight short samples in a new directory, without production writes."""
    if output.exists():
        raise FileExistsError(
            f"La carpeta de salida ya existe; no se sobrescribirá: {output}"
        )
    planned = [
        (character_id, sample_name, sample_text)
        for character_id, profile in CHARACTERS.items()
        for sample_name, sample_text in (
            ("comparison", COMPARISON_LINE),
            ("character_line", profile["line"]),
        )
    ]
    total_characters = sum(len(text) for _, _, text in planned)
    if total_characters > MAX_AUDITION_CHARACTERS:
        raise AzureAuditionError("La audición supera el límite local de caracteres.")
    output.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {
        "schema_version": 1,
        "engine": "azure_speech",
        "model": MODEL,
        "locale": "es-MX",
        "f0_confirmation_required": True,
        "characters_sent": total_characters,
        "local_character_cap": MAX_AUDITION_CHARACTERS,
        "samples": [],
        "side_effects": {
            "voice_registry_modified": False,
            "episode_plans_modified": False,
            "approved_audio_modified": False,
            "timing_files_modified": False,
            "production_manifests_modified": False,
            "uploads_or_publishing": False,
        },
    }
    for character_id, sample_name, sample_text in planned:
        profile = CHARACTERS[character_id]
        filename = f"{character_id}-{sample_name}.mp3"
        destination = output / filename
        count = synthesize(
            sample_text, destination,
            voice=profile["voice"],
            region=region,
            subscription_key=subscription_key,
            rate=profile["rate"],
            pitch=profile["pitch"],
            volume=profile["volume"],
            style=profile["style"],
            session=session,
        )
        report["samples"].append({
            "character_id": character_id,
            "voice_id": profile["voice"],
            "style": profile["style"],
            "sample": sample_name,
            "text": sample_text,
            "file": filename,
            "bytes": destination.stat().st_size,
            "characters_sent": count,
        })
    (output / "audition-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, required=True,
        help="Carpeta nueva para las ocho muestras; no puede existir previamente",
    )
    parser.add_argument(
        "--confirm-f0", action="store_true",
        help="Confirma que la clave pertenece a un recurso Azure Speech gratuito F0",
    )
    args = parser.parse_args()
    if not args.confirm_f0:
        parser.error("No se enviará texto sin --confirm-f0 y verificación manual del nivel F0.")
    key = os.environ.get("AZURE_SPEECH_KEY", "").strip()
    region = os.environ.get("AZURE_SPEECH_REGION", "").strip()
    if not key or not region:
        parser.error("Define AZURE_SPEECH_KEY y AZURE_SPEECH_REGION en el entorno.")
    report = create_auditions(
        args.output.expanduser().resolve(),
        subscription_key=key,
        region=region,
    )
    print(f"Muestras creadas: {len(report['samples'])}")
    print(f"Caracteres enviados: {report['characters_sent']} / {MAX_AUDITION_CHARACTERS}")
    print(f"Carpeta: {args.output}")
    print("No se modificaron voces de producción, guiones, audio aprobado ni tiempos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
