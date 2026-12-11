"""Shared safe archive path validation and zip extraction helpers."""

from __future__ import annotations

import shutil
import stat
import zipfile
from pathlib import Path


def validate_archive_member(member_name: str, stage_root: Path) -> Path:
    """Ensure an archive member path cannot escape stage_root (zip-slip protection)."""
    if not member_name or "\x00" in member_name or member_name.startswith(("/", "\\")):
        raise ValueError(f"Unsafe archive path: {member_name}")
    # Reject Windows drive letters like C:foo
    if len(member_name) >= 2 and member_name[1] == ":" and member_name[0].isalpha():
        raise ValueError(f"Unsafe archive path: {member_name}")

    normalized = member_name.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError(f"Unsafe archive path traversal: {member_name}")

    root_resolved = stage_root.resolve()
    target = (root_resolved / Path(*parts)).resolve() if parts else root_resolved
    if target != root_resolved and not target.is_relative_to(root_resolved):
        raise ValueError(f"Unsafe archive path escapes staging directory: {member_name}")
    return target


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    """Return True if a ZipInfo entry encodes a POSIX symbolic link."""
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def safe_extract_zip(archive_path: Path, stage_root: Path) -> None:
    """Validate every member of archive_path and extract safely into stage_root."""
    stage_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as zf:
        members = zf.infolist()
        validated: list[tuple[zipfile.ZipInfo, Path]] = []
        for info in members:
            if _is_zip_symlink(info):
                raise ValueError(f"Unsafe archive symlink: {info.filename}")
            target = validate_archive_member(info.filename, stage_root)
            validated.append((info, target))

        for info, target in validated:
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
