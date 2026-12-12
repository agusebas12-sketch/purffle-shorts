"""Full, editable screenplay generation for original Purffle animated series.

Remote model providers are opt-in. The default path is a local Ollama model and never
silently falls back to a paid API. This module writes screenplay text and production
directions; it does not generate image files or animate characters.
"""
from __future__ import annotations

from typing import Any

from .series import Episode, Scene, SeriesProject, SeriesValidationError

SCREENPLAY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "synopsis": {"type": "string"},
        "cliffhanger": {"type": "string"},
        "canon_facts": {"type": "array", "items": {"type": "string"}},
        "scenes": {
            "type": "array",
            "minItems": 4,
            "maxItems": 18,
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "integer"},
                    "location": {"type": "string"},
                    "time": {"type": "string"},
                    "characters": {"type": "array", "items": {"type": "string"}},
                    "action": {"type": "string"},
                    "dialogue": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "character_id": {"type": "string"},
                                "text": {"type": "string"},
                            },
                            "required": ["character_id", "text"],
                            "additionalProperties": False,
                        },
                    },
                    "shot": {"type": "string"},
                    "visual_prompt": {"type": "string"},
                    "audio_notes": {"type": "string"},
                    "estimated_seconds": {"type": "integer"},
                },
                "required": [
                    "number", "location", "time", "characters", "action", "dialogue",
                    "shot", "visual_prompt", "audio_notes", "estimated_seconds",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["synopsis", "cliffhanger", "canon_facts", "scenes"],
    "additionalProperties": False,
}


def screenplay_prompt(project: SeriesProject, episode: Episode, format: str) -> tuple[str, str]:
    cast = [
        {
            "id": character.id,
            "name": character.name,
            "role": character.role,
            "description": character.description,
            "visual_description": character.visual_description,
            "voice_description": character.voice_description,
            "continuity_notes": character.continuity_notes,
        }
        for character in project.characters
    ]
    earlier = [
        {"number": item.number, "title": item.title, "canon_facts": item.canon_facts}
        for item in project.episodes if item.number < episode.number
    ]
    seconds = (45 if format == "short" else 600)
    system = (
        "Eres showrunner, guionista y director de animación. Escribe ficción original de calidad "
        "profesional en español. Devuelve exclusivamente el objeto JSON solicitado. Mantén continuidad "
        "estricta, personajes humanos originales y diálogos naturales. No uses frutas ni personajes "
        "de franquicias existentes. No imites literalmente obras protegidas."
    )
    user = f"""Escribe el guion dialogado completo y listo para storyboard del episodio.

SERIE: {project.title}
PREMISA: {project.premise}
GÉNEROS: {", ".join(project.genre)}
ESTILO VISUAL: {project.visual_style} (la dirección artística debe respetarlo)
UNIVERSO: {project.world_bible.setting}
ÉPOCA: {project.world_bible.era}
REGLAS DEL MUNDO: {project.world_bible.rules}
RESTRICCIONES DE CANON: {project.world_bible.canon_constraints}
PERSONAJES Y FICHAS: {cast}
EPISODIOS ANTERIORES / CANON: {earlier}
EPISODIO: {episode.number} — {episode.title}
SINOPSIS PREVIA: {episode.synopsis}
FORMATO: {format}; duración objetivo aproximada: {seconds} segundos.
IDIOMA: español.

REQUISITOS:
- Crea entre 4 y 18 escenas numeradas consecutivamente.
- Cada escena debe contener acción visual filmable, localización, momento, plano/cámara,
  prompt visual detallado y notas de sonido/música/ambiente.
- Cada diálogo debe estar asignado a un character_id existente y presente en characters.
- No inventes personajes principales nuevos fuera de la biblia; extras sin diálogo pueden describirse en acción.
- Cada escena cambia la situación, revela algo o modifica una relación. Nada de relleno.
- Construye un arco con inicio, conflicto, giro, clímax y consecuencia; el final debe abrir el siguiente episodio.
- La duración estimada total debe acercarse a {seconds} segundos (margen 20%).
- Los prompts visuales describen composición, iluminación, vestuario y continuidad del diseño; no solicites texto incrustado.
- Conserva hechos previos; no contradigas el canon.
- synopsis debe resumir este episodio, cliffhanger el gancho final y canon_facts los hechos nuevos que deben persistir.
"""
    return system, user


def generate_screenplay(
    project: SeriesProject,
    episode: Episode,
    llm,
    format: str = "short",
) -> dict[str, Any]:
    """Generate and validate a full scene-by-scene screenplay using an explicitly supplied LLM."""
    project.validate()
    if episode not in project.episodes:
        raise SeriesValidationError("El episodio debe pertenecer al proyecto.")
    if format not in project.formats:
        raise SeriesValidationError(f"El formato {format} no está habilitado para esta serie.")
    if not project.characters:
        raise SeriesValidationError("Añade al menos un personaje a la biblia antes de escribir el guion.")
    system, user = screenplay_prompt(project, episode, format)
    data = llm.complete_json(system, user, SCREENPLAY_SCHEMA, max_tokens=12000, temperature=0.75)
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        raise SeriesValidationError("El modelo no devolvió un guion con escenas.")
    scenes = [Scene(**item) for item in data["scenes"]]
    if len(scenes) < 4:
        raise SeriesValidationError("El guion necesita al menos cuatro escenas.")
    scenes.sort(key=lambda item: item.number)
    if [scene.number for scene in scenes] != list(range(1, len(scenes) + 1)):
        raise SeriesValidationError("Las escenas deben estar numeradas consecutivamente desde 1.")
    candidate = Episode(
        number=episode.number,
        title=episode.title,
        synopsis=str(data.get("synopsis", "")).strip(),
        status="scripted",
        scenes=scenes,
        cliffhanger=str(data.get("cliffhanger", "")).strip(),
        canon_facts=[str(item) for item in data.get("canon_facts", [])],
    )
    candidate.validate({character.id for character in project.characters})
    total = sum(scene.estimated_seconds for scene in scenes)
    target = 45 if format == "short" else 600
    if not target * 0.8 <= total <= target * 1.2:
        raise SeriesValidationError(
            f"Duración del guion ({total}s) fuera del margen permitido para {format} ({target}s ±20%)."
        )
    episode.synopsis = candidate.synopsis
    episode.status = candidate.status
    episode.scenes = candidate.scenes
    episode.cliffhanger = candidate.cliffhanger
    episode.canon_facts = candidate.canon_facts
    return {
        "series": project.title,
        "episode_number": episode.number,
        "episode_title": episode.title,
        "format": format,
        "target_seconds": target,
        "estimated_seconds": total,
        "scene_count": len(scenes),
        "status": "scripted",
        "screenplay": [scene.__dict__ for scene in scenes],
        "cliffhanger": episode.cliffhanger,
        "canon_facts": episode.canon_facts,
    }
