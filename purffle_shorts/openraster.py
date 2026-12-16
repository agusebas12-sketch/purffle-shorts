"""Safe, offline import of layered OpenRaster character artwork.

The importer preserves each visible/hidden paint layer as a transparent PNG
and records its canvas placement. It deliberately does not guess rig joints:
parent links, pivots, and attachment points remain explicit authoring data.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from PIL import Image

_MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
_MAX_UNPACKED_BYTES = 256 * 1024 * 1024
_MAX_CANVAS_SIDE = 4096
_MAX_LAYERS = 64
_MAX_LAYER_PIXELS = 16 * 1024 * 1024
_MAX_TOTAL_PIXELS = 32 * 1024 * 1024


class OpenRasterImportError(ValueError):
    """Invalid or unsafe OpenRaster character artwork."""


def _safe_member(name: str) -> str:
    if not name or "\\" in name or "\x00" in name:
        raise OpenRasterImportError("El archivo ORA contiene una ruta interna no segura.")
    path = PurePosixPath(name)
    if (
        path.is_absolute()
        or (path.parts and ":" in path.parts[0])
        or not path.parts
        or any(part in {"", ".", ".."} for part in path.parts)
        or str(path) != name
    ):
        raise OpenRasterImportError("El archivo ORA contiene una ruta interna no segura.")
    return str(path)


def _slug(value: str, fallback: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip().lower()).strip("-_")
    return normalized[:48] or fallback


def _positive_int(value: str | None, label: str, maximum: int) -> int:
    try:
        result = int(value) if value is not None else 0
    except (TypeError, ValueError) as exc:
        raise OpenRasterImportError(f"{label} no es un entero válido.") from exc
    if not 1 <= result <= maximum:
        raise OpenRasterImportError(f"{label} debe estar entre 1 y {maximum}.")
    return result


def import_openraster(source: str | Path, destination: str | Path) -> Path:
    """Extract ORA paint layers into a new directory without overwriting files."""
    source_path = Path(source)
    target = Path(destination)
    if not source_path.is_file() or source_path.is_symlink() or source_path.suffix.lower() != ".ora":
        raise OpenRasterImportError("La entrada debe ser un archivo .ora normal y existente.")
    if target.exists() or target.is_symlink():
        raise OpenRasterImportError("El destino ya existe; el importador nunca sobrescribe paquetes.")
    if not target.parent.is_dir():
        raise OpenRasterImportError("La carpeta padre del destino debe existir.")
    try:
        archive_size = source_path.stat().st_size
        if archive_size <= 0 or archive_size > _MAX_ARCHIVE_BYTES:
            raise OpenRasterImportError("El archivo ORA supera el límite comprimido de 128 MiB.")
        with zipfile.ZipFile(source_path) as archive:
            infos = archive.infolist()
            if sum(info.file_size for info in infos) > _MAX_UNPACKED_BYTES:
                raise OpenRasterImportError("El contenido descomprimido supera 256 MiB.")
            by_name = {}
            for info in infos:
                raw_name = info.filename.rstrip("/") if info.is_dir() else info.filename
                name = _safe_member(raw_name)
                if info.is_dir():
                    continue
                if name in by_name:
                    raise OpenRasterImportError("El archivo ORA contiene nombres internos duplicados.")
                if info.file_size < 0 or info.file_size > _MAX_UNPACKED_BYTES:
                    raise OpenRasterImportError("El archivo ORA contiene una entrada demasiado grande.")
                by_name[name] = info
            if "mimetype" not in by_name or archive.read("mimetype").decode("ascii").strip() != "image/openraster":
                raise OpenRasterImportError("El archivo no declara el formato OpenRaster.")
            if "stack.xml" not in by_name:
                raise OpenRasterImportError("Falta stack.xml en el archivo ORA.")
            stack_xml = archive.read("stack.xml")
            if len(stack_xml) > 4 * 1024 * 1024:
                raise OpenRasterImportError("stack.xml supera el límite de 4 MiB.")
            root = ElementTree.fromstring(stack_xml)
            image_node = root if root.tag.endswith("image") else root.find(".//{*}image")
            if image_node is None:
                raise OpenRasterImportError("stack.xml no contiene el lienzo image.")
            width = _positive_int(image_node.get("w"), "Ancho del lienzo", _MAX_CANVAS_SIDE)
            height = _positive_int(image_node.get("h"), "Alto del lienzo", _MAX_CANVAS_SIDE)
            if width * height > _MAX_TOTAL_PIXELS:
                raise OpenRasterImportError("El lienzo ORA supera 32 megapíxeles.")
            stack = image_node.find("{*}stack")
            if stack is None:
                raise OpenRasterImportError("stack.xml no contiene la pila de capas.")
            layers = []

            def visit(parent, groups=(), group_visible=True, group_opacity=1.0):
                for child in parent:
                    tag = child.tag.rsplit("}", 1)[-1]
                    if tag == "stack":
                        group_name = child.get("name", "group")
                        visible = child.get("visibility", "visible") == "visible"
                        try:
                            opacity = float(child.get("opacity", "1"))
                        except ValueError as exc:
                            raise OpenRasterImportError("La opacidad de un grupo no es válida.") from exc
                        if not 0 <= opacity <= 1:
                            raise OpenRasterImportError("La opacidad de un grupo debe estar entre 0 y 1.")
                        visit(
                            child, groups + (_slug(group_name, "group"),),
                            group_visible and visible, group_opacity * opacity,
                        )
                    elif tag == "layer":
                        src = _safe_member(child.get("src", ""))
                        if src not in by_name:
                            raise OpenRasterImportError(f"Falta el PNG de la capa {src}.")
                        try:
                            x = int(child.get("x", "0"))
                            y = int(child.get("y", "0"))
                            opacity = float(child.get("opacity", "1"))
                        except ValueError as exc:
                            raise OpenRasterImportError("Posición u opacidad de capa no válida.") from exc
                        if not -8192 <= x <= 8192 or not -8192 <= y <= 8192:
                            raise OpenRasterImportError("La posición de una capa está fuera del rango permitido.")
                        if not 0 <= opacity <= 1:
                            raise OpenRasterImportError("La opacidad de una capa debe estar entre 0 y 1.")
                        visible = child.get("visibility", "visible") == "visible"
                        layers.append({
                            "name": child.get("name", f"layer-{len(layers)+1}"),
                            "src": src, "x": x, "y": y,
                            "opacity": opacity, "group_opacity": group_opacity,
                            "effective_opacity": opacity * group_opacity,
                            "visible": visible, "group_visible": group_visible,
                            "effective_visible": visible and group_visible,
                            "composite_op": child.get("composite-op", "svg:src-over"),
                            "groups": list(groups), "stack_order": len(layers),
                        })
                        if len(layers) > _MAX_LAYERS:
                            raise OpenRasterImportError("El paquete supera el máximo de 64 capas.")
                    else:
                        raise OpenRasterImportError(f"Elemento de pila no compatible: {tag}")

            visit(stack)
            if not layers:
                raise OpenRasterImportError("El archivo ORA no contiene capas de pintura.")
            total_pixels = 0
            exported = []
            used_names = set()
            for index, layer in enumerate(layers):
                raw = archive.read(layer["src"])
                try:
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter("error", Image.DecompressionBombWarning)
                        with Image.open(BytesIO(raw)) as opened:
                            if opened.format != "PNG":
                                raise OpenRasterImportError(f"La capa {layer['name']} no es PNG.")
                            source_width, source_height = opened.size
                            if (
                                source_width > _MAX_CANVAS_SIDE
                                or source_height > _MAX_CANVAS_SIDE
                                or source_width * source_height > _MAX_LAYER_PIXELS
                            ):
                                raise OpenRasterImportError(f"La capa {layer['name']} supera 16 megapíxeles.")
                            image = opened.convert("RGBA")
                except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                    raise OpenRasterImportError(f"No se pudo decodificar la capa {layer['name']}: {exc}") from exc
                pixels = image.width * image.height
                if image.width > _MAX_CANVAS_SIDE or image.height > _MAX_CANVAS_SIDE or pixels > _MAX_LAYER_PIXELS:
                    raise OpenRasterImportError(f"La capa {layer['name']} supera 16 megapíxeles.")
                total_pixels += pixels
                if total_pixels > _MAX_TOTAL_PIXELS:
                    raise OpenRasterImportError("Las capas decodificadas superan 32 megapíxeles.")
                alpha = image.getchannel("A")
                bounds = alpha.getbbox()
                if bounds is None:
                    raise OpenRasterImportError(f"La capa {layer['name']} está completamente transparente.")
                cropped = image.crop(bounds)
                slug = _slug(layer["name"], f"layer-{index+1:02d}")
                if slug in used_names:
                    slug = f"{slug}-{index+1}"
                used_names.add(slug)
                relative = f"parts/{index+1:02d}-{slug}.png"
                left, top, right, bottom = bounds
                exported.append({
                    "id": slug,
                    "image": relative,
                    "canvas_position": [layer["x"] + left, layer["y"] + top],
                    "size": [cropped.width, cropped.height],
                    "source_layer": layer["name"],
                    "group_path": layer["groups"],
                    "visible": layer["effective_visible"],
                    "layer_visible": layer["visible"],
                    "group_visible": layer["group_visible"],
                    "opacity": layer["opacity"],
                    "group_opacity": layer["group_opacity"],
                    "effective_opacity": layer["effective_opacity"],
                    "composite_op": layer["composite_op"],
                    "stack_order": layer["stack_order"],
                    "alpha_bounds_in_source": [left, top, right, bottom],
                })
                # Defer writes until the entire archive has passed validation.
                layer["_png"] = cropped.copy()
            parent = target.parent
            staging = Path(tempfile.mkdtemp(prefix=".purffle-ora-", dir=parent))
            try:
                (staging / "parts").mkdir()
                for layer, record in zip(layers, exported):
                    layer["_png"].save(staging / record["image"], format="PNG", optimize=True)
                manifest = {
                    "format": "purffle-character-artwork-inventory",
                    "schema_version": 1,
                    "source_file": source_path.name,
                    "canvas": {"width": width, "height": height},
                    "layer_count": len(exported),
                    "layers": exported,
                    "rig_authoring_required": [
                        "Elegir una única parte raíz y asignar parent a cada parte.",
                        "Definir pivot y attach en coordenadas locales de cada PNG.",
                        "Añadir keyframes o acciones y validar el rig antes de renderizar.",
                    ],
                }
                (staging / "artwork-inventory.json").write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                try:
                    # mkdir is atomic: a path created after the initial preflight
                    # cannot be replaced by this import.
                    target.mkdir()
                except FileExistsError as exc:
                    raise OpenRasterImportError(
                        "El destino apareció durante la importación; no se ha sobrescrito."
                    ) from exc
                try:
                    os.replace(staging / "parts", target / "parts")
                    os.replace(staging / "artwork-inventory.json", target / "artwork-inventory.json")
                except Exception:
                    shutil.rmtree(target, ignore_errors=True)
                    raise
                else:
                    shutil.rmtree(staging, ignore_errors=True)
            except Exception:
                shutil.rmtree(staging, ignore_errors=True)
                raise
    except (zipfile.BadZipFile, ElementTree.ParseError, UnicodeError, OSError, ValueError) as exc:
        if isinstance(exc, OpenRasterImportError):
            raise
        raise OpenRasterImportError(f"Archivo OpenRaster inválido: {exc}") from exc
    return target
