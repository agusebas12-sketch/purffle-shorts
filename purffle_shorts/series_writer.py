"""Full, editable screenplay generation for original Purffle narrative series.

Remote model providers are opt-in. The default path is a local Ollama model and never
silently falls back to a paid API. This module writes screenplay and acting directions;
it does not generate images, synthesize voices, render lip sync, or publish episodes.
"""
from __future__ import annotations

from typing import Any

from .series import Episode, Scene, SeriesProject, SeriesValidationError

_PERFORMANCE_CUE_SCHEMA = {
    "type": "object",
    "properties": {
        "emotion": {"type": "string"},
        "facial_expression": {"type": "string"},
        "body_language": {"type": "string"},
        "gaze": {"type": "string"},
        "gesture": {"type": "string"},
        "vocal_delivery": {"type": "string"},
    },
    "additionalProperties": False,
}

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
                    "performance": {
                        "type": "object",
                        "description": "Acting cues keyed by character_id for this scene.",
                        "additionalProperties": _PERFORMANCE_CUE_SCHEMA,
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
    seconds = 45
    system = (
        "Eres showrunner, guionista y director audiovisual. Escribe ficción original, "
        "emocionalmente convincente y natural en español. Devuelve exclusivamente el objeto JSON "
        "solicitado. Mantén continuidad estricta, personajes originales y diálogos creíbles. "
        "Respeta el medio visual elegido; no presupongas que la serie es anime, animación o acción real. "
        "No imites literalmente obras protegidas."
    )
    user = f"""Escribe el guion dialogado completo y listo para dirección audiovisual del episodio.

SERIE: {project.title}
PREMISA: {project.premise}
GÉNEROS: {", ".join(project.genre)}
MEDIO / ESTILO VISUAL ELEGIDO: {project.visual_style}
UNIVERSO: {project.world_bible.setting}
ÉPOCA: {project.world_bible.era}
REGLAS DEL MUNDO: {project.world_bible.rules}
RESTRICCIONES DE CANON: {project.world_bible.canon_constraints}
PERSONAJES Y FICHAS (incluye identidad visual y vocal): {cast}
EPISODIOS ANTERIORES / CANON: {earlier}
EPISODIO: {episode.number} — {episode.title}
SINOPSIS PREVIA: {episode.synopsis}
FORMATO: {format}; duración objetivo aproximada: {seconds} segundos.
IDIOMA: español.

REQUISITOS:
- Crea entre 4 y 18 escenas numeradas consecutivamente.
- Cada escena debe contener acción filmable, localización, momento, plano/cámara,
  prompt visual detallado y notas de sonido, música y ambiente.
- Cada diálogo debe estar asignado a un character_id existente y presente en la escena.
- El diálogo es diegético: cada frase la pronuncia en escena el personaje indicado por character_id, con su voz propia y persistente; no uses narrador externo ni voz en off por defecto.
- No conviertas acciones, pensamientos, descripciones ni transiciones en narración hablada; exprésalos mediante acción visible, diálogo natural, ambiente y montaje.
- Durante cada turno, solo el personaje asignado habla y mueve la boca; los demás escuchan con la boca en reposo y reacciones faciales/corporales sutiles.
- Usa narrador o voz en off solo si el usuario lo solicita explícitamente como recurso creativo.
- Añade indicaciones de actuación por personaje en el campo performance cuando haya diálogo o una acción emocional importante.
- Describe movimientos corporales cotidianos y físicamente plausibles: apoyos y cambios de peso, caminar con pasos asentados, girar antes de desplazarse, sentarse y levantarse con continuidad, alcanzar y soltar objetos con contacto visible.
- En conversaciones, prioriza microgestos, respiración, parpadeos, miradas, escucha activa y cambios discretos de postura; evita gestos repetitivos, poses congeladas, sobreactuación y movimientos robóticos.
- Cada acción debe tener preparación, ejecución y asentamiento natural; conserva posición de manos, pies, objetos y orientación corporal entre planos.
- Las indicaciones pueden incluir emotion, facial_expression, body_language, gaze, gesture y vocal_delivery.
- Distingue la intención y forma de hablar de cada personaje; no hagas que todos interpreten igual.
- No inventes personajes principales nuevos fuera de la biblia; extras sin diálogo pueden describirse en acción.
- Cada escena cambia la situación, revela algo o modifica una relación. Nada de relleno.
- Construye un arco con inicio, conflicto, giro, clímax y consecuencia; el final debe abrir el siguiente episodio.
- La duración estimada total debe acercarse a {seconds} segundos (margen 20%).
- Los prompts visuales respetan el medio elegido y describen composición, iluminación, vestuario y continuidad; no solicites texto incrustado.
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
    if format != "short" or format not in project.formats:
        raise SeriesValidationError("Purffle solo admite guiones de capítulos cortos verticales (9:16).")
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
    target = 45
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
