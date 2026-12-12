"""Automated episodic Roblox-inspired mini-series with persistent character designs.

The visuals are procedural original blocky avatars (Pillow), so episode production does not
depend on paid image-generation APIs or copyrighted Roblox assets.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

from .config import Settings
from .history import now_iso
from .pipeline import Result, Studio
from .script import normalize
from .utils import slugify

log = logging.getLogger("purffle.series")

SKIN = {
    "light": "#F1C9A5", "warm": "#D99A70", "tan": "#B97850",
    "brown": "#875438", "deep": "#583827",
}
HAIR = {
    "black": "#20202A", "brown": "#51352B", "blonde": "#E5C45B",
    "red": "#A94435", "blue": "#3977C8", "pink": "#D96FA8",
    "white": "#D9DDE5",
}
CLOTHES = {
    "red": "#D94B4B", "blue": "#3976C9", "green": "#39966B",
    "purple": "#8555B8", "yellow": "#E2B83F", "black": "#30323A",
    "white": "#E9E9E9", "pink": "#D978A8", "orange": "#D9813D",
    "cyan": "#48AEB7",
}
ACCESSORIES = ("none", "glasses", "cap", "headphones", "hairclip", "scarf")
EMOTIONS = ("neutral", "happy", "sad", "angry", "scared", "surprised", "determined")

SERIES_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "premise": {"type": "string"},
        "characters": {"type": "array", "minItems": 2, "maxItems": 4, "items": {
            "type": "object",
            "properties": {
                "name": {"type": "string"}, "role": {"type": "string"},
                "skin": {"type": "string", "enum": list(SKIN)},
                "hair": {"type": "string", "enum": list(HAIR)},
                "shirt": {"type": "string", "enum": list(CLOTHES)},
                "pants": {"type": "string", "enum": list(CLOTHES)},
                "accessory": {"type": "string", "enum": list(ACCESSORIES)},
            },
            "required": ["name", "role", "skin", "hair", "shirt", "pants", "accessory"],
            "additionalProperties": False,
        }},
        "episodes": {"type": "array", "minItems": 3, "maxItems": 10, "items": {
            "type": "object",
            "properties": {
                "title": {"type": "string"}, "summary": {"type": "string"},
                "scenes": {"type": "array", "minItems": 7, "maxItems": 10, "items": {
                    "type": "object",
                    "properties": {
                        "speaker": {"type": "string", "enum": ["A", "B"]},
                        "narration": {"type": "string"},
                        "action": {"type": "string"},
                        "location": {"type": "string"},
                        "emotion": {"type": "string", "enum": list(EMOTIONS)},
                        "characters": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["speaker", "narration", "action", "location", "emotion", "characters"],
                    "additionalProperties": False,
                }},
                "cliffhanger": {"type": "string"},
                "description": {"type": "string"},
            },
            "required": ["title", "summary", "scenes", "cliffhanger", "description"],
            "additionalProperties": False,
        }},
    },
    "required": ["title", "premise", "characters", "episodes"],
    "additionalProperties": False,
}

def _safe_choice(value: str, choices: dict | tuple, default: str) -> str:
    return value if value in choices else default


def _clean_character(raw: dict, index: int) -> dict:
    name = re.sub(r"[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 _-]", "", str(raw.get("name") or f"Personaje {index}")).strip()
    return {
        "name": name[:32] or f"Personaje {index}",
        "role": str(raw.get("role") or "personaje").strip()[:100],
        "skin": _safe_choice(str(raw.get("skin", "")), SKIN, "warm"),
        "hair": _safe_choice(str(raw.get("hair", "")), HAIR, "black"),
        "shirt": _safe_choice(str(raw.get("shirt", "")), CLOTHES, "blue"),
        "pants": _safe_choice(str(raw.get("pants", "")), CLOTHES, "black"),
        "accessory": _safe_choice(str(raw.get("accessory", "")), ACCESSORIES, "none"),
    }


def _season_prompt(count: int, duration: int) -> tuple[str, str]:
    words = int(duration * 2.45)
    system = (
        "Eres guionista y showrunner de mininovelas virales en español para vídeos verticales. "
        "Responde exclusivamente con un objeto JSON que cumpla el esquema."
    )
    user = f"""Crea UNA temporada original de mininovela con exactamente {count} episodios.
Cada episodio debe poder publicarse como vídeo independiente de unos {duration} segundos, con unas {words} palabras habladas.
Estética visual: avatares humanos originales de videojuego sandbox, cuerpos geométricos cúbicos tipo Roblox, expresiones claras, ropa moderna y escenarios coloridos. No uses frutas, comida antropomórfica, personajes existentes, marcas ni logotipos.
Géneros permitidos: drama escolar, amistad, amor adolescente no explícito, secretos familiares, traición, misterio, fantasía o aventura. Adecuado para público general.
Crea entre 2 y 4 personajes recurrentes con aspecto fijo: elige colores de piel, pelo, camiseta, pantalón y accesorio de las opciones del esquema. Mantén esos rasgos en toda la temporada.
A y B son los dos protagonistas que hablan. Los personajes secundarios pueden aparecer en escenas, pero sus líneas se expresan mediante A o B.
Cada episodio tendrá 7-10 escenas breves con diálogo natural, conflicto y avance real. Alterna A y B con sentido; no hagas una lista de narración genérica.
La temporada debe tener continuidad estricta: las decisiones, secretos y consecuencias de un episodio se mantienen en el siguiente. No reinicies la historia ni repitas explicaciones.
Cada episodio termina con un cliffhanger concreto que conecte con el siguiente. El último episodio cierra la trama principal con un desenlace satisfactorio.
En cada escena describe action, location y emotion de forma visual y concreta. characters debe contener los nombres exactos de los personajes que aparecen en esa escena.
No incluyas instrucciones de cámara ni texto escrito dentro de las imágenes. El campo narration contiene solo palabras que se dirán en voz alta.
Los títulos deben identificar la serie y el número de capítulo en la publicación final; no añadas hashtags al título.
Escribe en español natural, diálogos concisos y emocionantes. No inventes escenas violentas gráficas ni contenido sexual.
Devuelve exactamente {count} episodios y conserva el mismo reparto en todos."""
    return system, user


def _season_file(settings: Settings) -> Path:
    return settings.data_path / "roblox_series" / "current.json"


def _save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _load_or_create(studio: Studio, settings: Settings, count: int, duration: int) -> tuple[dict, Path]:
    path = _season_file(settings)
    if path.exists():
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            if state.get("episodes") and int(state.get("next_episode", 1)) <= len(state["episodes"]):
                return state, path
        except (OSError, ValueError, TypeError):
            log.warning("No se pudo leer el estado de la temporada; se creará una nueva.")
    llm = studio.llm
    if llm is None:
        raise RuntimeError("La creación de mininovelas necesita un proveedor LLM. Configura GEMINI_API_KEY u otro proveedor.")
    system, prompt = _season_prompt(count, duration)
    data = llm.complete_json(system, prompt, SERIES_SCHEMA)
    episodes = data.get("episodes") or []
    characters = [_clean_character(c, i + 1) for i, c in enumerate(data.get("characters") or [])]
    if len(episodes) != count or len(characters) < 2:
        raise RuntimeError(f"La IA devolvió {len(episodes)} episodios y {len(characters)} personajes; se necesitan {count} episodios y al menos 2 personajes.")
    names = {c["name"] for c in characters}
    cleaned_episodes = []
    for number, ep in enumerate(episodes, 1):
        scenes = []
        for scene in ep.get("scenes") or []:
            appearing = [n for n in scene.get("characters", []) if n in names]
            if not appearing:
                appearing = [characters[0]["name"], characters[1]["name"]]
            scenes.append({
                "speaker": "B" if scene.get("speaker") == "B" else "A",
                "narration": str(scene.get("narration") or "").strip(),
                "action": str(scene.get("action") or "conversan").strip(),
                "location": str(scene.get("location") or "plaza").strip(),
                "emotion": scene.get("emotion") if scene.get("emotion") in EMOTIONS else "neutral",
                "characters": appearing[:3],
            })
        scenes = [s for s in scenes if s["narration"]]
        if len(scenes) < 5:
            raise RuntimeError(f"El capítulo {number} solo contiene {len(scenes)} escenas válidas.")
        cleaned_episodes.append({
            "number": number, "title": str(ep.get("title") or f"Capítulo {number}").strip(),
            "summary": str(ep.get("summary") or "").strip(), "scenes": scenes,
            "cliffhanger": str(ep.get("cliffhanger") or "").strip(),
            "description": str(ep.get("description") or "").strip(),
        })
    title = str(data.get("title") or "Una historia inesperada").strip()
    state = {
        "version": 1, "series_id": f"{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{slugify(title)[:36]}",
        "title": title, "premise": str(data.get("premise") or "").strip(),
        "characters": characters, "episodes": cleaned_episodes, "next_episode": 1,
        "created_at": now_iso(), "published": {},
    }
    _save_state(path, state)
    return state, path


def _scene_palette(location: str, emotion: str) -> tuple[str, str, str]:
    place = location.lower()
    if any(x in place for x in ("escuela", "instituto", "colegio", "class", "school")):
        sky, ground, accent = "#9ACBEA", "#C8D6DF", "#E9F0F5"
    elif any(x in place for x in ("casa", "habit", "salón", "dorm", "home", "room")):
        sky, ground, accent = "#D8B9A0", "#8B6B5B", "#F0D8B8"
    elif any(x in place for x in ("noche", "calle", "ciudad", "night", "street", "city")):
        sky, ground, accent = "#202D50", "#343B56", "#6579A8"
    elif any(x in place for x in ("parque", "bosque", "playa", "park", "forest", "beach")):
        sky, ground, accent = "#87C6B0", "#477D61", "#D7E8A6"
    else:
        sky, ground, accent = "#A9C6E5", "#75869A", "#E5E8ED"
    if emotion in ("scared", "angry"):
        accent = "#C76B68"
    elif emotion == "happy":
        accent = "#F2D17B"
    return sky, ground, accent


def _shade(hex_color: str, amount: int) -> str:
    c = hex_color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, v + amount)) for v in (r, g, b)))


def _draw_avatar(draw: ImageDraw.ImageDraw, profile: dict, cx: int, floor: int, scale: float,
                 emotion: str, pose: int) -> None:
    skin, hair = SKIN[profile["skin"]], HAIR[profile["hair"]]
    shirt, pants = CLOTHES[profile["shirt"]], CLOTHES[profile["pants"]]
    head = int(112 * scale)
    torso_w, torso_h = int(118 * scale), int(170 * scale)
    leg_w, leg_h = int(48 * scale), int(128 * scale)
    arm_w, arm_h = int(38 * scale), int(142 * scale)
    gap = int(12 * scale)
    hip_y = floor - leg_h
    torso_top = hip_y - torso_h
    head_top = torso_top - head - int(12 * scale)
    # Ground shadow.
    draw.ellipse((cx - torso_w, floor - 8 * scale, cx + torso_w, floor + 15 * scale), fill="#263346")
    # Legs and shoes.
    for side in (-1, 1):
        x = cx + side * (leg_w // 2 + gap // 2)
        draw.rectangle((x - leg_w // 2, hip_y, x + leg_w // 2, floor - 8 * scale), fill=pants)
        draw.polygon([(x - leg_w // 2, floor - 24 * scale), (x + leg_w // 2, floor - 24 * scale),
                      (x + leg_w // 2 + 12 * scale, floor - 4 * scale),
                      (x - leg_w // 2 - 7 * scale, floor - 4 * scale)], fill="#252A35")
    # Arms, with a different pose per emotion / scene.
    arm_color = _shade(shirt, -18)
    for side in (-1, 1):
        ax = cx + side * (torso_w // 2 + arm_w // 2)
        top = torso_top + int(12 * scale)
        if emotion in ("surprised", "scared") or pose % 4 == 1:
            top -= int(48 * scale)
        if emotion == "angry" and side == 1:
            top += int(36 * scale)
        draw.rectangle((ax - arm_w // 2, top, ax + arm_w // 2, top + arm_h), fill=arm_color)
        draw.rectangle((ax - arm_w // 2, top + arm_h - 18 * scale,
                        ax + arm_w // 2, top + arm_h + 8 * scale), fill=skin)
    # Torso block with a visible side face.
    x1, x2 = cx - torso_w // 2, cx + torso_w // 2
    draw.polygon([(x2, torso_top + 8 * scale), (x2 + 18 * scale, torso_top + 18 * scale),
                  (x2 + 18 * scale, hip_y - 8 * scale), (x2, hip_y)], fill=_shade(shirt, -35))
    draw.rectangle((x1, torso_top, x2, hip_y), fill=shirt)
    # Neck and cubic head.
    neck_w = int(38 * scale)
    draw.rectangle((cx - neck_w // 2, head_top + head - 4 * scale,
                    cx + neck_w // 2, head_top + head + 14 * scale), fill=skin)
    draw.polygon([(cx + head // 2, head_top + 8 * scale),
                  (cx + head // 2 + 15 * scale, head_top + 18 * scale),
                  (cx + head // 2 + 15 * scale, head_top + head - 12 * scale),
                  (cx + head // 2, head_top + head)], fill=_shade(skin, -22))
    draw.rectangle((cx - head // 2, head_top, cx + head // 2, head_top + head), fill=skin)
    # Hair cap and face.
    draw.rectangle((cx - head // 2, head_top, cx + head // 2, head_top + int(26 * scale)), fill=hair)
    draw.rectangle((cx - head // 2, head_top + int(18 * scale),
                    cx - head // 2 + int(24 * scale), head_top + int(64 * scale)), fill=hair)
    eye_y = head_top + int(62 * scale)
    eye_dx = int(25 * scale)
    for side in (-1, 1):
        ex = cx + side * eye_dx
        draw.ellipse((ex - 5 * scale, eye_y - 5 * scale, ex + 5 * scale, eye_y + 5 * scale), fill="#20232B")
    mouth_y = head_top + int(84 * scale)
    if emotion == "happy":
        draw.arc((cx - 17 * scale, mouth_y - 5 * scale, cx + 17 * scale, mouth_y + 17 * scale),
                 0, 180, fill="#7D3434", width=max(2, int(3 * scale)))
    elif emotion in ("sad", "scared"):
        draw.arc((cx - 15 * scale, mouth_y + 1 * scale, cx + 15 * scale, mouth_y + 18 * scale),
                 180, 360, fill="#7D3434", width=max(2, int(3 * scale)))
    else:
        draw.line((cx - 10 * scale, mouth_y + 4 * scale, cx + 10 * scale, mouth_y + 4 * scale),
                  fill="#7D3434", width=max(2, int(3 * scale)))
    accessory = profile["accessory"]
    if accessory == "glasses":
        draw.rectangle((cx - 42 * scale, eye_y - 12 * scale, cx - 8 * scale, eye_y + 12 * scale),
                       outline="#252A35", width=max(2, int(4 * scale)))
        draw.rectangle((cx + 8 * scale, eye_y - 12 * scale, cx + 42 * scale, eye_y + 12 * scale),
                       outline="#252A35", width=max(2, int(4 * scale)))
    elif accessory == "cap":
        draw.rectangle((cx - head // 2 - 8 * scale, head_top - 8 * scale,
                        cx + head // 2 + 8 * scale, head_top + 15 * scale), fill="#343B56")
    elif accessory == "headphones":
        draw.arc((cx - head // 2 - 10 * scale, head_top - 18 * scale,
                  cx + head // 2 + 10 * scale, head_top + 70 * scale), 180, 360,
                 fill="#303744", width=max(4, int(9 * scale)))
    elif accessory == "hairclip":
        draw.rectangle((cx + 28 * scale, head_top + 22 * scale,
                        cx + 48 * scale, head_top + 31 * scale), fill="#F2D17B")
    elif accessory == "scarf":
        draw.rectangle((cx - torso_w // 2, torso_top + 18 * scale,
                        cx + torso_w // 2, torso_top + 42 * scale), fill="#F2D17B")


def render_scene(path: Path, characters: list[dict], scene: dict, scene_index: int) -> None:
    width, height = 720, 1280
    sky, ground, accent = _scene_palette(scene["location"], scene["emotion"])
    image = Image.new("RGB", (width, height), sky)
    draw = ImageDraw.Draw(image)
    # Soft vertical sky gradient.
    top = tuple(int(sky.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    bottom = tuple(int(_shade(sky, -28).lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    for y in range(height):
        t = y / height
        color = tuple(int(top[k] * (1 - t) + bottom[k] * t) for k in range(3))
        draw.line((0, y, width, y), fill=color)
    # Stylized block-world skyline and location cues.
    draw.ellipse((width - 155, 110, width - 45, 220), fill="#F6D98A")
    for i in range(7):
        bx = i * 120 - 35
        bh = 170 + (i * 47 % 180)
        draw.rectangle((bx, 600 - bh, bx + 105, 600), fill=_shade(accent, -12))
        for wx in range(bx + 18, bx + 90, 34):
            for wy in range(620 - bh, 580, 52):
                draw.rectangle((wx, wy, wx + 13, wy + 20), fill="#D9E7F2")
    # Floor and simple location-specific landmarks.
    draw.rectangle((0, 920, width, height), fill=ground)
    loc = scene["location"].lower()
    if any(x in loc for x in ("escuela", "instituto", "colegio", "school")):
        draw.rectangle((230, 430, 490, 920), fill="#E8E5DC")
        draw.rectangle((285, 520, 435, 920), fill="#7A91A7")
        for x in (260, 440):
            draw.rectangle((x, 560, x + 24, 670), fill="#A9D7E8")
    elif any(x in loc for x in ("casa", "habit", "home", "room")):
        draw.rectangle((150, 500, 570, 920), fill="#D7C1A9")
        draw.rectangle((220, 590, 365, 760), fill="#9BC8DA")
        draw.rectangle((410, 740, 555, 920), fill="#805C4D")
    elif any(x in loc for x in ("parque", "bosque", "park", "forest")):
        for x in (100, 580):
            draw.rectangle((x - 12, 590, x + 12, 940), fill="#76533A")
            draw.rectangle((x - 85, 470, x + 85, 650), fill="#4B936B")
    draw.rectangle((0, 908, width, 930), fill=_shade(ground, -16))
    selected = [c for c in characters if c["name"] in scene["characters"]][:3]
    if not selected:
        selected = characters[:2]
    n = len(selected)
    centers = [int(width * (i + 1) / (n + 1)) for i in range(n)]
    scale = 1.18 if n == 2 else (1.0 if n == 3 else 1.28)
    for i, (profile, cx) in enumerate(zip(selected, centers)):
        _draw_avatar(draw, profile, cx, 1150, scale, scene["emotion"], scene_index + i)
    # Cinematic vignette, kept subtle so the blocky avatars stay legible.
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle((0, 0, width, 120), fill=(10, 15, 30, 22))
    od.rectangle((0, 1110, width, height), fill=(10, 15, 30, 24))
    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


def _episode_script(state: dict, episode: dict, duration: int):
    chars = state["characters"]
    by_name = {c["name"]: c for c in chars}
    media_dir = Path(state["_media_dir"])
    media_dir.mkdir(parents=True, exist_ok=True)
    scenes = []
    for i, scene in enumerate(episode["scenes"], 1):
        token = f"visualframe{_alpha(i)}"
        render_scene(media_dir / f"{token}.png", chars, scene, i)
        visual_desc = "; ".join(
            f'{c["name"]}: blocky avatar, {c["skin"]} skin, {c["hair"]} hair, {c["shirt"]} shirt, '
            f'{c["pants"]} trousers, {c["accessory"]} accessory'
            for c in (by_name[n] for n in scene["characters"] if n in by_name)
        )
        prompt = (
            f"Original blocky sandbox-game avatar scene, vertical cinematic composition. "
            f"Recurring character designs: {visual_desc}. Action: {scene['action']}. "
            f"Location: {scene['location']}. Emotion: {scene['emotion']}. "
            "Keep the exact same avatar designs, no logos, no text."
        )
        scenes.append({
            "speaker": scene["speaker"], "narration": scene["narration"],
            "search_query": token, "image_prompt": prompt, "emphasis": [], "emoji": "",
        })
    data = {
        "topic": f"{state['title']} - Capítulo {episode['number']}",
        "title": f"{state['title']} | Capítulo {episode['number']}: {episode['title']}",
        "hook_text": episode["title"][:32],
        "cast": [chars[0]["name"], chars[1]["name"]],
        "scenes": scenes,
        "description": (
            f"{episode['description']}\n\nSerie: {state['title']} — Capítulo {episode['number']} de "
            f"{len(state['episodes'])}. Sigue la historia para no perderte el próximo capítulo."
        ),
        "hashtags": ["#roblox", "#mininovela", "#historias", "#capitulos"],
        "tags": ["historias Roblox", "mininovela", "roleplay", "serie por capítulos"],
        "category": "entertainment",
    }
    script = normalize(data, data["topic"], "dialogue", "es")
    script.style = "dialogue"
    return script


def _alpha(number: int) -> str:
    """Stable alphabetic suffix used to match each scene to its own local PNG."""
    out = ""
    n = number
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(97 + rem) + out
    return out



def _confirmed_destinations(result: Result, settings: Settings) -> tuple[bool, dict]:
    """Return true only when every configured destination confirms a real post or schedule.

    Cross-post receipts are persisted in metadata.json, so a retry can recognize a platform
    that succeeded on an earlier run even when this invocation did not post there again.
    """
    receipts = {}
    if result.folder:
        meta_path = result.folder / "metadata.json"
        try:
            receipts = json.loads(meta_path.read_text(encoding="utf-8")).get("published") or {}
        except (OSError, ValueError, TypeError):
            receipts = {}
    receipts.update(result.posts or {})
    destinations = list(dict.fromkeys(settings.publish_to or ["youtube"]))
    for destination in destinations:
        if destination == "youtube":
            if result.status not in ("uploaded", "scheduled") or not result.youtube_id:
                return False, receipts
            continue
        post = receipts.get(destination) or {}
        # "submitted" only means an external relay accepted the job, not that it was published.
        if post.get("status") not in ("posted", "scheduled") or not post.get("id"):
            return False, receipts
    return bool(destinations), receipts

def make_next_episode(settings: Settings, *, episode_count: int = 5, duration: int = 55,
                      upload: bool = True, progress=None) -> tuple[Result, dict, bool]:
    """Generate a season if needed, render the next unpublished episode and advance only after upload."""
    episode_count = max(3, min(10, int(episode_count)))
    duration = max(35, min(90, int(duration)))
    planner = Studio(settings)
    state, state_path = _load_or_create(planner, settings, episode_count, duration)
    index = int(state.get("next_episode", 1)) - 1
    if index >= len(state["episodes"]):
        state, state_path = _load_or_create(planner, settings, episode_count, duration)
        index = int(state.get("next_episode", 1)) - 1
    episode = state["episodes"][index]
    media_dir = settings.data_path / "roblox_series" / state["series_id"] / f"episode-{index + 1:02d}-media"
    state["_media_dir"] = str(media_dir)
    script = _episode_script(state, episode, duration)
    episode_settings = settings.with_overrides(
        target_seconds=duration, visual_sources=["local"], media_dir=str(media_dir),
        background_video="", caption_position="lower", caption_style="bold",
        end_cta="Sigue la historia mañana",
    )
    producer = Studio(episode_settings, progress=progress)
    try:
        result = producer.make(script=script, upload=upload)
    finally:
        state.pop("_media_dir", None)
        shutil.rmtree(media_dir, ignore_errors=True)
    confirmed, receipts = _confirmed_destinations(result, settings) if upload and result.ok else (False, {})
    published = bool(upload and result.ok and confirmed)
    if published:
        state.setdefault("published", {})[str(episode["number"])] = {
            "status": result.status, "youtube_id": result.youtube_id or "",
            "published_at": now_iso(),
            "destinations": receipts,
        }
        state["next_episode"] = index + 2
        _save_state(state_path, state)
    elif not upload:
        _save_state(state_path, state)
    return result, state, published
