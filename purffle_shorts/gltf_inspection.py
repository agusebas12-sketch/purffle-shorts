"""Read-only GLB inspection for character rig, face controls and animation coverage.

This parser reads only the GLB JSON chunk. It never imports external buffers,
loads models into a renderer, modifies assets, or requires third-party packages.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any


class GLBInspectionError(ValueError):
    """Invalid or unsupported GLB container."""


_MAX_GLB_BYTES = 48 * 1024 * 1024
_MAX_JSON_BYTES = 16 * 1024 * 1024
_FACIAL_HINTS = (
    "jaw", "mouth", "lip", "viseme", "phoneme", "face", "tongue",
    "eye", "brow", "cheek", "smile", "blink",
)


def inspect_glb(path: str | Path) -> dict[str, Any]:
    """Summarize nodes, skins, morph targets and animation channels in a GLB v2."""
    source = Path(path).expanduser()
    try:
        size = source.stat().st_size
        if not source.is_file() or size < 20 or size > _MAX_GLB_BYTES:
            raise GLBInspectionError("El GLB debe existir y ocupar entre 20 bytes y 48 MiB.")
        data = source.read_bytes()
    except OSError as exc:
        raise GLBInspectionError(f"No se pudo leer el GLB: {exc}") from exc

    if data[:4] != b"glTF":
        raise GLBInspectionError("El archivo no tiene la firma GLB.")
    version, declared_size = struct.unpack_from("<II", data, 4)
    if version != 2 or declared_size != len(data):
        raise GLBInspectionError("Se requiere GLB versión 2 con longitud de cabecera correcta.")

    offset = 12
    document: dict[str, Any] | None = None
    while offset < len(data):
        if offset + 8 > len(data):
            raise GLBInspectionError("Chunk GLB truncado.")
        chunk_length, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        end = offset + chunk_length
        if end > len(data):
            raise GLBInspectionError("La longitud de un chunk GLB supera el archivo.")
        if chunk_type == 0x4E4F534A:
            if document is not None:
                raise GLBInspectionError("El GLB contiene más de un chunk JSON.")
            if chunk_length > _MAX_JSON_BYTES:
                raise GLBInspectionError("El JSON del GLB supera el límite de 16 MiB.")
            try:
                parsed = json.loads(data[offset:end].decode("utf-8").rstrip(" \\t\\r\\n\\0"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GLBInspectionError(f"El JSON del GLB no es válido: {exc}") from exc
            if not isinstance(parsed, dict):
                raise GLBInspectionError("El documento JSON del GLB debe ser un objeto.")
            document = parsed
        offset = end

    if document is None:
        raise GLBInspectionError("El GLB no contiene un chunk JSON.")

    nodes = document.get("nodes", [])
    meshes = document.get("meshes", [])
    skins = document.get("skins", [])
    animations = document.get("animations", [])
    if not all(isinstance(value, list) for value in (nodes, meshes, skins, animations)):
        raise GLBInspectionError("Las colecciones nodes, meshes, skins y animations deben ser listas.")

    node_names = [
        str(node.get("name") or f"node_{index}")
        for index, node in enumerate(nodes) if isinstance(node, dict)
    ]
    mesh_reports = []
    morph_names: list[str] = []
    for mesh_index, mesh in enumerate(meshes):
        if not isinstance(mesh, dict):
            continue
        primitives = mesh.get("primitives", [])
        target_count = max(
            (len(primitive.get("targets", [])) for primitive in primitives if isinstance(primitive, dict)),
            default=0,
        ) if isinstance(primitives, list) else 0
        extras = mesh.get("extras", {})
        names = extras.get("targetNames", []) if isinstance(extras, dict) else []
        if not isinstance(names, list):
            names = []
        clean_names = [str(name) for name in names]
        morph_names.extend(clean_names)
        mesh_reports.append({
            "index": mesh_index,
            "name": str(mesh.get("name") or f"mesh_{mesh_index}"),
            "primitive_count": len(primitives) if isinstance(primitives, list) else 0,
            "morph_target_count": target_count,
            "morph_target_names": clean_names,
        })

    skin_reports = []
    bone_names: list[str] = []
    for skin_index, skin in enumerate(skins):
        if not isinstance(skin, dict):
            continue
        joints = skin.get("joints", [])
        names = [
            node_names[index] if isinstance(index, int) and 0 <= index < len(node_names)
            else f"node_{index}"
            for index in joints if isinstance(index, int)
        ] if isinstance(joints, list) else []
        bone_names.extend(names)
        skin_reports.append({
            "index": skin_index,
            "name": str(skin.get("name") or f"skin_{skin_index}"),
            "joint_count": len(names),
            "joints": names,
        })

    animation_reports = []
    animated_nodes: set[str] = set()
    weights_channels = []
    for animation_index, animation in enumerate(animations):
        if not isinstance(animation, dict):
            continue
        samplers = animation.get("samplers", [])
        channels = animation.get("channels", [])
        channel_reports = []
        for channel in channels if isinstance(channels, list) else []:
            if not isinstance(channel, dict):
                continue
            target = channel.get("target", {})
            if not isinstance(target, dict):
                continue
            node_index = target.get("node")
            node_name = (
                node_names[node_index]
                if isinstance(node_index, int) and 0 <= node_index < len(node_names)
                else None
            )
            path_name = str(target.get("path", "unknown"))
            if node_name:
                animated_nodes.add(node_name)
            item = {"node": node_name, "path": path_name}
            channel_reports.append(item)
            if path_name == "weights":
                weights_channels.append(item)
        animation_reports.append({
            "index": animation_index,
            "name": str(animation.get("name") or f"animation_{animation_index}"),
            "channel_count": len(channel_reports),
            "channels": channel_reports,
        })

    facial_candidates = sorted({
        name for name in [*bone_names, *morph_names, *node_names]
        if any(hint in name.lower() for hint in _FACIAL_HINTS)
    })
    has_morph_targets = any(item["morph_target_count"] for item in mesh_reports)
    mouth_morph_candidates = sorted({
        name for name in morph_names
        if any(hint in name.lower() for hint in ("mouth", "lip", "viseme", "phoneme", "jaw"))
    })
    has_mouth_control = bool(mouth_morph_candidates) or has_jaw_bone
    has_face_animation = bool(weights_channels) or any(
        any(hint in (item["node"] or "").lower() for hint in _FACIAL_HINTS)
        for report in animation_reports for item in report["channels"]
    )
    has_jaw_bone = any("jaw" in name.lower() for name in bone_names)

    return {
        "schema_version": 1,
        "file": source.name,
        "file_bytes": len(data),
        "node_count": len(nodes),
        "nodes": node_names,
        "meshes": mesh_reports,
        "skins": skin_reports,
        "animations": animation_reports,
        "facial_controls": {
            "morph_target_names": sorted(set(morph_names)),
            "facial_name_candidates": facial_candidates,
            "has_morph_targets": has_morph_targets,\n            "mouth_morph_candidates": mouth_morph_candidates,
            "has_jaw_bone_candidate": has_jaw_bone,
            "has_face_animation_channel": has_face_animation,
            "weights_animation_channels": weights_channels,
            "requires_visual_confirmation": True,
        },
        "assessment": {
            "body_rig_present": bool(skin_reports),
            "body_animation_present": bool(animations),
            "lip_sync_ready": has_mouth_control,
            "lip_sync_note": (
                "Hay controles faciales candidatos; falta comprobarlos visualmente y mapear visemas."
                if has_morph_targets or has_jaw_bone
                else "No se detectó blendshape facial ni hueso jaw por nombre. Hace falta inspeccionar o ampliar el rig."
            ),
            "phoneme_alignment_present": False,
        },
        "limitations": [
            "El informe analiza metadatos GLB; no demuestra que la boca se deforme correctamente.",
            "Los nombres de huesos o morph targets son indicios, no una validación visual.",
            "La alineación fonema/visema debe medirse desde el audio o producirse con un alineador; no se infiere aquí.",
        ],
    }
