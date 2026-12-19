"""Provider-neutral inventory of audiovisual production capabilities.

This module is deliberately read-only: it never starts providers, makes network
requests, downloads models, reserves quota, generates media, or publishes.
"""
from __future__ import annotations

import importlib.util
import shutil
from collections.abc import Callable
from typing import Any


def _tool_available(name: str, which: Callable[[str], str | None]) -> bool:
    return bool(which(name))


def _module_available(name: str, find_spec: Callable[[str], Any]) -> bool:
    try:
        return find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def capability_report(
    *,
    which: Callable[[str], str | None] = shutil.which,
    find_spec: Callable[[str], Any] = importlib.util.find_spec,
) -> dict[str, Any]:
    """Describe implemented paths and their real prerequisites without probing services."""
    runtime = {
        "ffmpeg": _tool_available("ffmpeg", which),
        "ffprobe": _tool_available("ffprobe", which),
        "pillow": _module_available("PIL", find_spec),
    }
    media_stack = runtime["ffmpeg"] and runtime["ffprobe"]
    motion_stack = runtime["ffmpeg"] and runtime["pillow"]

    capabilities = [
        {
            "id": "source_media_assembly",
            "category": "video_assembly",
            "method": "assemble_existing_media",
            "execution": "local_offline",
            "status": "ready" if media_stack else "blocked_missing_runtime",
            "available": media_stack,
            "requires": ["FFmpeg", "FFprobe", "local source media"],
            "inputs": ["video/audio/image files", "scene timing"],
            "outputs": ["validated MP4"],
            "cost": "no_provider_fee",
            "approval": "human_review_before_publication",
            "limitations": ["Does not create missing footage or imagery."],
        },
        {
            "id": "still_image_camera_motion",
            "category": "2d_animation",
            "method": "still_image_with_camera_motion",
            "execution": "local_offline",
            "status": "ready" if motion_stack else "blocked_missing_runtime",
            "available": motion_stack,
            "requires": ["Pillow", "FFmpeg", "approved still images"],
            "inputs": ["background and/or still image", "camera keyframes"],
            "outputs": ["animated video frames", "MP4"],
            "cost": "no_provider_fee",
            "approval": "source_asset_approval_and_human_review",
            "limitations": ["Moves the image/camera; it does not create natural body acting."],
        },
        {
            "id": "layered_2d_rig_animation",
            "category": "2d_animation",
            "method": "authored_layered_2d_rig",
            "execution": "local_offline",
            "status": "ready" if motion_stack else "blocked_missing_runtime",
            "available": motion_stack,
            "requires": ["Pillow", "FFmpeg", "transparent body-part artwork", "authored pivots and attachment points"],
            "inputs": ["2D rig manifest", "layer images", "keyframes/actions"],
            "outputs": ["animated video frames", "MP4"],
            "cost": "no_provider_fee",
            "approval": "source_asset_approval_and_human_review",
            "limitations": [
                "Rigging and acting curves are authored, not inferred automatically.",
                "Current implementation is basic 2D articulation, not full natural-body performance.",
            ],
        },
        {
            "id": "dialogue_scene_render",
            "category": "audiovisual_scene",
            "method": "dialogue_audio_plus_motion_scene",
            "execution": "local_offline",
            "status": "implemented_requires_authored_assets",
            "available": None,
            "requires": ["scene/audio/motion manifests", "speaker-specific mouth rigs", "voice engine", "FFmpeg", "FFprobe"],
            "inputs": ["dialogue with speaker IDs", "voice configuration", "motion manifest", "approved artwork"],
            "outputs": ["timed dialogue audio", "scene MP4"],
            "cost": "depends_on_selected_voice_engine",
            "approval": "voice_asset_approval_and_human_review",
            "limitations": [
                "Lip sync is approximate text-timed visemes, not phoneme-aligned.",
                "Each speaker needs its own authored mouth rig and variants.",
            ],
        },
        {
            "id": "local_image_generation",
            "category": "image_generation",
            "method": "local_dream_loopback",
            "execution": "local_android",
            "status": "optional_external_runtime_not_probed",
            "available": None,
            "requires": ["Local Dream Android app", "compatible model loaded", "loopback API on 127.0.0.1:8081"],
            "inputs": ["asset manifest", "prompt", "optional character reference"],
            "outputs": ["PNG assets with provenance and pending approval"],
            "cost": "no_hosted_provider_fee; device_resources_required",
            "approval": "explicit_generation_and_per_asset_creator_approval",
            "limitations": ["This inventory does not test the app, model compatibility, speed, memory or output quality."],
        },
        {
            "id": "local_comfyui_generation",
            "category": "image_generation",
            "method": "comfyui_workflow",
            "execution": "local_or_explicitly_allowed_remote",
            "status": "optional_external_runtime_not_probed",
            "available": None,
            "requires": ["ComfyUI server", "API-format workflow", "compatible model already installed"],
            "inputs": ["asset manifest", "workflow", "prompts"],
            "outputs": ["PNG assets"],
            "cost": "no_provider_fee_if_local; remote_cost_unknown",
            "approval": "explicit_provider_selection_and_asset_review",
            "limitations": ["The repository does not supply or download a model; remote hosts require explicit opt-in."],
        },
        {
            "id": "godot_android_rigged_3d",
            "category": "rigged_3d_rendering",
            "method": "godot_android_glb_renderer",
            "execution": "local_android_gpu",
            "status": "experimental_separate_pull_request",
            "available": False,
            "requires": ["Godot Android renderer app", "existing rigged GLB", "existing animation", "FFmpeg", "FFprobe"],
            "inputs": ["GLB model", "animation", "camera/scene settings"],
            "outputs": ["rendered frames", "MP4"],
            "cost": "no_provider_fee; device_resources_required",
            "approval": "real_device_visual_and_thermal_review",
            "limitations": [
                "Bridge is not part of this base branch yet (PR #92).",
                "Consumes existing rigs and animations; does not generate characters or acting.",
                "Sustained performance and visual quality remain unapproved.",
            ],
        },
        {
            "id": "hosted_video_generation",
            "category": "generative_video",
            "method": "hosted_video_provider",
            "execution": "remote",
            "status": "experimental_disabled_not_production_ready",
            "available": False,
            "requires": ["provider credentials", "explicit per-run approval", "verified cost/quota cap"],
            "inputs": ["shot prompt", "approved references", "duration/aspect ratio"],
            "outputs": ["provider-generated video, if a live request succeeds"],
            "cost": "may_be_paid_or_quota_limited",
            "approval": "explicit_per_run_and_cost_limit",
            "limitations": [
                "Mock tests do not prove live generation quality or capacity.",
                "No remote provider is enabled by this capability inventory.",
                "PR #90 is experimental and must not be treated as a free default path.",
            ],
        },
    ]
    return {
        "schema_version": 1,
        "mode": "read_only_no_provider_probes",
        "runtime": runtime,
        "capabilities": capabilities,
        "policy": {
            "default_execution": "local_offline",
            "remote_generation": "disabled_without_explicit_approval",
            "model_downloads": "never_automatic",
            "publication": "explicit_human_approval_required",
            "quality_claims": "require_representative_render_and_human_review",
        },
    }



_METHOD_ASSETS = {
    "source_media_assembly": ("source_media",),
    "still_image_camera_motion": ("approved_still",),
    "layered_2d_rig_animation": ("approved_2d_rig",),
    "dialogue_scene_render": ("scene_manifests", "speaker_mouth_rigs", "voice_engine"),
    "local_image_generation": ("generation_approval",),
    "local_comfyui_generation": ("provider_approval",),
    "godot_android_rigged_3d": ("rigged_glb", "animation_clip"),
    "hosted_video_generation": ("remote_generation_approval", "cost_limit_approval"),
}


def plan_visual_method(
    shot: dict[str, Any],
    *,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Choose a preferred method only when its runtime and required assets are confirmed.

    This deterministic planner is side-effect free. It never starts a provider
    or treats unknown/unprobed availability as permission to execute.
    """
    if not isinstance(shot, dict):
        raise ValueError("shot must be an object")
    preferred = shot.get("preferred_methods")
    assets = shot.get("assets", {})
    if not isinstance(preferred, list) or not preferred:
        raise ValueError("preferred_methods must be a non-empty list")
    if any(not isinstance(item, str) or item not in _METHOD_ASSETS for item in preferred):
        raise ValueError("preferred_methods contains an unknown method")
    if len(set(preferred)) != len(preferred):
        raise ValueError("preferred_methods must not contain duplicates")
    if not isinstance(assets, dict) or any(
        not isinstance(key, str) or not isinstance(value, bool)
        for key, value in assets.items()
    ):
        raise ValueError("assets must map asset names to boolean availability")

    inventory = report if report is not None else capability_report()
    entries = {item["id"]: item for item in inventory["capabilities"]}
    rejected = []
    for method in preferred:
        entry = entries.get(method)
        if entry is None:
            rejected.append({"method": method, "reason": "not_in_capability_inventory"})
            continue
        if entry.get("available") is not True:
            reason = (
                "availability_not_verified"
                if entry.get("available") is None
                else "capability_unavailable"
            )
            rejected.append({
                "method": method,
                "reason": reason,
                "status": entry.get("status", "unknown"),
            })
            continue
        missing = [
            name for name in _METHOD_ASSETS[method]
            if assets.get(name) is not True
        ]
        if missing:
            rejected.append({
                "method": method,
                "reason": "required_assets_not_confirmed",
                "missing_assets": missing,
            })
            continue
        return {
            "status": "planned",
            "selected_method": method,
            "execution": entry["execution"],
            "required_assets": list(_METHOD_ASSETS[method]),
            "rejected_preferences": rejected,
            "side_effects": [],
            "message": "Method selected from verified local capabilities; no generation was started.",
        }
    return {
        "status": "blocked",
        "selected_method": None,
        "execution": None,
        "required_assets": [],
        "rejected_preferences": rejected,
        "side_effects": [],
        "message": "No preferred method has both verified runtime availability and confirmed required assets.",
    }
