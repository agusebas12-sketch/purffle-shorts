"""Local Dream Android image-generation adapter for Purffle.

The adapter talks only to Local Dream's loopback HTTP API. The app must be open
with a model loaded on the same Android device. It never downloads models,
contacts a hosted provider, uploads or publishes.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageOps


class LocalDreamError(ValueError):
    """Raised when the on-device Local Dream provider cannot complete safely."""


DEFAULT_SERVER = "http://127.0.0.1:8081"
DEFAULT_WIDTH = 384
DEFAULT_HEIGHT = 672
MAX_REFERENCE_IMAGE_BYTES = 12 * 1024 * 1024
SCHEDULERS = {
    "dpm", "dpm_karras", "dpm_sde", "dpm_sde_karras",
    "euler_a", "euler_a_karras", "eulera", "euler",
    "euler_karras", "lcm",
}


def _localdream_server(server: str) -> str:
    """Accept loopback only; Local Dream binds to 127.0.0.1 by design."""
    from urllib.parse import urlparse

    parsed = urlparse(server)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise LocalDreamError(
            "Local Dream solo admite su API local en 127.0.0.1; no se permiten servidores remotos."
        )
    if parsed.port not in {None, 8081}:
        raise LocalDreamError("La API local de Local Dream usa el puerto 8081.")
    return "http://127.0.0.1:8081"



def _compact_localdream_prompt(prompt: str, kind: str) -> str:
    """Remove redundant production-pack boilerplate while retaining shot/character specifics."""
    value = prompt.strip()
    value = re.sub(
        r"^original 2D anime-inspired illustration(?: expressive linework, cinematic framing, controlled cel shading)?\s*",
        "",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(
        r"Estética anime original, personajes consistentes, iluminación cinematográfica, sin texto ni marcas de agua\.?",
        "",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(r"\s+Characters:\s*[^.]*?\s+Location:\s*", " Location: ", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+Maintain original character model consistency\.?", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+Avoid:.*$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+Diseño anime original\.?", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+", " ", value).strip(" .")
    if kind == "transparent_character_sprite":
        value = re.sub(
            r"Full-body isolated character cut-out,?|neutral standing pose,?|transparent background,?|solid magenta background,?|"
            r"clean silhouette,?|no text,?|preserve exact model-sheet design\.?",
            "",
            value,
            flags=re.IGNORECASE,
        )
        value = re.sub(r"\s+", " ", value).strip(" ,.")
        suffix = (
            "Full-body anime character, centered neutral standing pose, complete silhouette, "
            "flat pure magenta background RGB 255 0 255, no shadows, no scenery, no text."
        )
    elif kind == "transparent_character_pose":
        suffix = (
            "Full-body anime character in a clear expressive pose, match reference face, hair and outfit, "
            "clean readable silhouette, pure magenta background RGB 255 0 255, no scenery, text or extra people."
        )
    elif kind == "scene_keyframe":
        suffix = (
            "Original 2D anime background, cinematic cel shading, empty environment only, "
            "no people, no characters, no text, vertical 9:16."
        )
    elif kind == "character_reference":
        suffix = (
            "Professional 2D anime character turnaround model sheet, same character shown "
            "front view, side view and three-quarter view, consistent face, hair, outfit and "
            "body proportions in every view, clean ink line art, flat cel colors, plain light "
            "background, no labels, no text."
        )
    else:
        suffix = "Original 2D anime illustration, vertical 9:16, no text."
    return (value + ". " + suffix).strip()



def _load_reference_image(root: Path, relative: str) -> str:
    """Load a confined PNG/JPEG reference and encode it for Local Dream img2img."""
    if not isinstance(relative, str) or not relative.strip():
        raise LocalDreamError("reference_image debe ser una ruta relativa no vacía.")
    base = root.resolve()
    candidate = base / relative
    if candidate.is_symlink():
        raise LocalDreamError(f"La imagen de referencia no existe o sale del paquete: {relative}")
    path = candidate.resolve()
    if base not in path.parents or not path.is_file():
        raise LocalDreamError(f"La imagen de referencia no existe o sale del paquete: {relative}")
    if path.stat().st_size > MAX_REFERENCE_IMAGE_BYTES:
        raise LocalDreamError(
            f"La imagen de referencia supera el límite de {MAX_REFERENCE_IMAGE_BYTES // (1024 * 1024)} MiB."
        )
    try:
        with Image.open(path) as source:
            if source.format not in {"PNG", "JPEG"}:
                raise LocalDreamError("La imagen de referencia debe ser PNG o JPEG.")
            source.verify()
        with Image.open(path) as source:
            normalized = source.convert("RGB")
            buffer = io.BytesIO()
            normalized.save(buffer, format="PNG", optimize=True)
    except (OSError, ValueError) as exc:
        if isinstance(exc, LocalDreamError):
            raise
        raise LocalDreamError(f"No se pudo leer la imagen de referencia {relative}: {exc}") from exc
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _validate_denoise_strength(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.1 <= float(value) <= 1.0:
        raise LocalDreamError("denoise_strength debe estar entre 0.1 y 1.0.")
    return float(value)


def _validate_settings(width: int, height: int, steps: int, cfg: float, scheduler: str) -> None:
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (width, height, steps)):
        raise LocalDreamError("Ancho, alto y steps deben ser enteros.")
    if not (160 <= width <= 1024 and 160 <= height <= 1024):
        raise LocalDreamError("Local Dream: ancho y alto deben estar entre 160 y 1024 px.")
    if width % 8 or height % 8:
        raise LocalDreamError("Local Dream SD1.5 requiere ancho y alto múltiplos de 8.")
    if not 1 <= steps <= 50:
        raise LocalDreamError("Local Dream: steps debe estar entre 1 y 50.")
    if isinstance(cfg, bool) or not isinstance(cfg, (int, float)) or not 0.1 <= float(cfg) <= 20:
        raise LocalDreamError("Local Dream: CFG debe estar entre 0.1 y 20.")
    if not isinstance(scheduler, str) or scheduler not in SCHEDULERS:
        raise LocalDreamError(f"Scheduler no admitido por Local Dream: {scheduler}.")


def _events(response: Any):
    """Parse Server-Sent Events without requiring an additional dependency."""
    event_name = "message"
    data_lines: list[str] = []
    for raw in response.iter_lines(decode_unicode=True):
        if raw is None:
            continue
        line = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        if not line:
            if data_lines:
                yield event_name, "\n".join(data_lines)
            event_name, data_lines = "message", []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event_name = line[6:].strip() or "message"
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    if data_lines:
        yield event_name, "\n".join(data_lines)


def _decode_rgb(payload: dict) -> Image.Image:
    encoded = payload.get("image")
    width, height, channels = payload.get("width"), payload.get("height"), payload.get("channels", 3)
    if not isinstance(encoded, str):
        raise LocalDreamError("Local Dream no devolvió la imagen final en base64.")
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (width, height, channels)):
        raise LocalDreamError("Local Dream devolvió dimensiones/canales no válidos.")
    if width < 1 or height < 1 or channels != 3 or width > 4096 or height > 4096:
        raise LocalDreamError("Local Dream devolvió dimensiones o formato RGB no admitidos.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise LocalDreamError("La imagen base64 de Local Dream está dañada.") from exc
    if len(raw) != width * height * channels:
        raise LocalDreamError("El tamaño de los píxeles RGB no coincide con las dimensiones declaradas.")
    return Image.frombytes("RGB", (width, height), raw)


def _request_image(
    session: Any,
    base_url: str,
    *,
    prompt: str,
    negative_prompt: str,
    seed: int,
    width: int,
    height: int,
    steps: int,
    cfg: float,
    scheduler: str,
    use_opencl: bool,
    timeout: int,
    reference_image: str | None = None,
    denoise_strength: float = 0.55,
) -> tuple[Image.Image, dict]:
    token_response = session.post(
        f"{base_url}/tokenize", json={"prompt": prompt}, timeout=30,
        proxies={"http": None, "https": None},
    )
    token_response.raise_for_status()
    token_data = token_response.json()
    count, maximum = token_data.get("count"), token_data.get("max_length", 77)
    if not isinstance(count, int) or not isinstance(maximum, int):
        raise LocalDreamError("Local Dream devolvió un recuento de tokens no válido.")
    if count > maximum:
        raise LocalDreamError(
            f"Prompt demasiado largo para Local Dream: {count}/{maximum} tokens CLIP. "
            "Acorta el prompt; no se ha generado ninguna imagen."
        )

    request_payload = {
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "steps": steps,
            "cfg": float(cfg),
            "seed": seed,
            "scheduler": scheduler,
            "width": width,
            "height": height,
            "use_opencl": bool(use_opencl),
            "show_diffusion_process": False,
        }
    if reference_image is not None:
        request_payload["image"] = reference_image
        request_payload["denoise_strength"] = _validate_denoise_strength(denoise_strength)
    response = session.post(
        f"{base_url}/generate",
        json=request_payload,
        timeout=timeout,
        stream=True,
        proxies={"http": None, "https": None},
    )
    response.raise_for_status()
    completed = None
    errors = []
    for event_name, raw_data in _events(response):
        try:
            event = json.loads(raw_data)
        except json.JSONDecodeError as exc:
            raise LocalDreamError("Local Dream devolvió un evento SSE JSON no válido.") from exc
        kind = event.get("type", event_name)
        if kind == "error" or event_name == "error":
            errors.append(str(event.get("message", "error desconocido")))
        elif kind == "complete" or event_name == "complete":
            completed = event
    if errors:
        raise LocalDreamError("Local Dream no pudo generar la imagen: " + "; ".join(errors))
    if completed is None:
        raise LocalDreamError("Local Dream cerró el flujo sin un evento complete.")
    return _decode_rgb(completed), completed



def approve_localdream_assets(manifest_path: str | Path, asset_ids: list[str]) -> list[str]:
    """Approve only reviewed Local Dream assets whose current file still matches its recorded hash."""
    manifest_file = Path(manifest_path).expanduser().resolve()
    if not isinstance(asset_ids, list) or not asset_ids or any(not isinstance(item, str) or not item.strip() for item in asset_ids):
        raise LocalDreamError("Indica al menos un --approve-asset-id válido.")
    requested = set(asset_ids)
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LocalDreamError(f"No se pudo leer asset-manifest.json: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise LocalDreamError("Se requiere asset-manifest schema_version=1.")
    matched: dict[str, dict] = {}
    for group in ("characters", "scenes"):
        entries = manifest.get(group, [])
        if not isinstance(entries, list):
            raise LocalDreamError(f"{group} debe ser una lista.")
        for entry in entries:
            if isinstance(entry, dict) and entry.get("asset_id", entry.get("suggested_path")) in requested:
                matched[str(entry.get("asset_id", entry.get("suggested_path")))] = entry
    missing = requested - set(matched)
    if missing:
        raise LocalDreamError("No existen estos asset_id: " + ", ".join(sorted(missing)))
    for asset_id, entry in matched.items():
        if entry.get("provenance") != "generated_with_localdream_android":
            raise LocalDreamError(f"{asset_id} no es un recurso generado por Local Dream.")
        if entry.get("approval_status") not in {"pending_review", "approved"}:
            raise LocalDreamError(f"{asset_id} no está pendiente de revisión.")
        relative = entry.get("generated_path")
        if not isinstance(relative, str):
            raise LocalDreamError(f"{asset_id} no tiene generated_path.")
        path = (manifest_file.parent / relative).resolve()
        if manifest_file.parent.resolve() not in path.parents or not path.is_file():
            raise LocalDreamError(f"El archivo de {asset_id} no existe o sale del paquete.")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry.get("sha256"):
            raise LocalDreamError(f"El hash de {asset_id} cambió; no se puede aprobar este archivo.")
        with Image.open(path) as image:
            image.verify()
        entry["approval_status"] = "approved"
        entry["approved_at"] = datetime.now(timezone.utc).isoformat()
    temporary = manifest_file.with_name(manifest_file.name + ".tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(manifest_file)
    return sorted(requested)

def generate_localdream_visual_assets(
    manifest_path: str | Path,
    *,
    server: str = DEFAULT_SERVER,
    negative_prompt: str = "worst quality, low quality, blurry, malformed anatomy, extra limbs, text, watermark, logo",
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    steps: int = 20,
    cfg: float = 7.0,
    scheduler: str = "dpm_karras",
    use_opencl: bool = False,
    timeout: int = 900,
    session=requests,
) -> list[Path]:
    """Generate pending assets through Local Dream on the same Android device."""
    from .visuals import VisualGenerationError, _new_output, preview_cloudflare_visual_assets

    _validate_settings(width, height, steps, cfg, scheduler)
    base_url = _localdream_server(server)
    manifest_file = Path(manifest_path).expanduser().resolve()
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LocalDreamError(f"No se pudo leer asset-manifest.json: {exc}") from exc

    try:
        selected = preview_cloudflare_visual_assets(manifest_file)
    except VisualGenerationError as exc:
        raise LocalDreamError(str(exc)) from exc
    if not selected:
        return []
    by_path = {
        item["suggested_path"]: item
        for group in ("characters", "scenes")
        for item in manifest.get(group, [])
        if isinstance(item, dict) and isinstance(item.get("suggested_path"), str)
    }
    reference_by_character = {
        item.get("character_id"): item.get("suggested_path")
        for item in manifest.get("characters", [])
        if isinstance(item, dict)
        and item.get("kind") == "character_reference"
        and isinstance(item.get("character_id"), str)
        and isinstance(item.get("suggested_path"), str)
    }
    assets = []
    for item in selected:
        asset = by_path.get(item["path"])
        if asset is None:
            raise LocalDreamError(f"El recurso {item['path']} no está declarado en el manifiesto.")
        assets.append({
            "asset_id": str(asset.get("asset_id", item["path"])),
            "kind": str(asset.get("kind", "")),
            "prompt": str(asset["prompt"]),
            "path": str(asset["suggested_path"]),
            "reference_image": asset.get("reference_image") or (
                reference_by_character.get(asset.get("character_id"))
                if asset.get("kind") == "transparent_character_sprite" else None
            ),
            "denoise_strength": asset.get("denoise_strength", 0.55),
            "entry": asset,
        })

    # Check every destination before the first local request, so a partial batch
    # cannot overwrite or silently replace any existing/approved art.
    try:
        outputs = {asset["path"]: _new_output(manifest_file.parent, asset["path"]) for asset in assets}
    except VisualGenerationError as exc:
        raise LocalDreamError(str(exc)) from exc
    generated: list[Path] = []
    for asset in assets:
        prompt = _compact_localdream_prompt(asset["prompt"], asset["kind"])[:4096]
        seed = int.from_bytes(hashlib.sha256(asset["asset_id"].encode("utf-8")).digest()[:4], "big")
        reference_payload = None
        if asset["reference_image"] is not None:
            reference_payload = _load_reference_image(manifest_file.parent, asset["reference_image"])
            _validate_denoise_strength(asset["denoise_strength"])
        if asset["kind"] == "transparent_character_pose" and reference_payload is None:
            raise LocalDreamError(f"La pose {asset['asset_id']} necesita un sprite de referencia img2img.")
        try:
            image, result = _request_image(
                session, base_url, prompt=prompt, negative_prompt=negative_prompt,
                seed=seed, width=width, height=height, steps=steps, cfg=cfg,
                scheduler=scheduler, use_opencl=use_opencl, timeout=timeout,
                reference_image=reference_payload, denoise_strength=asset["denoise_strength"],
            )
        except requests.RequestException as exc:
            raise LocalDreamError(
                f"No se pudo conectar con Local Dream para {asset['asset_id']}: {exc}. "
                "Abre la app y espera a que el modelo termine de cargar."
            ) from exc
        output = outputs[asset["path"]]
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            if asset["kind"] == "transparent_character_sprite":
                from .visuals import _remove_magenta_key

                image = _remove_magenta_key(image)
                if image.getchannel("A").getextrema()[0] == 255:
                    raise LocalDreamError(
                        f"No se detectó el fondo magenta del sprite {asset['asset_id']}; "
                        "el recurso no se marcará como generado."
                    )
                bounds = image.getchannel("A").getbbox()
                if bounds is None:
                    raise LocalDreamError(f"El sprite {asset['asset_id']} quedó transparente.")
                image = ImageOps.expand(image.crop(bounds), border=8, fill=(0, 0, 0, 0))
            elif asset["kind"] == "transparent_character_pose":
                from .visuals import _remove_magenta_key

                if not isinstance(asset["reference_image"], str) or not asset["reference_image"]:
                    raise LocalDreamError(f"La pose {asset['asset_id']} necesita un sprite de referencia.")
                image = _remove_magenta_key(image)
                if image.getchannel("A").getextrema()[0] == 255:
                    raise LocalDreamError(f"No se detectó el fondo magenta de la pose {asset['asset_id']}.")
                bounds = image.getchannel("A").getbbox()
                if bounds is None:
                    raise LocalDreamError(f"La pose {asset['asset_id']} quedó completamente transparente.")
                image = image.crop(bounds)
                reference_path = (manifest_file.parent / asset["reference_image"]).resolve()
                with Image.open(reference_path) as reference:
                    target_size = reference.size
                fit_scale = min(target_size[0] / image.width, target_size[1] / image.height)
                fitted_size = (
                    max(1, round(image.width * fit_scale)),
                    max(1, round(image.height * fit_scale)),
                )
                image = image.resize(fitted_size, Image.Resampling.LANCZOS)
                canvas = Image.new("RGBA", target_size, (0, 0, 0, 0))
                canvas.alpha_composite(
                    image,
                    ((target_size[0] - image.width) // 2, target_size[1] - image.height),
                )
                image = canvas
            elif asset["kind"] == "scene_keyframe":
                image = ImageOps.fit(
                    image.convert("RGB"), (720, 1280), method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.5),
                ).convert("RGBA")
            image.save(output, format="PNG")
            digest = hashlib.sha256(output.read_bytes()).hexdigest()
        except Exception:
            output.unlink(missing_ok=True)
            raise

        entry = asset["entry"]
        entry.update({
            "status": "generated",
            "generated_path": asset["path"],
            "provenance": "generated_with_localdream_android",
            "approval_status": "pending_review",
            "sha256": digest,
            "dimensions": {"width": image.width, "height": image.height},
            "generation": {
                "provider": "localdream",
                "model": "model-selected-in-localdream-app",
                "prompt": prompt,
                "negative_prompt": negative_prompt,
                "seed": seed,
                "steps": steps,
                "cfg": float(cfg),
                "scheduler": scheduler,
                "requested_width": width,
                "requested_height": height,
                "use_opencl": bool(use_opencl),
                "reference_image": asset["reference_image"],
                "denoise_strength": asset["denoise_strength"] if asset["reference_image"] else None,
                "generation_mode": "img2img" if asset["reference_image"] else "txt2img",
                "generation_time_ms": result.get("generation_time_ms"),
                "generated_at": datetime.now(timezone.utc).isoformat(),
            },
        })
        temporary = manifest_file.with_name(manifest_file.name + ".tmp")
        try:
            temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporary.replace(manifest_file)
        except OSError:
            temporary.unlink(missing_ok=True)
            output.unlink(missing_ok=True)
            raise
        generated.append(output)
    return generated
