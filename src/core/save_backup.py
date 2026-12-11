"""Backup and restore Stardew Valley save folders as .zip archives."""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.core.archive_utils import safe_extract_zip


@dataclass(frozen=True)
class SaveBackupInfo:
    """Metadata for a single save backup archive."""

    name: str
    path: Path
    size_bytes: int
    modified_ts: float


def get_default_saves_dir() -> Path:
    """Return the default Stardew Valley Saves directory for the current OS."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    else:
        base = Path.home() / ".config"
    return base / "StardewValley" / "Saves"


def _sanitize_label(label: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", label.strip()).strip("_")
    return cleaned[:32]


def create_save_backup(
    saves_dir: str | Path,
    backups_root: str | Path,
    label: str = "",
    selected_farms: Iterable[str] | None = None,
) -> Path:
    """Create a timestamped .zip backup of saves_dir (or selected farm subfolders)."""
    src_dir = Path(saves_dir)
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Saves folder not found: {src_dir}")

    dest_root = Path(backups_root)
    dest_root.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    clean_label = _sanitize_label(label)
    name = f"Saves_{clean_label}_{stamp}.zip" if clean_label else f"Saves_{stamp}.zip"
    archive_path = dest_root / name
    idx = 1
    while archive_path.exists():
        stem = name[:-4]
        archive_path = dest_root / f"{stem}_{idx}.zip"
        idx += 1

    selected_set = {f for f in selected_farms if f} if selected_farms is not None else None
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if selected_set is not None:
            for farm_folder in sorted(selected_set):
                farm_dir = src_dir / farm_folder
                if not farm_dir.is_dir():
                    continue
                for item in farm_dir.rglob("*"):
                    if item.is_file():
                        zf.write(item, item.relative_to(src_dir).as_posix())
        else:
            for item in src_dir.rglob("*"):
                if item.is_file():
                    zf.write(item, item.relative_to(src_dir).as_posix())

    return archive_path


def list_save_backups(backups_root: str | Path) -> list[SaveBackupInfo]:
    """List available .zip save backups sorted newest first."""
    root = Path(backups_root)
    if not root.is_dir():
        return []

    backups: list[SaveBackupInfo] = []
    for entry in root.glob("*.zip"):
        if not entry.is_file():
            continue
        stat = entry.stat()
        backups.append(
            SaveBackupInfo(
                name=entry.name,
                path=entry,
                size_bytes=stat.st_size,
                modified_ts=stat.st_mtime,
            )
        )
    backups.sort(key=lambda b: b.modified_ts, reverse=True)
    return backups


def restore_save_backup(backup_zip: str | Path, saves_dir: str | Path) -> None:
    """Safely restore a .zip save backup into saves_dir."""
    archive_path = Path(backup_zip)
    if not archive_path.is_file():
        raise FileNotFoundError(f"Backup archive not found: {archive_path}")

    dest_dir = Path(saves_dir)

    with tempfile.TemporaryDirectory() as tmp_dir:
        stage = Path(tmp_dir)
        safe_extract_zip(archive_path, stage)

        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.copytree(stage, dest_dir)


def prune_auto_backups(backups_root: str | Path, keep: int = 5) -> int:
    """Keep only the newest `keep` auto-backups (Saves_auto_*.zip) and return deleted count."""
    if keep < 1:
        return 0
    auto_backups = [b for b in list_save_backups(backups_root) if b.name.startswith("Saves_auto_")]
    deleted = 0
    for old in auto_backups[keep:]:
        old.path.unlink(missing_ok=True)
        deleted += 1
    return deleted
