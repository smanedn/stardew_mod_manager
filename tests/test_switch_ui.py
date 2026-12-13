from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from src.core.config import ConfigManager
from src.ui.switch.covers import generate_modpack_cover
from src.ui.theme import COLORS, THEMES, apply_theme


def test_switch_themes_registered_and_applicable() -> None:
    assert "Switch Dark" in THEMES
    assert "Switch Light" in THEMES

    assert apply_theme("Switch Dark") == "Switch Dark"
    assert COLORS["accent"][0] == "#00C3E3"

    assert apply_theme("Switch Light") == "Switch Light"
    assert COLORS["bg_app"][0] == "#EBEBEB"


def test_ui_layout_and_mod_view_mode_persistence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path)
    assert cfg.ui_layout == "switch"
    assert cfg.mod_view_mode == "grid"

    cfg.ui_layout = "classic"
    cfg.mod_view_mode = "list"

    reloaded = ConfigManager(cfg_path)
    assert reloaded.ui_layout == "classic"
    assert reloaded.mod_view_mode == "list"

    with pytest.raises(ValueError):
        reloaded.ui_layout = "invalid"
    with pytest.raises(ValueError):
        reloaded.mod_view_mode = "invalid"


def test_generate_modpack_cover_modes(tmp_path: Path) -> None:
    pack_dir = tmp_path / "Expanded"
    pack_dir.mkdir()

    # 1. Procedural gradient emblem fallback
    img = generate_modpack_cover("Expanded", "Stardew Expanded", pack_dir, size=(176, 132))
    assert img.size == (176, 132)
    assert img.mode == "RGBA"

    # 2. 2x2 mosaic when 2+ mod icons exist
    for idx, color in enumerate(((220, 40, 40), (40, 180, 220))):
        mod_dir = pack_dir / f"Mod{idx}"
        mod_dir.mkdir()
        Image.new("RGB", (64, 64), color=color).save(mod_dir / "icon.png")
    mosaic = generate_modpack_cover("Expanded", "Stardew Expanded", pack_dir, size=(176, 132))
    assert mosaic.size == (176, 132)

    # 3. Custom cover.png takes priority
    Image.new("RGB", (200, 150), color=(20, 200, 80)).save(pack_dir / "cover.png")
    custom = generate_modpack_cover("Expanded", "Stardew Expanded", pack_dir, size=(176, 132))
    assert custom.size == (176, 132)
