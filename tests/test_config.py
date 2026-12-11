from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import __version__
from src.core.config import ConfigManager, validate_profile_name


def test_package_version_is_defined() -> None:
    assert isinstance(__version__, str)
    assert len(__version__.split(".")) == 3


def test_default_config_created_when_missing(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path)
    assert cfg_path.is_file()
    assert cfg.active_profile == "Default"
    assert cfg.appearance_mode == "dark"
    assert "Default" in cfg.profiles


@pytest.mark.parametrize("raw_content", ["{not valid json", "[]", '"just a string"', "123"])
def test_invalid_config_falls_back_to_default(tmp_path: Path, raw_content: str) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(raw_content, encoding="utf-8")
    cfg = ConfigManager(cfg_path)
    assert cfg.active_profile == "Default"
    assert "Default" in cfg.profiles


def test_config_normalization_sanitizes_invalid_fields(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "game_path": 12345,
                "active_profile": "NonExistent",
                "appearance_mode": "neon",
                "profiles": {
                    "BadProfile": "not-a-dict",
                    "Cozy": {
                        "name": "   ",
                        "enabled_mods": ["ModA", 99, None, "ModB"],
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    cfg = ConfigManager(cfg_path)
    assert isinstance(cfg.game_path, str)
    assert cfg.appearance_mode == "dark"
    assert cfg.active_profile == "Cozy"
    assert cfg.profiles["Cozy"]["name"] == "Cozy"
    assert cfg.get_enabled_mods("Cozy") == ["ModA", "ModB"]


def test_profile_lifecycle_and_persistence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path)
    pid = cfg.create_profile("Expanded", "Stardew Valley Expanded")
    cfg.active_profile = pid
    cfg.appearance_mode = "light"
    cfg.set_enabled_mods(["ContentPatcher", "ContentPatcher", "SMAPI"], pid)

    reloaded = ConfigManager(cfg_path)
    assert reloaded.active_profile == "Expanded"
    assert reloaded.appearance_mode == "light"
    assert reloaded.get_enabled_mods() == ["ContentPatcher", "SMAPI"]

    reloaded.delete_profile("Expanded")
    assert reloaded.active_profile == "Default"


def test_cannot_delete_last_profile(tmp_path: Path) -> None:
    cfg = ConfigManager(tmp_path / "config.json")
    with pytest.raises(ValueError):
        cfg.delete_profile("Default")


@pytest.mark.parametrize("bad_name", ["", "   ", ".", "..", "bad/name", "a:b", "a*b", "end."])
def test_validate_profile_name_rejects_invalid(bad_name: str) -> None:
    with pytest.raises(ValueError):
        validate_profile_name(bad_name)


def test_validate_profile_name_strips_whitespace() -> None:
    assert validate_profile_name("  Cozy Pack  ") == "Cozy Pack"


def test_export_and_import_profile_round_trip(tmp_path: Path) -> None:
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.create_profile("Cozy", "Cozy Pack")
    cfg.set_enabled_mods(["ModA", "ModB"], "Cozy")

    export_file = tmp_path / "cozy.json"
    cfg.export_profile(export_file, "Cozy")

    imported_1 = cfg.import_profile(export_file)
    imported_2 = cfg.import_profile(export_file)
    assert imported_1 == "Cozy_1"
    assert imported_2 == "Cozy_2"
    assert cfg.get_enabled_mods(imported_1) == ["ModA", "ModB"]
    assert cfg.profiles[imported_1]["name"] == "Cozy Pack"


def test_duplicate_profile_creates_copy_with_mods(tmp_path: Path) -> None:
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.create_profile("Cozy")
    cfg.set_enabled_mods(["ModA", "ModB"], "Cozy")
    copy_id = cfg.duplicate_profile("Cozy")
    assert copy_id == "Cozy_copy"
    assert cfg.get_enabled_mods(copy_id) == ["ModA", "ModB"]


def test_rename_profile_updates_active_and_preserves_mods(tmp_path: Path) -> None:
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.create_profile("OldPack")
    cfg.active_profile = "OldPack"
    cfg.set_enabled_mods(["ModA"], "OldPack")

    new_id = cfg.rename_profile("OldPack", "  NewPack  ")
    assert new_id == "NewPack"
    assert cfg.active_profile == "NewPack"
    assert "OldPack" not in cfg.profiles
    assert cfg.get_enabled_mods("NewPack") == ["ModA"]


def test_import_invalid_profile_raises(tmp_path: Path) -> None:
    cfg = ConfigManager(tmp_path / "config.json")
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError):
        cfg.import_profile(bad_file)


def test_config_max_auto_backups_setter_and_atomic_concurrent_saves(tmp_path: Path) -> None:
    import threading

    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path)
    cfg.max_auto_backups = 10
    assert cfg.max_auto_backups == 10
    with pytest.raises(ValueError):
        cfg.max_auto_backups = 0

    errors: list[Exception] = []

    def worker(idx: int) -> None:
        try:
            cfg.create_profile(f"Pack_{idx}")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    reloaded = ConfigManager(cfg_path)
    for i in range(6):
        assert f"Pack_{i}" in reloaded.profiles
