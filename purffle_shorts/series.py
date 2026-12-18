"""Validated creative bible and season/episode planning for Purffle series."""
from __future__ import annotations

import json
import re
import tempfile
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GENRES = (
    "action", "adventure", "animation", "comedy", "drama", "fantasy", "historical",
    "horror", "mystery", "romance", "science-fiction", "slice-of-life", "sports", "thriller",
)
VISUAL_STYLES = (
    "realistic", "photorealistic", "semi-realistic", "cinematic", "stylized-3d", "3d",
    "2d", "illustrated", "storybook", "comic", "manhwa", "anime", "mixed",
)
VIDEO_FORMATS = ("short",)
PERFORMANCE_CUE_FIELDS = {
    "emotion", "facial_expression", "body_language", "gaze", "gesture", "vocal_delivery",
}


class SeriesValidationError(ValueError):
    """Raised when a series bible or episode plan is invalid."""


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    if not slug:
        raise SeriesValidationError("El título debe contener letras o números.")
    return slug[:64].rstrip("-")


@dataclass
class Character:
    id: str
    name: str
    role: str
    description: str = ""
    visual_description: str = ""
    voice_description: str = ""
    relationships: dict[str, str] = field(default_factory=dict)
    traits: list[str] = field(default_factory=list)
    continuity_notes: list[str] = field(default_factory=list)

    def validate(self) -> None:
        if not self.id.strip() or not self.name.strip():
            raise SeriesValidationError("Cada personaje necesita id y nombre.")
        if len(self.name) > 80 or len(self.visual_description) > 2000:
            raise SeriesValidationError("La ficha del personaje supera el tamaño permitido.")


@dataclass
class WorldBible:
    setting: str = ""
    era: str = ""
    rules: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    factions: list[str] = field(default_factory=list)
    timeline: list[str] = field(default_factory=list)
    glossary: dict[str, str] = field(default_factory=dict)
    canon_constraints: list[str] = field(default_factory=list)


@dataclass
class Scene:
    number: int
    location: str
    time: str = ""
    characters: list[str] = field(default_factory=list)
    action: str = ""
    dialogue: list[dict[str, str]] = field(default_factory=list)
    shot: str = ""
    visual_prompt: str = ""
    audio_notes: str = ""
    estimated_seconds: int = 10
    performance: dict[str, dict[str, str]] = field(default_factory=dict)

    def validate(self, character_ids: set[str]) -> None:
        if self.number < 1 or not self.location.strip():
            raise SeriesValidationError("Cada escena necesita número y ubicación.")
        unknown = set(self.characters) - character_ids
        if unknown:
            raise SeriesValidationError("Personajes desconocidos en escena: " + ", ".join(sorted(unknown)))
        if self.estimated_seconds < 1 or self.estimated_seconds > 900:
            raise SeriesValidationError("Duración estimada de escena fuera de rango.")
        if not isinstance(self.performance, dict):
            raise SeriesValidationError("performance debe ser un mapa character_id → indicaciones de actuación.")
        for character_id, cues in self.performance.items():
            if character_id not in character_ids or character_id not in self.characters:
                raise SeriesValidationError(f"Indicaciones de actuación para personaje ausente: {character_id}.")
            if not isinstance(cues, dict) or not cues:
                raise SeriesValidationError(f"Indicaciones de actuación no válidas para {character_id}.")
            unknown_cues = set(cues) - PERFORMANCE_CUE_FIELDS
            if unknown_cues:
                raise SeriesValidationError("Indicaciones de actuación desconocidas: " + ", ".join(sorted(unknown_cues)))
            for key, value in cues.items():
                if not isinstance(value, str) or not value.strip() or len(value) > 500:
                    raise SeriesValidationError(f"Indicación {key} no válida para {character_id}.")
        for line in self.dialogue:
            if not line.get("character_id") or not line.get("text", "").strip():
                raise SeriesValidationError("Cada diálogo necesita character_id y texto.")
            if line["character_id"] not in character_ids:
                raise SeriesValidationError(f"Diálogo asignado a personaje desconocido: {line['character_id']}")
            if line["character_id"] not in self.characters:
                raise SeriesValidationError(
                    f"El personaje {line['character_id']} habla sin estar presente en la escena {self.number}."
                )


@dataclass
class Episode:
    number: int
    title: str
    synopsis: str = ""
    status: str = "planned"
    short_video: str | None = None
    long_video: str | None = None
    scenes: list[Scene] = field(default_factory=list)
    cliffhanger: str = ""
    canon_facts: list[str] = field(default_factory=list)

    def validate(self, character_ids: set[str] | None = None) -> None:
        if self.number < 1 or not self.title.strip():
            raise SeriesValidationError("Cada episodio necesita número positivo y título.")
        if self.status not in {"planned", "scripted", "assets_ready", "rendered", "approved"}:
            raise SeriesValidationError(f"Estado de episodio no válido: {self.status}")
        ids = character_ids or set()
        seen: set[int] = set()
        for scene in self.scenes:
            scene.validate(ids)
            if scene.number in seen:
                raise SeriesValidationError(f"Número de escena duplicado: {scene.number}")
            seen.add(scene.number)


@dataclass
class SeasonPlan:
    number: int
    title: str
    objective: str = ""
    synopsis: str = ""
    episode_numbers: list[int] = field(default_factory=list)
    planned_reveals: list[str] = field(default_factory=list)
    finale: str = ""

    def validate(self) -> None:
        if self.number < 1 or not self.title.strip():
            raise SeriesValidationError("La temporada necesita número positivo y título.")
        if len(set(self.episode_numbers)) != len(self.episode_numbers):
            raise SeriesValidationError("La temporada contiene episodios duplicados.")
        if any(n < 1 for n in self.episode_numbers):
            raise SeriesValidationError("Los números de episodio deben ser positivos.")
        if len(self.episode_numbers) < 5:
            raise SeriesValidationError("Cada temporada debe planificar al menos 5 capítulos cortos.")


@dataclass
class SeriesProject:
    title: str
    genre: list[str]
    visual_style: str
    formats: list[str] = field(default_factory=lambda: ["short"])
    language: str = "es"
    audience: str = "general"
    premise: str = ""
    world_bible: WorldBible = field(default_factory=WorldBible)
    characters: list[Character] = field(default_factory=list)
    episodes: list[Episode] = field(default_factory=list)
    seasons: list[SeasonPlan] = field(default_factory=list)
    version: int = 2
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))

    @property
    def slug(self) -> str:
        return slugify(self.title)

    def validate(self) -> None:
        if not self.title.strip() or len(self.title) > 120:
            raise SeriesValidationError("El título debe tener entre 1 y 120 caracteres.")
        if not self.genre or any(g not in GENRES for g in self.genre):
            raise SeriesValidationError("Selecciona al menos un género válido.")
        if self.visual_style not in VISUAL_STYLES:
            raise SeriesValidationError("Estilo visual no válido.")
        if not self.formats or any(f not in VIDEO_FORMATS for f in self.formats):
            raise SeriesValidationError("Purffle solo admite episodios cortos verticales (9:16).")
        if len(set(self.formats)) != len(self.formats):
            raise SeriesValidationError("No repitas formatos.")
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", self.language):
            raise SeriesValidationError("Código de idioma no válido (ejemplo: es).")
        if not isinstance(self.world_bible, WorldBible):
            raise SeriesValidationError("La biblia del universo no tiene un formato válido.")
        ids: set[str] = set()
        for character in self.characters:
            character.validate()
            if character.id in ids:
                raise SeriesValidationError(f"ID de personaje duplicado: {character.id}")
            ids.add(character.id)
        numbers: set[int] = set()
        for episode in self.episodes:
            episode.validate(ids)
            if episode.number in numbers:
                raise SeriesValidationError(f"Número de episodio duplicado: {episode.number}")
            numbers.add(episode.number)
        season_numbers: set[int] = set()
        for season in self.seasons:
            season.validate()
            if season.number in season_numbers:
                raise SeriesValidationError(f"Número de temporada duplicado: {season.number}")
            season_numbers.add(season.number)

    def to_dict(self) -> dict:
        self.validate()
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> SeriesProject:
        values = dict(data)
        values["world_bible"] = WorldBible(**values.get("world_bible", {}))
        values["characters"] = [Character(**item) for item in values.get("characters", [])]
        values["episodes"] = [Episode(**{**item, "scenes": [Scene(**scene) for scene in item.get("scenes", [])]})
                              for item in values.get("episodes", [])]
        values["seasons"] = [SeasonPlan(**item) for item in values.get("seasons", [])]
        project = cls(**values)
        project.validate()
        return project


def save_project(project: SeriesProject, root: str | Path) -> Path:
    """Atomically persist a validated project under root/<slug>/series.json."""
    project.validate()
    base = Path(root).expanduser().resolve()
    destination = (base / project.slug).resolve()
    if destination.parent != base:
        raise SeriesValidationError("Ruta de proyecto no válida.")
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "series.json"
    payload = json.dumps(project.to_dict(), ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=destination, delete=False) as handle:
        handle.write(payload)
        temporary = Path(handle.name)
    temporary.replace(target)
    return target


def load_project(path: str | Path) -> SeriesProject:
    source = Path(path)
    if source.is_dir():
        source = source / "series.json"
    with source.open(encoding="utf-8") as handle:
        return SeriesProject.from_dict(json.load(handle))


def add_season(project: SeriesProject, season: SeasonPlan) -> None:
    if any(item.number == season.number for item in project.seasons):
        raise SeriesValidationError(f"La temporada {season.number} ya existe.")
    project.seasons.append(season)
    project.validate()


def add_episode(project: SeriesProject, episode: Episode, season_number: int | None = None) -> None:
    if any(item.number == episode.number for item in project.episodes):
        raise SeriesValidationError(f"El episodio {episode.number} ya existe.")
    episode.validate({item.id for item in project.characters})
    project.episodes.append(episode)
    if season_number is not None:
        season = next((item for item in project.seasons if item.number == season_number), None)
        if season is None:
            project.episodes.pop()
            raise SeriesValidationError(f"No existe la temporada {season_number}.")
        if episode.number not in season.episode_numbers:
            season.episode_numbers.append(episode.number)
    try:
        project.validate()
    except Exception:
        project.episodes.pop()
        if season_number is not None:
            season.episode_numbers.remove(episode.number)
        raise


def episode_manifest(project: SeriesProject, episode: Episode) -> dict:
    """Return a production-ready screenplay manifest, without invoking AI or publishing."""
    project.validate()
    episode.validate({item.id for item in project.characters})
    return {
        "schema_version": 1,
        "series": project.title,
        "series_slug": project.slug,
        "episode_number": episode.number,
        "episode_title": episode.title,
        "synopsis": episode.synopsis,
        "genre": project.genre,
        "visual_style": project.visual_style,
        "language": project.language,
        "characters": [asdict(c) for c in project.characters if any(
            c.id in scene.characters for scene in episode.scenes
        )],
        "scenes": [asdict(scene) for scene in episode.scenes],
        "cliffhanger": episode.cliffhanger,
        "canon_facts": episode.canon_facts,
        "deliverable": {"format": "short", "aspect_ratio": "9:16", "target_seconds": [30, 60]},
    }
