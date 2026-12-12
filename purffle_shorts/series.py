"""Series project foundations for Purffle's original animated-story studio.

This module deliberately handles creative project data only. It does not render or publish videos.
"""
from __future__ import annotations

import json
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

GENRES = (
    "action", "adventure", "animation", "comedy", "drama", "fantasy", "historical",
    "horror", "mystery", "romance", "science-fiction", "slice-of-life", "sports", "thriller",
)
VISUAL_STYLES = ("anime", "2d", "3d", "manhwa", "comic", "cinematic", "storybook", "mixed")
VIDEO_FORMATS = ("short", "long")
DEFAULT_FORMATS = ("short", "long")


class SeriesValidationError(ValueError):
    """Raised when a series bible contains invalid or unsafe project data."""


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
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
class Episode:
    number: int
    title: str
    synopsis: str = ""
    status: str = "planned"
    short_video: str | None = None
    long_video: str | None = None

    def validate(self) -> None:
        if self.number < 1 or not self.title.strip():
            raise SeriesValidationError("Cada episodio necesita número positivo y título.")
        if self.status not in {"planned", "scripted", "assets_ready", "rendered", "approved"}:
            raise SeriesValidationError(f"Estado de episodio no válido: {self.status}")


@dataclass
class SeriesProject:
    title: str
    genre: list[str]
    visual_style: str
    formats: list[str] = field(default_factory=lambda: list(DEFAULT_FORMATS))
    language: str = "es"
    audience: str = "general"
    premise: str = ""
    world_bible: dict = field(default_factory=dict)
    characters: list[Character] = field(default_factory=list)
    episodes: list[Episode] = field(default_factory=list)
    version: int = 1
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
            raise SeriesValidationError("Los formatos válidos son short y long.")
        if len(set(self.formats)) != len(self.formats):
            raise SeriesValidationError("No repitas formatos.")
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", self.language):
            raise SeriesValidationError("Código de idioma no válido (ejemplo: es).")
        ids: set[str] = set()
        numbers: set[int] = set()
        for character in self.characters:
            character.validate()
            if character.id in ids:
                raise SeriesValidationError(f"ID de personaje duplicado: {character.id}")
            ids.add(character.id)
        for episode in self.episodes:
            episode.validate()
            if episode.number in numbers:
                raise SeriesValidationError(f"Número de episodio duplicado: {episode.number}")
            numbers.add(episode.number)

    def to_dict(self) -> dict:
        self.validate()
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SeriesProject":
        values = dict(data)
        values["characters"] = [Character(**item) for item in values.get("characters", [])]
        values["episodes"] = [Episode(**item) for item in values.get("episodes", [])]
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
        data = json.load(handle)
    return SeriesProject.from_dict(data)
