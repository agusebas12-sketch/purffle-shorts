import json
from pathlib import Path

import pytest

from purffle_shorts.visuals import (
    VisualGenerationError,
    _inject_prompt,
    _local_server,
    _safe_output,
    generate_visual_assets,
)


def test_comfyui_server_is_local_by_default():
    assert _local_server("http://127.0.0.1:8188", False) == "http://127.0.0.1:8188"
    with pytest.raises(VisualGenerationError, match="servidores locales"):
        _local_server("https://example.com", False)


def test_remote_comfyui_requires_explicit_opt_in():
    assert _local_server("https://example.com", True) == "https://example.com"


def test_output_path_cannot_escape_manifest_directory(tmp_path: Path):
    with pytest.raises(VisualGenerationError, match="escapa"):
        _safe_output(tmp_path, "../outside.png")


def test_workflow_prompt_injection_does_not_mutate_template():
    template = {
        "6": {"inputs": {"text": "old positive"}},
        "7": {"inputs": {"text": "old negative"}},
    }
    changed = _inject_prompt(template, "6", "7", "new scene", "bad anatomy")
    assert changed["6"]["inputs"]["text"] == "new scene"
    assert changed["7"]["inputs"]["text"] == "bad anatomy"
    assert template["6"]["inputs"]["text"] == "old positive"


def test_generate_assets_uses_comfyui_api_and_saves_png(tmp_path: Path):
    import io

    from PIL import Image

    manifest = {
        "schema_version": 1,
        "characters": [{"asset_id": "hero", "prompt": "original anime hero", "suggested_path": "assets/hero.png"}],
        "scenes": [],
    }
    (tmp_path / "assets.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "workflow.json").write_text(json.dumps({
        "6": {"inputs": {"text": ""}}, "7": {"inputs": {"text": ""}},
    }), encoding="utf-8")
    image_bytes = io.BytesIO()
    Image.new("RGBA", (16, 16), (20, 40, 60, 255)).save(image_bytes, format="PNG")

    class Response:
        def __init__(self, data=None, content=b""):
            self.data, self.content = data or {}, content

        def raise_for_status(self):
            return None

        def json(self):
            return self.data

    class Session:
        def __init__(self):
            self.workflow = None

        def post(self, url, json, timeout):
            self.workflow = json["prompt"]
            return Response({"prompt_id": "job-1"})

        def get(self, url, params=None, timeout=None):
            if "/history/" in url:
                return Response({"job-1": {"outputs": {"9": {"images": [
                    {"filename": "result.png", "subfolder": "", "type": "output"}
                ]}}}})
            return Response(content=image_bytes.getvalue())

    session = Session()
    paths = generate_visual_assets(
        tmp_path / "assets.json", tmp_path / "workflow.json", session=session, sleep=lambda _: None
    )
    assert paths == [tmp_path / "assets/hero.png"]
    assert paths[0].is_file()
    assert session.workflow["6"]["inputs"]["text"] == "original anime hero"
    saved_manifest = json.loads((tmp_path / "assets.json").read_text(encoding="utf-8"))
    assert saved_manifest["characters"][0]["status"] == "generated"
    assert saved_manifest["characters"][0]["generated_path"] == "assets/hero.png"
    with pytest.raises(VisualGenerationError, match="No hay recursos pendientes"):
        generate_visual_assets(
            tmp_path / "assets.json", tmp_path / "workflow.json", session=session, sleep=lambda _: None
        )
