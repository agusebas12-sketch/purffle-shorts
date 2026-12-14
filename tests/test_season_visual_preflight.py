import json
from pathlib import Path

from PIL import Image

from scripts.preflight_visual_season import _cache_key, inspect_season


def _episode(root: Path, number: int, prompt: str = "same character") -> None:
    production = root / f"episode-{number:03d}" / "production"
    (production / "assets/characters").mkdir(parents=True)
    (production / "assets/scenes").mkdir(parents=True)
    (production / "asset-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "characters": [{
            "asset_id": "hero", "kind": "transparent_character_sprite",
            "prompt": prompt, "suggested_path": "assets/characters/hero.png", "status": "needed",
        }],
        "scenes": [{
            "asset_id": "background", "kind": "scene_keyframe",
            "prompt": "empty room", "suggested_path": "assets/scenes/room.png", "status": "needed",
        }],
    }), encoding="utf-8")
    (production / "motion-manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "scenes": [{
            "background": "assets/scenes/room.png",
            "layers": [{
                "character_id": "hero", "sprite": "assets/characters/hero.png",
                "variants": {}, "keyframes": [],
            }],
        }],
    }), encoding="utf-8")


def test_season_preflight_deduplicates_prompts_and_reports_facial_gap(tmp_path: Path, capsys):
    episodes = tmp_path / "episodes"
    _episode(episodes, 1)
    _episode(episodes, 2)
    result = inspect_season(episodes, tmp_path / "cache", tmp_path / "missing-ledger.json")
    output = capsys.readouterr().out
    assert result == 0
    assert "Episodios inspeccionados: 2" in output
    assert "Recursos únicos por prompt/modelo: 2" in output
    assert "Generaciones nuevas necesarias: 2" in output
    assert "hero" in output
    assert "animación facial aún incompleta" in output


def test_season_preflight_counts_valid_shared_cache_once(tmp_path: Path, capsys):
    episodes = tmp_path / "episodes"
    _episode(episodes, 1)
    _episode(episodes, 2)
    manifest = json.loads((episodes / "episode-001/production/asset-manifest.json").read_text())
    key = _cache_key(manifest["characters"][0])
    cache = tmp_path / "cache"
    cache.mkdir()
    Image.new("RGBA", (8, 8)).save(cache / f"{key}.png")
    result = inspect_season(episodes, cache, tmp_path / "missing-ledger.json")
    output = capsys.readouterr().out
    assert result == 0
    assert "Reutilizables en caché local: 1" in output
    assert "Generaciones nuevas necesarias: 1" in output


def test_season_preflight_fails_closed_on_corrupt_ledger(tmp_path: Path, capsys):
    episodes = tmp_path / "episodes"
    _episode(episodes, 1)
    ledger = tmp_path / "ledger.json"
    ledger.write_text('{"date":"not-a-date","generated":0}', encoding="utf-8")
    result = inspect_season(episodes, tmp_path / "cache", ledger)
    assert result == 2
    assert "PRELIGHT BLOQUEADO" in capsys.readouterr().out
