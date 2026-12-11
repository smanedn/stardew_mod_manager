"""Resolved runtime paths for SVMM data, caches, and bundled assets."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    """Centralized path layout derived from project root and PyInstaller bundle root."""

    is_frozen: bool
    project_root: Path
    bundle_dir: Path

    @property
    def data_dir(self) -> Path:
        return self.project_root / "SVMM_Data"

    @property
    def modpacks_dir(self) -> Path:
        return self.data_dir / "modpacks"

    @property
    def profiles_dir(self) -> Path:
        return self.data_dir / "profiles"

    @property
    def config_file(self) -> Path:
        return self.data_dir / "config.json"

    @property
    def update_cache_file(self) -> Path:
        return self.data_dir / "update_cache.json"

    @property
    def smapi_compat_cache_file(self) -> Path:
        return self.data_dir / "smapi_compat_cache.json"

    @property
    def mod_icons_dir(self) -> Path:
        return self.data_dir / "mod_icons"

    @property
    def config_presets_dir(self) -> Path:
        return self.data_dir / "config_presets"

    @property
    def smapi_installer_dir(self) -> Path:
        return self.data_dir / "smapi_installer"

    @property
    def trash_dir(self) -> Path:
        return self.data_dir / ".trash"

    @property
    def save_backups_dir(self) -> Path:
        return self.data_dir / "save_backups"

    @property
    def ipc_session_file(self) -> Path:
        return self.data_dir / ".ipc_session.json"

    @property
    def logo_file(self) -> Path:
        return self.bundle_dir / "assets" / "logo.png"

    @property
    def icon_file(self) -> Path:
        return self.bundle_dir / "assets" / "logo.ico"

    def ensure_base_dirs(self) -> None:
        self.modpacks_dir.mkdir(parents=True, exist_ok=True)
        self.profiles_dir.mkdir(parents=True, exist_ok=True)


def resolve_app_paths(entry_file: Path | None = None) -> AppPaths:
    """Resolve runtime paths for both frozen executables and source runs."""
    is_frozen = bool(getattr(sys, "frozen", False))
    if is_frozen:
        project_root = Path(sys.executable).resolve().parent
    elif entry_file is not None:
        project_root = entry_file.resolve().parent
    else:
        project_root = Path(__file__).resolve().parents[2]
    bundle_dir = Path(getattr(sys, "_MEIPASS", project_root))
    return AppPaths(is_frozen=is_frozen, project_root=project_root, bundle_dir=bundle_dir)
