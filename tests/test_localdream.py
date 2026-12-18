import base64
import json
from pathlib import Path

import pytest
from PIL import Image

from purffle_shorts.localdream import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    LocalDreamError,
    _compact_localdream_prompt,
    _localdream_server,
    _validate_settings,
    approve_localdream_assets,
    generate_localdream_visual_assets,
)


def test_localdream_server_is_loopback_only():
    assert _localdream_server("http://127.0.0.1:8081") == "http://127.0.0.1:8081"
    assert _localdream_server("http://localhost:8081") == "http://127.0.0.1:8081"
    with pytest.raises(LocalDreamError, match="servidores remotos"):
        _localdream_server("https://example.com:8081")
    with pytest.raises(LocalDreamError, match="puerto 8081"):
        _localdream_server("http://127.0.0.1:8188")


def test_localdream_settings_validate_sd15_dimensions_and_scheduler():
    _validate_settings(DEFAULT_WIDTH, DEFAULT_HEIGHT, 20, 7.0, "dpm_karras")
    with pytest.raises(LocalDreamError, match="múltiplos de 8"):
        _validate_settings(385, 672, 20, 7.0, "dpm_karras")
    with pytest.raises(LocalDreamError, match="Scheduler"):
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
    assert "image" not in session.prompt_payloads[-1]


def test_localdream_rejects_overlong_prompt_before_generation(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    session = Session(token_count=78)
    with pytest.raises(LocalDreamError, match="78/77"):
        generate_localdream_visual_assets(manifest_path, session=session)
    assert session.calls == ["http://127.0.0.1:8081/tokenize"]
    assert not (tmp_path / "assets/scene-001.png").exists()


def test_localdream_reports_sse_runtime_errors_and_preserves_manifest(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    original = manifest_path.read_text(encoding="utf-8")
    with pytest.raises(LocalDreamError, match="runtime unavailable"):
        generate_localdream_visual_assets(manifest_path, session=Session(fail=True))
    assert manifest_path.read_text(encoding="utf-8") == original
    assert not (tmp_path / "assets/scene-001.png").exists()


def test_localdream_refuses_to_overwrite_existing_art(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    output = tmp_path / "assets/scene-001.png"
    output.parent.mkdir()
    Image.new("RGB", (8, 8), "red").save(output)
    with pytest.raises(LocalDreamError, match="protegido contra sobrescritura"):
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

    with pytest.raises(LocalDreamError, match="hash"):
        approve_localdream_assets(manifest_path, ["scene-001"])


def test_localdream_prompt_compaction_preserves_scene_details_under_token_budget():
    source = (
        "original 2D anime-inspired illustration expressive linework, cinematic framing, "
        "controlled cel shading Primer plano de la radio iluminándose; ventana al fondo con cielo "
        "que pierde el azul. Estética anime original, personajes consistentes, iluminación "
        "cinematográfica, sin texto ni marcas de agua. La radio de su madre se enciende sola. "
        "Una voz pronuncia su nombre mientras el cielo cambia de color. Characters: mara, teo "
        "Location: Taller de Mara Maintain original character model consistency. "
        "Avoid: existing anime franchises, recognizable copyrighted characters, logos"
    )
    compact = _compact_localdream_prompt(source, "scene_keyframe")
    assert "Taller de Mara" in compact
    assert "radio de su madre se enciende sola" in compact
    assert "Characters:" not in compact
    assert "Maintain original character model consistency" not in compact
    assert len(compact.split()) < 65


def test_localdream_sprite_prompt_keeps_character_identity_and_magenta_key():
    source = (
        "original 2D anime-inspired illustration Mujer humana de 22 años, cabello negro corto "
        "con mechón azul, ojos color ámbar, chaqueta técnica azul oscuro, guantes de trabajo y "
        "mochila de herramientas. Diseño anime original. Full-body isolated character cut-out, "
        "neutral standing pose, transparent background, clean silhouette, no text, preserve exact model-sheet design."
    )
    compact = _compact_localdream_prompt(source, "transparent_character_sprite")
    assert "22 años" in compact
    assert "mechón azul" in compact
    assert "ojos color ámbar" in compact
    assert "pure magenta background RGB 255 0 255" in compact
    assert len(compact.split()) < 65



def test_localdream_character_sprite_uses_model_sheet_as_img2img_reference(tmp_path: Path):
    reference = tmp_path / "assets/characters/mara-reference.png"
    reference.parent.mkdir(parents=True)
    Image.new("RGB", (96, 128), "#d8c4ad").save(reference)
    manifest = {
        "schema_version": 1,
        "characters": [
            {
                "asset_id": "character-mara-reference",
                "kind": "character_reference",
                "character_id": "mara",
                "status": "generated",
                "suggested_path": "assets/characters/mara-reference.png",
            },
            {
                "asset_id": "character-mara-sprite",
                "kind": "transparent_character_sprite",
                "character_id": "mara",
                "prompt": "Mara, short black hair with one blue streak, amber eyes, dark blue work jacket, full-body standing pose.",
                "suggested_path": "assets/characters/mara-sprite.png",
                "denoise_strength": 0.58,
            },
        ],
        "scenes": [],
    }
    manifest_path = tmp_path / "asset-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    class SpriteSession(Session):
        def post(self, url, json, timeout, **kwargs):
            if not url.endswith("/generate"):
                return super().post(url, json, timeout, **kwargs)
            self.calls.append(url)
            self.prompt_payloads.append(json)
            width, height = json["width"], json["height"]
            raw = bytearray(bytes((255, 0, 255)) * (width * height))
            center = ((height // 2) * width + width // 2) * 3
            raw[center:center + 3] = bytes((20, 40, 60))
            payload = {
                "type": "complete",
                "image": base64.b64encode(raw).decode("ascii"),
                "width": width,
                "height": height,
                "channels": 3,
                "seed": json["seed"],
                "generation_time_ms": 1234,
            }
            return Response(lines=["event: complete", "data: " + json_module_dumps(payload), ""])

    session = SpriteSession()
    result = generate_localdream_visual_assets(manifest_path, session=session)

    assert result == [tmp_path / "assets/characters/mara-sprite.png"]
    payload = session.prompt_payloads[-1]
    decoded = base64.b64decode(payload["image"], validate=True)
    assert decoded[:4] == bytes((137, 80, 78, 71))
    assert payload["denoise_strength"] == 0.58
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    generation = saved["characters"][1]["generation"]
    assert generation["generation_mode"] == "img2img"
    assert generation["reference_image"] == "assets/characters/mara-reference.png"
    assert generation["denoise_strength"] == 0.58

def test_localdream_pose_prompt_preserves_the_requested_action():
    prompt = _compact_localdream_prompt(
        "Mara, short black hair, blue streak, amber eyes, navy jacket. "
        "Peak expressive action pose: reaches sharply toward the radio.",
        "transparent_character_pose",
    )
    assert "reaches sharply toward the radio" in prompt
    assert "match reference face, hair and outfit" in prompt
    assert "pure magenta background RGB 255 0 255" in prompt


def test_localdream_character_pose_uses_sprite_reference_and_matches_canvas_size(tmp_path: Path):
    from PIL import ImageDraw

    base_sprite = tmp_path / "assets/characters/mara-sprite.png"
    base_sprite.parent.mkdir(parents=True)
    Image.new("RGBA", (80, 140), (0, 0, 0, 0)).save(base_sprite)
    manifest = {
        "schema_version": 1,
        "characters": [
            {
                "asset_id": "character-mara-sprite",
                "kind": "transparent_character_sprite",
                "character_id": "mara",
                "status": "generated",
                "suggested_path": "assets/characters/mara-sprite.png",
            },
            {
                "asset_id": "character-mara-scene-001-action",
                "kind": "transparent_character_pose",
                "character_id": "mara",
                "pose_role": "action",
                "prompt": "Mara, navy jacket, amber eyes. Peak action pose: reaches for the radio.",
                "suggested_path": "assets/characters/mara/poses/scene-001-action.png",
                "reference_image": "assets/characters/mara-sprite.png",
                "denoise_strength": 0.58,
            },
        ],
        "scenes": [],
    }
    manifest_path = tmp_path / "asset-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    class PoseSession(Session):
        def post(self, url, json, timeout, **kwargs):
            if not url.endswith("/generate"):
                return super().post(url, json, timeout, **kwargs)
            self.calls.append(url)
            self.prompt_payloads.append(json)
            width, height = json["width"], json["height"]
            image = Image.new("RGB", (width, height), (255, 0, 255))
            draw = ImageDraw.Draw(image)
            draw.ellipse((150, 70, 235, 250), fill=(20, 40, 60))
            draw.rectangle((165, 220, 220, 580), fill=(20, 40, 60))
            payload = {
                "type": "complete",
                "image": base64.b64encode(image.tobytes()).decode("ascii"),
                "width": width,
                "height": height,
                "channels": 3,
                "seed": json["seed"],
                "generation_time_ms": 1234,
            }
            return Response(lines=["event: complete", "data: " + json_module_dumps(payload), ""])

    session = PoseSession()
    result = generate_localdream_visual_assets(manifest_path, session=session)
    assert result == [tmp_path / "assets/characters/mara/poses/scene-001-action.png"]
    with Image.open(result[0]) as pose:
        assert pose.size == (80, 140)
        assert pose.mode == "RGBA"
        assert pose.getchannel("A").getextrema()[0] == 0
    payload = session.prompt_payloads[-1]
    assert "image" in payload
    assert payload["denoise_strength"] == 0.58
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    generation = saved["characters"][1]["generation"]
    assert generation["generation_mode"] == "img2img"
    assert generation["reference_image"] == "assets/characters/mara-sprite.png"


def test_localdream_reference_image_must_exist_inside_package_before_request(tmp_path: Path):
    manifest_path = make_manifest(tmp_path)
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    data["scenes"][0]["reference_image"] = "../outside.png"
    manifest_path.write_text(json.dumps(data), encoding="utf-8")
    session = Session()
    with pytest.raises(LocalDreamError, match="escapa de la carpeta de producción"):
        generate_localdream_visual_assets(manifest_path, session=session)
    assert session.calls == []


def test_localdream_reference_image_rejects_invalid_denoise_strength(tmp_path: Path):
    reference = tmp_path / "reference.png"
    Image.new("RGB", (8, 8), "white").save(reference)
    from purffle_shorts.localdream import _validate_denoise_strength

    with pytest.raises(LocalDreamError, match="entre 0.1 y 1.0"):
        _validate_denoise_strength(1.2)
