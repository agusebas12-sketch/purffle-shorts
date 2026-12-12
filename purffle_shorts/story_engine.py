"""Offline-first narrative blueprint engine for original Purffle series.

It creates editable beat sheets and scene timing plans. It does not claim to write
finished dialogue or call an LLM/provider; writers can expand each beat into scenes.
"""
from __future__ import annotations

import json
from pathlib import Path

from .series import Episode, SeriesProject, SeriesValidationError

GENRE_DIRECTIONS = {
    "action": ("a concrete physical objective", "an escalating obstacle", "a costly decisive choice"),
    "adventure": ("an unexplored place or route", "a discovery that changes the mission", "a threshold into the unknown"),
    "animation": ("a strong visual premise", "a playful or emotional transformation", "a memorable visual payoff"),
    "comedy": ("a clear comic misunderstanding", "complications that escalate logically", "a reversal that pays off the setup"),
    "drama": ("a relationship under pressure", "a truth that changes how characters see each other", "an emotionally consequential choice"),
    "fantasy": ("a rule of the world demonstrated through action", "a magical cost or forbidden truth", "a choice that changes the world's balance"),
    "historical": ("a period-specific dilemma grounded in the setting", "a conflict between personal need and historical forces", "a consequence consistent with the era"),
    "horror": ("an unsettling anomaly with a clear rule", "evidence that the danger is closer than believed", "a reveal that deepens dread without resolving everything"),
    "mystery": ("a question with a visible clue", "evidence that challenges the leading theory", "a revelation that opens a sharper question"),
    "romance": ("a meaningful encounter or emotional distance", "a vulnerability or misunderstanding", "a choice that changes the relationship"),
    "science-fiction": ("a speculative idea with human stakes", "a technological or ethical consequence", "a choice that tests the premise"),
    "slice-of-life": ("an ordinary situation with emotional meaning", "a small disruption or realization", "a grounded moment of change"),
    "sports": ("a measurable goal and personal stake", "a setback that tests teamwork or discipline", "a decisive play or meaningful result"),
    "thriller": ("an urgent threat and ticking consequence", "a reversal that narrows the options", "a risky decision under pressure"),
}

SHORT_BEATS = (
    ("cold_open", "Gancho visual", 0.10, "Abrir con una imagen, pregunta o consecuencia intrigante."),
    ("context", "Contexto mínimo", 0.12, "Presentar quién quiere qué y qué está en juego, sin exposición larga."),
    ("inciting", "Incidente", 0.14, "Introducir el suceso que rompe la normalidad."),
    ("escalation", "Complicación", 0.20, "Elevar el coste y obligar al protagonista a actuar."),
    ("reversal", "Giro", 0.18, "Cambiar la interpretación de una pista, relación o amenaza."),
    ("choice", "Decisión", 0.14, "Mostrar una elección activa con una consecuencia."),
    ("payoff", "Clímax breve", 0.08, "Resolver el conflicto inmediato con una imagen o acción clara."),
    ("hook", "Gancho final", 0.04, "Cerrar con una pregunta, amenaza o revelación que impulse el siguiente episodio."),
)

LONG_BEATS = (
    ("opening_image", "Imagen inicial", 0.04, "Establecer tono, mundo y una promesa visual."),
    ("setup", "Planteamiento", 0.10, "Presentar protagonista, deseo, relaciones y normalidad."),
    ("inciting", "Incidente detonante", 0.08, "Romper el equilibrio con un hecho irreversible."),
    ("debate", "Duda y preparación", 0.08, "Mostrar riesgos, objeciones y la decisión de entrar en conflicto."),
    ("first_turn", "Primer punto de giro", 0.12, "Cruzar un umbral que haga imposible volver al estado inicial."),
    ("pressure", "Presión creciente", 0.14, "Encadenar obstáculos y decisiones con consecuencias."),
    ("midpoint", "Punto medio", 0.12, "Revelar una verdad o victoria aparente que cambie el objetivo."),
    ("fallout", "Consecuencias", 0.10, "Hacer que el giro afecte relaciones, recursos y estrategia."),
    ("crisis", "Crisis", 0.10, "Forzar una elección difícil; evitar soluciones gratuitas."),
    ("climax", "Clímax", 0.08, "Resolver la pregunta dramática principal del capítulo."),
    ("resolution", "Resolución", 0.02, "Mostrar el nuevo equilibrio y sus costes."),
    ("serial_hook", "Gancho serial", 0.02, "Abrir una nueva pregunta coherente con el arco de temporada."),
)


def build_episode_blueprint(
    project: SeriesProject,
    episode: Episode,
    format: str = "short",
    target_seconds: int | None = None,
) -> dict:
    """Build a genre-aware beat sheet and timed scene slots without external services."""
    project.validate()
    if episode not in project.episodes:
        raise SeriesValidationError("El episodio debe pertenecer al proyecto.")
    if format not in {"short", "long"}:
        raise SeriesValidationError("El formato debe ser short o long.")
    if format not in project.formats:
        raise SeriesValidationError(f"El formato {format} no está habilitado para esta serie.")

    total = target_seconds or (45 if format == "short" else 600)
    lower, upper = ((30, 60) if format == "short" else (300, 900))
    if not lower <= total <= upper:
        raise SeriesValidationError(f"Duración fuera de rango para {format}: {lower}-{upper} segundos.")

    beats = SHORT_BEATS if format == "short" else LONG_BEATS
    directions = [GENRE_DIRECTIONS[g] for g in project.genre]
    focus = " / ".join(dict.fromkeys(item[0] for item in directions))
    pressure = " / ".join(dict.fromkeys(item[1] for item in directions))
    payoff = " / ".join(dict.fromkeys(item[2] for item in directions))
    cast = [{"id": c.id, "name": c.name, "role": c.role} for c in project.characters]
    prior = [item for item in project.episodes if item.number < episode.number]
    prior_context = {
        "previous_episode_titles": [item.title for item in prior[-3:]],
        "previous_canon_facts": list(dict.fromkeys(f for item in prior for f in item.canon_facts)),
    }

    planned = []
    elapsed = 0
    for index, (code, label, share, instruction) in enumerate(beats, start=1):
        seconds = round(total * share)
        if index == len(beats):
            seconds = total - elapsed
        elapsed += seconds
        planned.append({
            "scene_number": index,
            "beat": code,
            "label": label,
            "target_seconds": seconds,
            "dramatic_instruction": instruction,
            "genre_focus": focus,
            "genre_pressure": pressure,
            "genre_payoff": payoff,
            "writer_prompt": (
                f"Desarrolla este momento para «{episode.title}» dentro de «{project.title}». "
                f"Premisa: {project.premise or 'Por definir'}. "
                f"Objetivo del beat: {instruction} "
                f"Respeta el canon previo y evita resolver conflictos sin coste."
            ),
            "status": "outline_only",
        })

    return {
        "schema_version": 1,
        "engine": "purffle_offline_story_blueprint",
        "finished_script": False,
        "external_ai_used": False,
        "series": project.title,
        "episode_number": episode.number,
        "episode_title": episode.title,
        "format": format,
        "target_seconds": total,
        "target_aspect_ratio": "9:16" if format == "short" else "16:9",
        "genre_mix": project.genre,
        "visual_style": project.visual_style,
        "premise": project.premise,
        "cast": cast,
        "continuity_context": prior_context,
        "beats": planned,
        "writer_checklist": [
            "Cada escena debe cambiar la situación, la información o una relación.",
            "El protagonista debe tomar decisiones; no limitarse a reaccionar.",
            "El giro debe estar preparado por pistas anteriores.",
            "El cierre debe pagar la promesa del episodio y abrir una pregunta nueva.",
            "Mantener el diseño, la voz y los hechos canónicos de los personajes.",
        ],
    }


def export_episode_blueprint(
    project: SeriesProject,
    episode: Episode,
    output: str | Path,
    format: str = "short",
    target_seconds: int | None = None,
) -> Path:
    blueprint = build_episode_blueprint(project, episode, format, target_seconds)
    destination = Path(output).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(blueprint, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    return destination
