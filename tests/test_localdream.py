import base64
import json
from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.localdream import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    _localdream_server,
    _validate_settings,
    approve_localdream_assets,
    generate_localdream_visual_assets,
)
from purffle_shorts.visuals import VisualGenerationError


def test_localdream_server_is_loopback_only():
    assert _localdream_server("http://127.0.0.1:8081") == "http://127.0.0.1:8081"
    assert _localdream_server("http://localhost:8081") == "http://127.0.0.1:8081"
    with pytest.raises(VisualGenerationError, match="servidores remotos"):
        _localdream_server("https://example.com:8081")
    with pytest.raises(VisualGenerationError, match="puerto 8081"):
        _localdream_server("http://127.0.0.1:8188")


def test_localdream_settings_validate_sd15_dimensions_and_scheduler():
    _validate_settings(DEFAULT_WIDTH, DEFAULT_HEIGHT, 20, 7.0, "dpm_karras")
    with pytest.raises(VisualGenerationError, match="múltiplos de 8"):
        _validate_settings(385, 672, 20, 7.0, "dpm_karras")
    with pytest.raises(VisualGenerationError, match="Scheduler"):
        _validate_settings(384, 672, 20, 7.0, "unknown")


class Response:
    def __init__(self, *, data=None, lines=None):
        self.data = data or {}
        self.lines = lines or []

    def raise_for_status(self):
        return None

    def json(self):
        return self.data

    def iter_lines(self, decode_unicode=True):
        return iter(self.lines)


class Session:
    def __init__(self, rgb=(20, 40, 60), *, token_count=12, fail=False):
        self.rgb = rgb
        self.token_count = token_count
        self.fail = fail
        self.calls = []
        self.prompt_payloads = []

    def post(self, url, json, timeout, **kwargs):
        self.calls.append(url)
        if url.endswith("/tokenize"):
            self.prompt_payloads.append(json)
            return Response(data={"count": self.token_count, "max_length": 77})
        self.prompt_payloads.append(json)
        if self.fail:
            lines = ['event: error', 'data: {"type":"error","message":"runtime unavailable"}', ""]
        else:
            width, height = json["width"], json["height"]
            raw = bytes(self.rgb) * (width * height)
            payload = {
                "type": "complete",
                "image": base64.b64encode(raw).decode("ascii"),
                "width": width,
                "height": height,
                "channels": 3,
                "seed": json["seed"],
                "generation_time_ms": 1234,
            }
            lines = ["event: complete", "data: " + json_module_dumps(payload), ""]
        return Response(lines=lines)


def json_module_dumps(payload):
    return json.dumps(payload)


def make_manifest(tmp_path: Path, *, kind="scene_keyframe"):
    manifest = {
        "schema_version": 1,
        "characters": [],
        "scenes": [{
            "asset_id": "scene-001",
            "kind": kind,
            "prompt": "empty anime workshop background",
            "suggested_path": "assets/scene-001.png",
        }],
    }
    path = tmp_path / "asset-manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_localdream_generation_decodes_sse_rgb_and_records_pending_approval(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    session = Session()
    result = generate_localdream_visual_assets(manifest_path, session=session)

    assert result == [tmp_path / "assets/scene-001.png"]
    with Image.open(result[0]) as image:
        assert image.size == (720, 1280)
        assert image.mode == "RGBA"
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = saved["scenes"][0]
    assert entry["status"] == "generated"
    assert entry["approval_status"] == "pending_review"
    assert entry["provenance"] == "generated_with_localdream_android"
    assert len(entry["sha256"]) == 64
    assert entry["generation"]["provider"] == "localdream"
    assert entry["generation"]["scheduler"] == "dpm_karras"
    assert session.calls == [
        "http://127.0.0.1:8081/tokenize",
        "http://127.0.0.1:8081/generate",
    ]
    assert session.prompt_payloads[-1]["width"] == DEFAULT_WIDTH
    assert session.prompt_payloads[-1]["height"] == DEFAULT_HEIGHT


def test_localdream_rejects_overlong_prompt_before_generation(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    session = Session(token_count=78)
    with pytest.raises(VisualGenerationError, match="78/77"):
        generate_localdream_visual_assets(manifest_path, session=session)
    assert session.calls == ["http://127.0.0.1:8081/tokenize"]
    assert not (tmp_path / "assets/scene-001.png").exists()


def test_localdream_reports_sse_runtime_errors_and_preserves_manifest(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    original = manifest_path.read_text(encoding="utf-8")
    with pytest.raises(VisualGenerationError, match="runtime unavailable"):
        generate_localdream_visual_assets(manifest_path, session=Session(fail=True))
    assert manifest_path.read_text(encoding="utf-8") == original
    assert not (tmp_path / "assets/scene-001.png").exists()


def test_localdream_refuses_to_overwrite_existing_art(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    output = tmp_path / "assets/scene-001.png"
    output.parent.mkdir()
    Image.new("RGB", (8, 8), "red").save(output)
    with pytest.raises(VisualGenerationError, match="protegido contra sobrescritura"):
        generate_localdream_visual_assets(manifest_path, session=Session())


def test_localdream_asset_approval_verifies_hash_and_marks_approved(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    output = tmp_path / "assets/scene-001.png"
    output.parent.mkdir()
    Image.new("RGB", (720, 1280), "navy").save(output)
    import hashlib

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["scenes"][0].update({
        "status": "generated",
        "generated_path": "assets/scene-001.png",
        "provenance": "generated_with_localdream_android",
        "approval_status": "pending_review",
        "sha256": digest,
    })
    manifest_path.write_text(json.dumps(data), encoding="utf-8")

    assert approve_localdream_assets(manifest_path, ["scene-001"]) == ["scene-001"]
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert saved["scenes"][0]["approval_status"] == "approved"
    assert saved["scenes"][0]["approved_at"]


def test_localdream_asset_approval_rejects_modified_file(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    output = tmp_path / "assets/scene-001.png"
    output.parent.mkdir()
    Image.new("RGB", (16, 16), "navy").save(output)
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["scenes"][0].update({
        "status": "generated",
        "generated_path": "assets/scene-001.png",
        "provenance": "generated_with_localdream_android",
        "approval_status": "pending_review",
        "sha256": "0" * 64,
    })
    manifest_path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(VisualGenerationError, match="hash"):
        approve_localdream_assets(manifest_path, ["scene-001"])
