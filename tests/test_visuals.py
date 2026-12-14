import json
from pathlib import Path

import pytest

from purffle_shorts.visuals import (
    VisualGenerationError,
    _inject_prompt,
    _local_server,
    _safe_output,
    generate_visual_assets,
    preview_cloudflare_visual_assets,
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


def test_cloudflare_generation_saves_png_and_keys_sprite_background(tmp_path: Path, monkeypatch):
    import base64
    import io

    from PIL import Image

    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    manifest = {
        "schema_version": 1,
        "characters": [{
            "asset_id": "mara-sprite", "kind": "transparent_character_sprite",
            "prompt": "anime character on isolated background", "suggested_path": "assets/mara.png",
        }],
        "scenes": [{
            "asset_id": "scene-1", "kind": "scene_keyframe",
            "prompt": "anime workshop", "suggested_path": "assets/scene.png",
        }],
    }
    manifest_path = tmp_path / "production" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    class Response:
        headers = {"content-type": "application/json"}

        def __init__(self, image):
            self.payload = {"result": {"image": base64.b64encode(image).decode("ascii")}}

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    class Session:
        def __init__(self):
            self.prompts = []

        def post(self, url, headers, json, timeout):
            self.prompts.append(json["prompt"])
            canvas = Image.new("RGB", (16, 16), (255, 0, 255))
            for x in range(5, 11):
                for y in range(4, 13):
                    canvas.putpixel((x, y), (20, 40, 90))
            buffer = io.BytesIO()
            canvas.save(buffer, format="PNG")
            return Response(buffer.getvalue())

    session = Session()
    result = generate_cloudflare_visual_assets(
        manifest_path, account_id="account", api_token="secret", session=session
    )
    assert [path.name for path in result] == ["mara.png", "scene.png"]
    with Image.open(result[0]) as sprite:
        assert sprite.mode == "RGBA"
        assert sprite.getpixel((0, 0))[3] == 0
        assert sprite.getpixel((8, 8))[3] == 255
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    with Image.open(result[1]) as background:
        assert background.size == (720, 1280)
    assert saved["characters"][0]["status"] == "generated"
    assert saved["scenes"][0]["provenance"] == "generated_with_cloudflare_workers_ai"
    assert "pure magenta chroma-key background" in session.prompts[0]
    assert "no people, no characters" in session.prompts[1]
    assert "Characters:" not in session.prompts[1]
    assert json.loads((tmp_path / "home/.purffle/cloudflare-ai-usage.json").read_text())["generated"] == 2


def test_cloudflare_generation_requires_credentials(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    manifest = tmp_path / "asset-manifest.json"
    manifest.write_text(json.dumps({"schema_version": 1, "characters": [], "scenes": [
        {"asset_id": "scene", "prompt": "scene", "suggested_path": "scene.png"}
    ]}), encoding="utf-8")
    with pytest.raises(VisualGenerationError, match="CLOUDFLARE_ACCOUNT_ID"):
        generate_cloudflare_visual_assets(manifest)


def test_cloudflare_generation_is_idempotent_when_no_artwork_is_pending(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    manifest = tmp_path / "asset-manifest.json"
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": [{"asset_id": "hero", "kind": "transparent_character_sprite",
                        "status": "generated", "prompt": "hero", "suggested_path": "hero.png"}],
        "scenes": [],
    }), encoding="utf-8")
    assert generate_cloudflare_visual_assets(manifest, account_id="account", api_token="token") == []



def test_cloudflare_preflight_lists_only_motion_assets_without_network_or_quota(tmp_path: Path):
    manifest = {
        "schema_version": 1,
        "characters": [
            {"asset_id": "mara-reference", "kind": "character_reference",
             "prompt": "model sheet", "suggested_path": "assets/mara-reference.png"},
            {"asset_id": "mara-sprite", "kind": "transparent_character_sprite",
             "prompt": "full body", "suggested_path": "assets/mara.png"},
            {"asset_id": "unused-sprite", "kind": "transparent_character_sprite",
             "prompt": "unused", "suggested_path": "assets/unused.png"},
        ],
        "scenes": [
            {"asset_id": "scene-1", "kind": "scene_keyframe",
             "prompt": "workshop", "suggested_path": "assets/scene.png"},
        ],
    }
    manifest_path = tmp_path / "production" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (manifest_path.parent / "motion-manifest.json").write_text(json.dumps({
        "scenes": [{
            "background": "assets/scene.png",
            "layers": [{"sprite": "assets/mara.png"}],
        }],
    }), encoding="utf-8")

    result = preview_cloudflare_visual_assets(manifest_path)

    assert [row["asset_id"] for row in result] == ["mara-sprite", "scene-1"]
    assert not (tmp_path / "home/.purffle/cloudflare-ai-usage.json").exists()
    assert not (manifest_path.parent / "assets").exists()


def test_cloudflare_preflight_rejects_motion_assets_missing_from_manifest_before_quota(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    manifest_path = tmp_path / "production" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps({
        "schema_version": 1,
        "characters": [],
        "scenes": [],
    }), encoding="utf-8")
    (manifest_path.parent / "motion-manifest.json").write_text(json.dumps({
        "scenes": [{
            "background": "assets/missing-background.png",
            "layers": [],
        }],
    }), encoding="utf-8")

    class Session:
        called = False

        def post(self, *args, **kwargs):
            self.called = True
            raise AssertionError("No debe llamarse a Cloudflare con recursos sin declarar.")

    session = Session()
    with pytest.raises(VisualGenerationError, match="recursos ausentes"):
        generate_cloudflare_visual_assets(
            manifest_path, account_id="account", api_token="token", session=session
        )

    assert session.called is False
    assert not (tmp_path / "home/.purffle/cloudflare-ai-usage.json").exists()


def test_cloudflare_preflight_rejects_generated_but_missing_motion_asset(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    manifest_path = tmp_path / "production" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps({
        "schema_version": 1,
        "characters": [],
        "scenes": [{
            "asset_id": "scene",
            "kind": "scene_keyframe",
            "status": "generated",
            "prompt": "workshop",
            "suggested_path": "assets/workshop.png",
        }],
    }), encoding="utf-8")
    (manifest_path.parent / "motion-manifest.json").write_text(json.dumps({
        "scenes": [{
            "background": "assets/workshop.png",
            "layers": [],
        }],
    }), encoding="utf-8")

    class Session:
        called = False

        def post(self, *args, **kwargs):
            self.called = True
            raise AssertionError("No debe llamarse a Cloudflare con un asset fantasma.")

    session = Session()
    with pytest.raises(VisualGenerationError, match="recursos ausentes"):
        generate_cloudflare_visual_assets(
            manifest_path, account_id="account", api_token="token", session=session
        )

    assert session.called is False
    assert not (tmp_path / "home/.purffle/cloudflare-ai-usage.json").exists()


def test_cloudflare_invalid_output_path_does_not_reserve_quota_or_call_api(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    manifest = tmp_path / "production" / "asset-manifest.json"
    manifest.parent.mkdir()
    manifest.write_text(json.dumps({
        "schema_version": 1,
        "characters": [],
        "scenes": [{
            "asset_id": "unsafe-scene", "kind": "scene_keyframe",
            "prompt": "workshop", "suggested_path": "../outside.png",
        }],
    }), encoding="utf-8")

    class Session:
        called = False

        def post(self, *args, **kwargs):
            self.called = True
            raise AssertionError("No debe llamarse a Cloudflare con una ruta inválida.")

    session = Session()
    with pytest.raises(VisualGenerationError, match="escapa"):
        generate_cloudflare_visual_assets(
            manifest, account_id="account", api_token="token", session=session
        )

    assert session.called is False
    assert not (tmp_path / "home/.purffle/cloudflare-ai-usage.json").exists()


def test_cloudflare_preflight_includes_facial_sprite_variants_without_quota(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import preview_cloudflare_visual_assets

    manifest_path = tmp_path / "production" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps({
        "schema_version": 1,
        "characters": [
            {"asset_id": "hero-base", "kind": "transparent_character_sprite",
             "prompt": "hero neutral", "suggested_path": "assets/hero.png"},
            {"asset_id": "hero-smile", "kind": "transparent_character_sprite",
             "prompt": "hero smiling", "suggested_path": "assets/hero-smile.png"},
        ],
        "scenes": [
            {"asset_id": "scene", "kind": "scene_keyframe",
             "prompt": "scene", "suggested_path": "assets/scene.png"},
        ],
    }), encoding="utf-8")
    (manifest_path.parent / "motion-manifest.json").write_text(json.dumps({
        "scenes": [{
            "background": "assets/scene.png",
            "layers": [{
                "sprite": "assets/hero.png",
                "variants": {"happy": "assets/hero-smile.png"},
                "state_keyframes": [{"at": 0, "state": "happy"}, {"at": 1, "state": "happy"}],
            }],
        }],
    }), encoding="utf-8")

    result = preview_cloudflare_visual_assets(manifest_path)

    assert {row["path"] for row in result} == {
        "assets/hero.png", "assets/hero-smile.png", "assets/scene.png",
    }
    assert not (Path.home() / ".purffle/cloudflare-ai-usage.json").exists()


def test_cloudflare_rejects_undeclared_facial_variant_before_quota_or_api(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import VisualGenerationError, generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    manifest_path = tmp_path / "production" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps({
        "schema_version": 1,
        "characters": [{
            "asset_id": "hero", "kind": "transparent_character_sprite",
            "prompt": "hero", "suggested_path": "assets/hero.png",
        }],
        "scenes": [{
            "asset_id": "scene", "kind": "scene_keyframe",
            "prompt": "scene", "suggested_path": "assets/scene.png",
        }],
    }), encoding="utf-8")
    (manifest_path.parent / "motion-manifest.json").write_text(json.dumps({
        "scenes": [{
            "background": "assets/scene.png",
            "layers": [{
                "sprite": "assets/hero.png",
                "variants": {"happy": "assets/hero-smile.png"},
            }],
        }],
    }), encoding="utf-8")

    class Session:
        called = False

        def post(self, *args, **kwargs):
            self.called = True
            raise AssertionError("No debe llamarse a Cloudflare con una variante sin declarar.")

    session = Session()
    with pytest.raises(VisualGenerationError, match="recursos ausentes"):
        generate_cloudflare_visual_assets(
            manifest_path, account_id="account", api_token="token", session=session,
        )

    assert not session.called
    assert not (tmp_path / "home/.purffle/cloudflare-ai-usage.json").exists()


def test_cloudflare_reuses_identical_character_art_across_episode_packages(tmp_path: Path, monkeypatch):
    import base64
    import io

    from PIL import Image

    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

    class Response:
        headers = {"content-type": "application/json"}

        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    class Session:
        def __init__(self):
            self.calls = 0

        def post(self, url, headers, json, timeout):
            self.calls += 1
            canvas = Image.new("RGB", (16, 16), (255, 0, 255))
            canvas.putpixel((8, 8), (20, 40, 90))
            buffer = io.BytesIO()
            canvas.save(buffer, format="PNG")
            return Response({"result": {"image": base64.b64encode(buffer.getvalue()).decode("ascii")}})

    session = Session()
    first = tmp_path / "episode-001" / "asset-manifest.json"
    second = tmp_path / "episode-002" / "asset-manifest.json"
    for path, asset_id in ((first, "mara-sprite-e001"), (second, "mara-sprite-e002")):
        path.parent.mkdir()
        path.write_text(json.dumps({
            "schema_version": 1,
            "characters": [{
                "asset_id": asset_id,
                "kind": "transparent_character_sprite",
                "prompt": "same canonical Mara character design",
                "suggested_path": "assets/mara.png",
            }],
            "scenes": [],
        }), encoding="utf-8")

    generated_first = generate_cloudflare_visual_assets(
        first, account_id="account", api_token="token", max_assets=1, session=session
    )
    generated_second = generate_cloudflare_visual_assets(
        second, account_id="account", api_token="token", max_assets=1, session=session
    )

    assert session.calls == 1
    assert generated_first[0].read_bytes() == generated_second[0].read_bytes()
    saved = json.loads(second.read_text(encoding="utf-8"))
    assert saved["characters"][0]["status"] == "generated"
    assert saved["characters"][0]["provenance"] == "reused_from_local_visual_cache"
    usage = json.loads((tmp_path / "home/.purffle/cloudflare-ai-usage.json").read_text())
    assert usage["generated"] == 1



def test_cloudflare_deduplicates_identical_assets_within_one_manifest(tmp_path: Path, monkeypatch):
    import base64
    import io

    from PIL import Image

    from purffle_shorts.visuals import generate_cloudflare_visual_assets

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    manifest_path = tmp_path / "episode" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps({
        "schema_version": 1,
        "characters": [
            {"asset_id": "mara-base", "kind": "transparent_character_sprite",
             "prompt": "same canonical Mara design", "suggested_path": "assets/mara.png"},
            {"asset_id": "mara-duplicate", "kind": "transparent_character_sprite",
             "prompt": "same canonical Mara design", "suggested_path": "assets/mara-copy.png"},
        ],
        "scenes": [],
    }), encoding="utf-8")

    class Response:
        headers = {"content-type": "application/json"}

        def raise_for_status(self):
            return None

        def json(self):
            canvas = Image.new("RGB", (16, 16), (255, 0, 255))
            canvas.putpixel((8, 8), (20, 40, 90))
            buffer = io.BytesIO()
            canvas.save(buffer, format="PNG")
            return {"result": {"image": base64.b64encode(buffer.getvalue()).decode("ascii")}}

    class Session:
        calls = 0

        def post(self, *args, **kwargs):
            self.calls += 1
            return Response()

    session = Session()
    outputs = generate_cloudflare_visual_assets(
        manifest_path, account_id="account", api_token="token", max_assets=1, session=session
    )

    assert session.calls == 1
    assert len(outputs) == 2
    assert outputs[0].read_bytes() == outputs[1].read_bytes()
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert saved["characters"][0]["provenance"] == "generated_with_cloudflare_workers_ai"
    assert saved["characters"][1]["provenance"] == "reused_from_local_visual_cache"
    usage = json.loads((tmp_path / "home/.purffle/cloudflare-ai-usage.json").read_text())
    assert usage["generated"] == 1


def test_cloudflare_fails_closed_when_quota_ledger_is_corrupt(tmp_path: Path, monkeypatch):
    from purffle_shorts.visuals import VisualGenerationError, generate_cloudflare_visual_assets

    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    manifest_path = tmp_path / "episode" / "asset-manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(json.dumps({
        "schema_version": 1,
        "characters": [],
        "scenes": [{
            "asset_id": "scene", "kind": "scene_keyframe",
            "prompt": "empty workshop", "suggested_path": "assets/workshop.png",
        }],
    }), encoding="utf-8")
    ledger = home / ".purffle" / "cloudflare-ai-usage.json"
    ledger.parent.mkdir(parents=True)
    ledger.write_text("{broken", encoding="utf-8")

    class Session:
        called = False

        def post(self, *args, **kwargs):
            self.called = True
            raise AssertionError("No debe llamarse a Cloudflare con un registro de cuota dañado.")

    session = Session()
    with pytest.raises(VisualGenerationError, match="registro local de cuota"):
        generate_cloudflare_visual_assets(
            manifest_path, account_id="account", api_token="token", session=session
        )

    assert session.called is False
    assert ledger.read_text(encoding="utf-8") == "{broken"
