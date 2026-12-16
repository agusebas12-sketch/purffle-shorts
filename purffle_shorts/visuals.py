"""Local ComfyUI image-generation adapter for original series production assets.

The adapter talks only to a ComfyUI instance on the local machine by default. It accepts
an API-format workflow exported by the operator, injects prompts into selected text nodes,
and saves generated PNGs into the production pack. It never uploads or publishes.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import ipaddress
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, ImageOps, UnidentifiedImageError


class VisualGenerationError(ValueError):
    """Invalid visual manifest, workflow, local server or generated asset."""


def _local_server(url: str, allow_remote: bool) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise VisualGenerationError("Servidor ComfyUI: usa una URL HTTP(S) válida.")
    host = parsed.hostname.lower()
    local = host in {"localhost", "127.0.0.1", "::1"}
    if not local:
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
    if not local and not allow_remote:
        raise VisualGenerationError(
            "Por seguridad y para evitar costes, solo se permiten servidores locales. "
            "Usa --allow-remote únicamente si controlas el servidor."
        )
    return url.rstrip("/")


def _safe_output(root: Path, relative: str) -> Path:
    base = root.resolve()
    target = (base / relative).resolve()
    if target == base or base not in target.parents:
        raise VisualGenerationError("La ruta de salida del recurso escapa del paquete de producción.")
    if target.suffix.lower() != ".png":
        raise VisualGenerationError("Los recursos visuales deben guardarse como PNG.")
    return target


def _safe_reference(root: Path, relative: str) -> Path:
    """Resolve an in-package PNG/JPEG reference without treating it as an output file."""
    if not isinstance(relative, str) or not relative.strip():
        raise VisualGenerationError("La ruta de referencia debe ser una cadena relativa no vacía.")
    base = root.resolve()
    candidate = base / relative
    if candidate.is_symlink():
        raise VisualGenerationError("La imagen de referencia no puede ser un enlace simbólico.")
    target = candidate.resolve()
    if target == base or base not in target.parents:
        raise VisualGenerationError("La imagen de referencia escapa de la carpeta de producción.")
    if target.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise VisualGenerationError("La imagen de referencia debe ser PNG o JPEG.")
    return target


def _new_output(root: Path, relative: str) -> Path:
    """Return a safe destination only when it does not already contain an asset."""
    target = _safe_output(root, relative)
    if target.exists():
        raise VisualGenerationError(
            f"El destino ya existe y está protegido contra sobrescritura: {target}. "
            "Aprueba o archiva el recurso existente antes de elegir otra ruta."
        )
    return target


def _assets(data: dict, *, allow_empty: bool = False) -> list[dict]:
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise VisualGenerationError("Se requiere asset-manifest schema_version=1.")
    result = []
    for group in ("characters", "scenes"):
        entries = data.get(group, [])
        if not isinstance(entries, list):
            raise VisualGenerationError(f"{group} debe ser una lista.")
        for item in entries:
            if not isinstance(item, dict):
                raise VisualGenerationError("Entrada de recurso no válida.")
            if item.get("status") == "generated":
                continue
            prompt, path = item.get("prompt"), item.get("suggested_path")
            if not isinstance(prompt, str) or not prompt.strip() or not isinstance(path, str):
                raise VisualGenerationError("Cada recurso necesita prompt y suggested_path.")
            result.append({"asset_id": str(item.get("asset_id", path)), "kind": str(item.get("kind", "")), "prompt": prompt, "path": path})
    if not result and not allow_empty:
        raise VisualGenerationError("No hay recursos pendientes en el manifiesto.")
    return result


def _motion_required_paths(motion: dict) -> set[str]:
    """Collect every image path consumed by the motion renderer, including facial variants."""
    scenes = motion.get("scenes") if isinstance(motion, dict) else None
    if not isinstance(scenes, list) or not scenes:
        raise VisualGenerationError("motion-manifest.json debe contener una lista de escenas no vacía.")
    required: set[str] = set()
    for scene_index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise VisualGenerationError(f"Escena {scene_index} no válida en motion-manifest.json.")
        background = scene.get("background")
        if not isinstance(background, str) or not background.strip():
            raise VisualGenerationError(f"Falta el fondo de la escena {scene_index}.")
        required.add(background)
        layers = scene.get("layers", [])
        if not isinstance(layers, list):
            raise VisualGenerationError(f"Capas no válidas en escena {scene_index}.")
        for layer_index, layer in enumerate(layers, 1):
            if not isinstance(layer, dict):
                raise VisualGenerationError(f"Capa {layer_index} no válida en escena {scene_index}.")
            sprite = layer.get("sprite")
            if not isinstance(sprite, str) or not sprite.strip():
                raise VisualGenerationError(f"Falta el sprite de la capa {layer_index} en escena {scene_index}.")
            required.add(sprite)
            variants = layer.get("variants", {})
            if not isinstance(variants, dict):
                raise VisualGenerationError(f"Variantes no válidas en capa {layer_index} de escena {scene_index}.")
            for state, relative in variants.items():
                if not isinstance(state, str) or not state.strip() or not isinstance(relative, str) or not relative.strip():
                    raise VisualGenerationError(f"Ruta de variante no válida en capa {layer_index} de escena {scene_index}.")
                required.add(relative)
    return required



def preview_cloudflare_visual_assets(manifest_path: str | Path) -> list[dict[str, str]]:
    """List exactly the pending Cloudflare assets selected for production, without network or quota use."""
    manifest_path_obj = Path(manifest_path).expanduser().resolve()
    root = manifest_path_obj.parent
    try:
        manifest = json.loads(manifest_path_obj.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VisualGenerationError(f"No se pudo leer asset-manifest.json: {exc}") from exc
    assets = _assets(manifest, allow_empty=True)
    motion_path = root / "motion-manifest.json"
    if motion_path.is_file():
        try:
            motion = json.loads(motion_path.read_text(encoding="utf-8"))
            required_paths = _motion_required_paths(motion)
            entries_by_path = {
                entry.get("suggested_path"): entry
                for group in ("characters", "scenes")
                for entry in manifest.get(group, [])
                if isinstance(entry, dict) and isinstance(entry.get("suggested_path"), str)
            }
            # Include reference-image dependencies recursively. A sprite may depend on
            # a model sheet, while an acting pose depends on that sprite.
            reference_paths = set()
            changed = True
            while changed:
                changed = False
                for relative in tuple(required_paths):
                    entry = entries_by_path.get(relative)
                    if entry is None:
                        continue
                    reference = entry.get("reference_image")
                    if reference is None and entry.get("kind") == "transparent_character_sprite":
                        character_id = entry.get("character_id")
                        reference = next((
                            candidate.get("suggested_path")
                            for candidate in manifest.get("characters", [])
                            if isinstance(candidate, dict)
                            and candidate.get("kind") == "character_reference"
                            and candidate.get("character_id") == character_id
                        ), None)
                    if reference is None:
                        continue
                    if not isinstance(reference, str) or not reference.strip():
                        raise VisualGenerationError(
                            f"La referencia de imagen de {entry.get('asset_id', relative)} no es válida."
                        )
                    _safe_reference(root, reference)
                    reference_paths.add(reference)
                    if reference not in required_paths:
                        required_paths.add(reference)
                        changed = True
            pending_paths = {asset["path"] for asset in assets}
            # Validate every motion reference before quota reservation or network calls.
            # A path marked generated but missing on disk must not silently skip generation.
            missing_paths = []
            for relative in required_paths:
                output = (
                    _safe_reference(root, relative)
                    if relative in reference_paths else _safe_output(root, relative)
                )
                if not output.is_file() and relative not in pending_paths:
                    missing_paths.append(relative)
            if missing_paths:
                sample = ", ".join(sorted(missing_paths)[:5])
                raise VisualGenerationError(
                    "El motion-manifest referencia recursos ausentes del asset-manifest "
                    "o marcados como generados pero inexistentes: " + sample
                )
            assets = [asset for asset in assets if asset["path"] in required_paths]
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            raise VisualGenerationError(f"No se pudo leer motion-manifest.json: {exc}") from exc
    else:
        # Select every non-reference asset, then add only the reference images
        # those selected assets actually depend on.
        required_paths = {
            asset["path"] for asset in assets if asset["kind"] != "character_reference"
        }
        entries_by_path = {
            entry.get("suggested_path"): entry
            for group in ("characters", "scenes")
            for entry in manifest.get(group, [])
            if isinstance(entry, dict) and isinstance(entry.get("suggested_path"), str)
        }
        reference_paths = set()
        changed = True
        while changed:
            changed = False
            for relative in tuple(required_paths):
                entry = entries_by_path.get(relative)
                if entry is None:
                    continue
                reference = entry.get("reference_image")
                if reference is None and entry.get("kind") == "transparent_character_sprite":
                    character_id = entry.get("character_id")
                    reference = next((
                        candidate.get("suggested_path")
                        for candidate in manifest.get("characters", [])
                        if isinstance(candidate, dict)
                        and candidate.get("kind") == "character_reference"
                        and candidate.get("character_id") == character_id
                    ), None)
                if reference is None:
                    continue
                if not isinstance(reference, str) or not reference.strip():
                    raise VisualGenerationError(
                        f"La referencia de imagen de {entry.get('asset_id', relative)} no es válida."
                    )
                _safe_reference(root, reference)
                reference_paths.add(reference)
                if reference not in required_paths:
                    required_paths.add(reference)
                    changed = True
        pending_paths = {asset["path"] for asset in assets}
        missing_paths = [
            relative for relative in required_paths
            if not (
                _safe_reference(root, relative) if relative in reference_paths
                else _safe_output(root, relative)
            ).is_file() and relative not in pending_paths
        ]
        if missing_paths:
            sample = ", ".join(sorted(missing_paths)[:5])
            raise VisualGenerationError(
                "Faltan imágenes de referencia declaradas o archivos del paquete: " + sample
            )
        assets = [asset for asset in assets if asset["path"] in required_paths]
    preview = []
    for asset in assets:
        _safe_output(root, asset["path"])
        preview.append({
            "asset_id": asset["asset_id"],
            "kind": asset["kind"],
            "path": asset["path"],
        })
    return preview


def _inject_prompt(workflow: dict, positive_node: str, negative_node: str, prompt: str,
                   negative_prompt: str) -> dict:
    if not isinstance(workflow, dict) or not workflow:
        raise VisualGenerationError("El workflow debe ser un JSON API de ComfyUI no vacío.")
    result = copy.deepcopy(workflow)
    for node_id, text in ((positive_node, prompt), (negative_node, negative_prompt)):
        node = result.get(str(node_id))
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            raise VisualGenerationError(f"No existe el nodo de texto {node_id} en el workflow.")
        if "text" not in node["inputs"]:
            raise VisualGenerationError(f"El nodo {node_id} no contiene inputs.text.")
        node["inputs"]["text"] = text
    return result


def generate_visual_assets(
    manifest_path: str | Path,
    workflow_path: str | Path,
    server: str = "http://127.0.0.1:8188",
    positive_node: str = "6",
    negative_node: str = "7",
    negative_prompt: str = "text, watermark, logo, low quality, malformed anatomy, extra limbs",
    timeout: int = 900,
    poll_interval: float = 2.0,
    allow_remote: bool = False,
    session=requests,
    sleep=time.sleep,
) -> list[Path]:
    """Generate pending asset-manifest images with a locally hosted ComfyUI workflow."""
    root = Path(manifest_path).expanduser().resolve().parent
    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        workflow = json.loads(Path(workflow_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VisualGenerationError(f"No se pudo leer el manifiesto/workflow JSON: {exc}") from exc
    assets = _assets(manifest)
    base_url = _local_server(server, allow_remote)
    # Check every destination before the first request so an existing/approved PNG
    # cannot be overwritten and a later collision cannot leave a partial batch.
    outputs = {asset["path"]: _new_output(root, asset["path"]) for asset in assets}
    generated: list[Path] = []
    for asset in assets:
        output = outputs[asset["path"]]
        output.parent.mkdir(parents=True, exist_ok=True)
        payload = _inject_prompt(workflow, positive_node, negative_node, asset["prompt"], negative_prompt)
        try:
            response = session.post(f"{base_url}/prompt", json={"prompt": payload}, timeout=30)
            response.raise_for_status()
            prompt_id = response.json().get("prompt_id")
            if not isinstance(prompt_id, str) or not prompt_id:
                raise VisualGenerationError("ComfyUI no devolvió prompt_id.")
            deadline = time.monotonic() + timeout
            history = None
            while time.monotonic() < deadline:
                sleep(poll_interval)
                check = session.get(f"{base_url}/history/{prompt_id}", timeout=30)
                check.raise_for_status()
                history = check.json().get(prompt_id)
                if history and history.get("outputs"):
                    break
            else:
                raise VisualGenerationError(f"Tiempo agotado generando {asset['asset_id']}.")
            images = [
                image for node in history.get("outputs", {}).values()
                for image in node.get("images", [])
                if isinstance(image, dict) and image.get("filename")
            ]
            if not images:
                raise VisualGenerationError(f"ComfyUI terminó {asset['asset_id']} sin imagen de salida.")
            image_info = images[0]
            download = session.get(
                f"{base_url}/view",
                params={"filename": image_info["filename"], "subfolder": image_info.get("subfolder", ""),
                        "type": image_info.get("type", "output")},
                timeout=60,
            )
            download.raise_for_status()
            output.write_bytes(download.content)
            try:
                with Image.open(output) as image:
                    image.verify()
            except (UnidentifiedImageError, OSError) as exc:
                output.unlink(missing_ok=True)
                raise VisualGenerationError("ComfyUI devolvió un archivo que no es una imagen válida.") from exc
            generated.append(output)
            # Persist completion so a later run does not regenerate the same asset.
            for group in ("characters", "scenes"):
                for entry in manifest.get(group, []):
                    if isinstance(entry, dict) and entry.get("suggested_path") == asset["path"]:
                        entry["status"] = "generated"
                        entry["generated_path"] = asset["path"]
                        entry["provenance"] = "generated_with_comfyui"
                        break
            manifest_path_obj = Path(manifest_path).expanduser().resolve()
            temporary_manifest = manifest_path_obj.with_name(manifest_path_obj.name + ".tmp")
            temporary_manifest.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            temporary_manifest.replace(manifest_path_obj)
        except requests.RequestException as exc:
            raise VisualGenerationError(
                f"No se pudo completar la generación local de {asset['asset_id']}: {exc}"
            ) from exc
    return generated



def _cloudflare_sprite_prompt(prompt: str, kind: str) -> str:
    if kind == "transparent_character_sprite":
        return (
            prompt.replace("transparent background", "solid magenta chroma-key background").rstrip() +
            " Isolated full-body character, centered, complete silhouette. "
            "Use a perfectly flat, uniform pure magenta chroma-key background "
            "(RGB 255, 0, 255), no shadows, no gradients, no scenery, no props "
            "outside the character. Do not use magenta in the character design."
        )
    if kind == "scene_keyframe":
        prompt = re.sub(r"\s+Characters:\s*[^.]*?\s+Location:\s*", " Location: ", prompt)
        return prompt.rstrip() + " Empty environment background plate only; no people, no characters, no figures. Vertical portrait 9:16 composition for a mobile anime short."
    return prompt.rstrip() + " Vertical portrait 9:16 composition for a mobile anime short."


def _remove_magenta_key(image: Image.Image) -> Image.Image:
    """Convert a generated magenta screen into transparency for character cut-outs."""
    rgba = image.convert("RGBA")
    pixels = rgba.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            red, green, blue, alpha = pixels[x, y]
            # Key only highly saturated magenta pixels; preserve skin, hair and clothing.
            if red > 145 and blue > 145 and green < 115 and abs(red - blue) < 100:
                pixels[x, y] = (red, green, blue, 0)
    return rgba


def generate_cloudflare_visual_assets(
    manifest_path: str | Path,
    *,
    account_id: str | None = None,
    api_token: str | None = None,
    model: str = "@cf/black-forest-labs/flux-1-schnell",
    max_assets: int = 10,
    session=requests,
) -> list[Path]:
    """Generate artwork through Cloudflare Workers AI, with a conservative local daily cap."""
    account_id = account_id or os.getenv("CLOUDFLARE_ACCOUNT_ID")
    api_token = api_token or os.getenv("CLOUDFLARE_API_TOKEN")
    if not account_id or not api_token:
        raise VisualGenerationError(
            "Faltan CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN. "
            "Usa un token de Cloudflare con permiso Workers AI:Run."
        )
    if not isinstance(max_assets, int) or not 1 <= max_assets <= 10:
        raise VisualGenerationError("El límite gratuito por día debe estar entre 1 y 10 imágenes.")
    if model != "@cf/black-forest-labs/flux-1-schnell":
        raise VisualGenerationError("Para mantener el consumo gratuito, solo se permite FLUX.1 Schnell.")
    manifest_path_obj = Path(manifest_path).expanduser().resolve()
    root = manifest_path_obj.parent
    try:
        manifest = json.loads(manifest_path_obj.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VisualGenerationError(f"No se pudo leer asset-manifest.json: {exc}") from exc
    assets = _assets(manifest, allow_empty=True)
    motion_path = root / "motion-manifest.json"
    if motion_path.is_file():
        try:
            motion = json.loads(motion_path.read_text(encoding="utf-8"))
            required_paths = _motion_required_paths(motion)
            declared = {
                item.get("suggested_path"): item
                for group in ("characters", "scenes")
                for item in manifest.get(group, [])
                if isinstance(item, dict) and isinstance(item.get("suggested_path"), str)
            }
            missing_paths = []
            for relative in required_paths:
                output = _safe_output(root, relative)
                item = declared.get(relative)
                if item is None or (
                    item.get("status") == "generated" and not output.is_file()
                ):
                    missing_paths.append(relative)
            if missing_paths:
                sample = ", ".join(sorted(missing_paths)[:5])
                raise VisualGenerationError(
                    "El motion-manifest referencia recursos ausentes del asset-manifest "
                    "o marcados como generados pero inexistentes: " + sample
                )
            assets = [asset for asset in assets if asset["path"] in required_paths]
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            raise VisualGenerationError(f"No se pudo leer motion-manifest.json para elegir recursos: {exc}") from exc
    else:
        assets = [asset for asset in assets if asset["kind"] != "character_reference"]
    # Validate every destination before reading or reserving the daily usage ledger.
    # Existing artwork is immutable by default, even if a stale manifest says "needed".
    for asset in assets:
        _new_output(root, asset["path"])
    if not assets:
        return []
    ledger = Path.home() / ".purffle" / "cloudflare-ai-usage.json"
    today = datetime.now(timezone.utc).date().isoformat()
    usage = {"date": today, "generated": 0}
    try:
        saved = json.loads(ledger.read_text(encoding="utf-8"))
        if saved.get("date") == today:
            usage = saved
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    if usage.get("generated", 0) + len(assets) > max_assets:
        raise VisualGenerationError(
            f"Límite de seguridad diario: quedan {max(0, max_assets - usage.get('generated', 0))} "
            f"imágenes de {max_assets}. No se envió ninguna solicitud."
        )
    endpoint = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{model}"
    )
    generated: list[Path] = []
    for asset in assets:
        # Reserve usage before the network call so failed/retried requests cannot bypass the cap.
        usage["date"] = today
        usage["generated"] = usage.get("generated", 0) + 1
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(json.dumps(usage, indent=2) + "\n", encoding="utf-8")
        output = _safe_output(root, asset["path"])
        output.parent.mkdir(parents=True, exist_ok=True)
        prompt = _cloudflare_sprite_prompt(asset["prompt"], asset["kind"])
        seed = int.from_bytes(hashlib.sha256(asset["asset_id"].encode("utf-8")).digest()[:4], "big")
        try:
            response = session.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_token}"},
                json={"prompt": prompt[:2048], "steps": 4, "seed": seed},
                timeout=180,
            )
            response.raise_for_status()
            content_type = response.headers.get("content-type", "") if hasattr(response, "headers") else ""
            if content_type.startswith("image/"):
                image_bytes = response.content
            else:
                payload = response.json()
                image_b64 = payload.get("result", {}).get("image") or payload.get("image")
                if not isinstance(image_b64, str):
                    raise VisualGenerationError("Cloudflare no devolvió el campo result.image.")
                image_bytes = base64.b64decode(image_b64, validate=True)
            with Image.open(__import__("io").BytesIO(image_bytes)) as source:
                source.verify()
            with Image.open(__import__("io").BytesIO(image_bytes)) as source:
                image = source.convert("RGBA")
            if asset["kind"] == "transparent_character_sprite":
                image = _remove_magenta_key(image)
                if image.getchannel("A").getextrema()[0] == 255:
                    raise VisualGenerationError(
                        f"No se detectó el fondo magenta del sprite {asset['asset_id']}; "
                        "se conserva el manifiesto sin marcarlo como generado."
                    )
                bounds = image.getchannel("A").getbbox()
                if bounds is None:
                    raise VisualGenerationError(f"El sprite {asset['asset_id']} quedó completamente transparente.")
                image = ImageOps.expand(image.crop(bounds), border=8, fill=(0, 0, 0, 0))
            elif asset["kind"] == "scene_keyframe":
                image = ImageOps.fit(
                    image.convert("RGB"), (720, 1280), method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.5),
                ).convert("RGBA")
            image.save(output, format="PNG")
        except requests.RequestException as exc:
            raise VisualGenerationError(
                f"Cloudflare no pudo generar {asset['asset_id']}: {exc}"
            ) from exc
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            output.unlink(missing_ok=True)
            if isinstance(exc, VisualGenerationError):
                raise
            raise VisualGenerationError(f"Respuesta de imagen no válida para {asset['asset_id']}: {exc}") from exc
        generated.append(output)
        for group in ("characters", "scenes"):
            for entry in manifest.get(group, []):
                if isinstance(entry, dict) and entry.get("suggested_path") == asset["path"]:
                    entry["status"] = "generated"
                    entry["generated_path"] = asset["path"]
                    entry["provenance"] = "generated_with_cloudflare_workers_ai"
                    break
        temporary = manifest_path_obj.with_name(manifest_path_obj.name + ".tmp")
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(manifest_path_obj)
    return generated
