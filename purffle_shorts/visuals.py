"""Local ComfyUI image-generation adapter for original series production assets.

The adapter talks only to a ComfyUI instance on the local machine by default. It accepts
an API-format workflow exported by the operator, injects prompts into selected text nodes,
and saves generated PNGs into the production pack. It never uploads or publishes.
"""
from __future__ import annotations

import copy
import ipaddress
import json
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError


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


def _assets(data: dict) -> list[dict]:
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
            result.append({"asset_id": str(item.get("asset_id", path)), "prompt": prompt, "path": path})
    if not result:
        raise VisualGenerationError("No hay recursos pendientes en el manifiesto.")
    return result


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
    generated: list[Path] = []
    for asset in assets:
        output = _safe_output(root, asset["path"])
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
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8"
            )
            temporary_manifest.replace(manifest_path_obj)
        except requests.RequestException as exc:
            raise VisualGenerationError(
                f"No se pudo completar la generación local de {asset['asset_id']}: {exc}"
            ) from exc
    return generated
