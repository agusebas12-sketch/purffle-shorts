from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from purffle_shorts.openraster import OpenRasterImportError, import_openraster


def make_ora(path: Path, *, stack: str | None = None, layers: dict[str, Image.Image] | None = None):
    layers = layers or {}
    stack = stack or (
        '<image version="0.0.1" w="128" h="192" name="Mara">'
        '<stack>'
        '<layer name="Torso" src="data/torso.png" x="10" y="20" opacity="1" visibility="visible"/>'
        '<stack name="Face">'
        '<layer name="Eyes" src="data/eyes.png" x="30" y="40" opacity="0.8" visibility="hidden"/>'
        '</stack></stack></image>'
    )
    if not layers:
        torso = Image.new("RGBA", (40, 50), (0, 0, 0, 0))
        ImageDraw.Draw(torso).rectangle((5, 7, 24, 34), fill="red")
        eyes = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
        ImageDraw.Draw(eyes).rectangle((2, 1, 17, 7), fill="blue")
        layers = {"data/torso.png": torso, "data/eyes.png": eyes}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "image/openraster", compress_type=zipfile.ZIP_STORED)
        archive.writestr("stack.xml", stack)
        for name, image in layers.items():
            from io import BytesIO
            stream = BytesIO()
            image.save(stream, format="PNG")
            archive.writestr(name, stream.getvalue())


def test_import_preserves_layer_positions_visibility_and_groups(tmp_path: Path):
    source = tmp_path / "mara.ora"
    target = tmp_path / "mara-art"
    make_ora(source)

    result = import_openraster(source, target)

    inventory = json.loads((result / "artwork-inventory.json").read_text(encoding="utf-8"))
    assert inventory["canvas"] == {"width": 128, "height": 192}
    assert inventory["layer_count"] == 2
    torso, eyes = inventory["layers"]
    assert torso["canvas_position"] == [15, 27]
    assert torso["size"] == [20, 28]
    assert torso["visible"] is True
    assert eyes["canvas_position"] == [32, 41]
    assert eyes["group_path"] == ["face"]
    assert eyes["visible"] is False
    assert eyes["opacity"] == pytest.approx(0.8)
    assert eyes["stack_order"] == 1
    with Image.open(result / torso["image"]) as image:
        assert image.mode == "RGBA"
        assert image.size == (20, 28)


def test_import_refuses_existing_destination_without_modifying_it(tmp_path: Path):
    source = tmp_path / "mara.ora"
    target = tmp_path / "existing"
    make_ora(source)
    target.mkdir()
    sentinel = target / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")

    with pytest.raises(OpenRasterImportError, match="ya existe"):
        import_openraster(source, target)

    assert sentinel.read_text(encoding="utf-8") == "keep"


def test_import_rejects_archive_path_traversal(tmp_path: Path):
    source = tmp_path / "unsafe.ora"
    stack = (
        '<image version="0.0.1" w="64" h="64"><stack>'
        '<layer name="bad" src="../outside.png" x="0" y="0"/>'
        '</stack></image>'
    )
    make_ora(source, stack=stack)

    with pytest.raises(OpenRasterImportError, match="ruta interna no segura"):
        import_openraster(source, tmp_path / "output")


def test_import_rejects_transparent_layer(tmp_path: Path):
    source = tmp_path / "empty.ora"
    stack = (
        '<image version="0.0.1" w="64" h="64"><stack>'
        '<layer name="empty" src="data/empty.png" x="0" y="0"/>'
        '</stack></image>'
    )
    make_ora(source, stack=stack, layers={"data/empty.png": Image.new("RGBA", (16, 16))})

    with pytest.raises(OpenRasterImportError, match="completamente transparente"):
        import_openraster(source, tmp_path / "output")


def test_import_rejects_invalid_canvas_size(tmp_path: Path):
    source = tmp_path / "huge.ora"
    stack = '<image version="0.0.1" w="8192" h="64"><stack><layer name="x" src="data/x.png"/></stack></image>'
    make_ora(source, stack=stack, layers={"data/x.png": Image.new("RGBA", (2, 2), "red")})

    with pytest.raises(OpenRasterImportError, match="Ancho del lienzo"):
        import_openraster(source, tmp_path / "output")


def test_import_rejects_duplicate_layer_names_without_colliding_files(tmp_path: Path):
    source = tmp_path / "duplicate.ora"
    stack = (
        '<image version="0.0.1" w="64" h="64"><stack>'
        '<layer name="same" src="data/a.png"/>'
        '<layer name="same" src="data/b.png"/>'
        '</stack></image>'
    )
    make_ora(source, stack=stack, layers={
        "data/a.png": Image.new("RGBA", (8, 8), "red"),
        "data/b.png": Image.new("RGBA", (8, 8), "blue"),
    })

    result = import_openraster(source, tmp_path / "output")
    inventory = json.loads((result / "artwork-inventory.json").read_text(encoding="utf-8"))
    assert inventory["layers"][0]["id"] == "same"
    assert inventory["layers"][1]["id"] == "same-2"
    assert (result / inventory["layers"][0]["image"]).is_file()
    assert (result / inventory["layers"][1]["image"]).is_file()



def test_import_inherits_hidden_group_visibility_and_group_opacity(tmp_path: Path):
    source = tmp_path / "hidden-group.ora"
    stack = (
        '<image version="0.0.1" w="64" h="64"><stack>'
        '<stack name="hidden" visibility="hidden" opacity="0.5">'
        '<layer name="part" src="data/part.png" opacity="0.4"/>'
        '</stack></stack></image>'
    )
    make_ora(source, stack=stack, layers={"data/part.png": Image.new("RGBA", (8, 8), "red")})

    result = import_openraster(source, tmp_path / "output")
    inventory = json.loads((result / "artwork-inventory.json").read_text(encoding="utf-8"))
    part = inventory["layers"][0]
    assert part["visible"] is False
    assert part["layer_visible"] is True
    assert part["group_visible"] is False
    assert part["opacity"] == pytest.approx(0.4)
    assert part["group_opacity"] == pytest.approx(0.5)
    assert part["effective_opacity"] == pytest.approx(0.2)



def test_import_rejects_windows_style_archive_path(tmp_path: Path):
    source = tmp_path / "windows-path.ora"
    stack = (
        '<image version="0.0.1" w="64" h="64"><stack>'
        '<layer name="bad" src="data\\\\..\\\\outside.png"/>'
        '</stack></image>'
    )
    make_ora(source, stack=stack, layers={"data\\..\\outside.png": Image.new("RGBA", (2, 2), "red")})

    with pytest.raises(OpenRasterImportError, match="ruta interna no segura"):
        import_openraster(source, tmp_path / "output")


def test_import_rejects_oversized_layer_before_rgba_decode(tmp_path: Path):
    source = tmp_path / "oversized-layer.ora"
    stack = (
        '<image version="0.0.1" w="64" h="64"><stack>'
        '<layer name="huge" src="data/huge.png"/>'
        '</stack></image>'
    )
    make_ora(source, stack=stack, layers={"data/huge.png": Image.new("RGBA", (4097, 1), "red")})

    with pytest.raises(OpenRasterImportError, match="supera 16 megapíxeles"):
        import_openraster(source, tmp_path / "output")
