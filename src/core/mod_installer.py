"""Safe .zip, .7z, and .rar mod archive installer with zip-slip protection."""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path

import py7zr
import rarfile

from src.core.archive_utils import safe_extract_zip, validate_archive_member
from src.core.mod_scanner import parse_manifest, scan_mod_pool


def _find_mod_roots(stage_root: Path) -> list[Path]:
    """Find top-most directories containing manifest.json inside stage_root."""
    manifests = sorted(stage_root.rglob("manifest.json"), key=lambda p: len(p.parts))
    mod_roots: list[Path] = []
    for manifest in manifests:
        parent = manifest.parent
        # Skip nested manifests inside an already-selected mod root
        if any(parent == existing or parent.is_relative_to(existing) for existing in mod_roots):
            continue
        mod_roots.append(parent)
    return mod_roots


def _extract_7z(archive_path: Path, stage_root: Path) -> None:
    with py7zr.SevenZipFile(archive_path, mode="r") as szf:
        for name in szf.getnames():
            validate_archive_member(name, stage_root)
        szf.extractall(path=stage_root)


def _extract_rar(archive_path: Path, stage_root: Path) -> None:
    try:
        with rarfile.RarFile(archive_path, "r") as rf:
            for info in rf.infolist():
                validate_archive_member(info.filename, stage_root)
            rf.extractall(path=stage_root)
    except rarfile.RarCannotExec as exc:
        raise ValueError(
            "Cannot extract .rar archive: install UnRAR, 7-Zip, or bsdtar on your PATH."
        ) from exc
    except rarfile.Error as exc:
        raise ValueError(f"Invalid or corrupted .rar archive: {exc}") from exc


def _read_manifest_unique_id(mod_dir: Path) -> str:
    manifest_path = mod_dir / "manifest.json"
    if not manifest_path.is_file():
        return ""
    try:
        parsed = parse_manifest(manifest_path)
    except (OSError, ValueError):
        return ""
    return str(parsed.get("UniqueID") or "").strip().lower()


def _snapshot_mod_configs(mod_dir: Path) -> dict[str, bytes]:
    """Read all existing config.json files inside mod_dir so updates preserve user settings."""
    saved: dict[str, bytes] = {}
    if not mod_dir.is_dir():
        return saved
    for cfg in mod_dir.rglob("config.json"):
        if cfg.is_file():
            try:
                rel = cfg.relative_to(mod_dir).as_posix()
                saved[rel] = cfg.read_bytes()
            except OSError:
                continue
    return saved


def _restore_mod_configs(mod_dir: Path, saved: dict[str, bytes]) -> None:
    """Restore previously snapshotted config.json files into an updated mod directory."""
    for rel, content in saved.items():
        target = mod_dir / rel
        if rel == "config.json" or target.parent.is_dir():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)


def install_mod_archive(
    archive_path: str | Path,
    modpack_dir: str | Path,
    *,
    preserve_configs: bool = True,
) -> list[str]:
    """Safely extract a .zip, .7z, or .rar mod archive into modpack_dir.

    Preserves existing user ``config.json`` files on overwrite and replaces nested
    mod installations in-place when a matching ``UniqueID`` already exists.
    """
    src_path = Path(archive_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"Archive not found: {src_path}")

    dest_root = Path(modpack_dir).resolve()
    dest_root.mkdir(parents=True, exist_ok=True)

    existing_by_uid: dict[str, Path] = {}
    for mod in scan_mod_pool(dest_root):
        if mod.unique_id:
            existing_by_uid.setdefault(mod.unique_id.lower(), mod.path.resolve())

    with tempfile.TemporaryDirectory() as tmp_dir:
        stage_root = Path(tmp_dir)
        suffix = src_path.suffix.lower()

        if suffix == ".rar" or (suffix not in (".zip", ".7z") and rarfile.is_rarfile(src_path)):
            _extract_rar(src_path, stage_root)
        elif suffix == ".7z" or (suffix != ".zip" and py7zr.is_7zfile(src_path)):
            _extract_7z(src_path, stage_root)
        elif zipfile.is_zipfile(src_path):
            safe_extract_zip(src_path, stage_root)
        else:
            raise ValueError(f"Unsupported or corrupted archive format: {src_path.name}")

        mod_roots = _find_mod_roots(stage_root)
        if not mod_roots:
            raise ValueError("No manifest.json found inside archive.")

        installed: list[str] = []
        for mod_root in mod_roots:
            uid = _read_manifest_unique_id(mod_root)
            matched_existing = existing_by_uid.get(uid) if uid else None
            if matched_existing is not None and matched_existing.is_relative_to(dest_root):
                dest_dir = matched_existing
                installed_rel = dest_dir.relative_to(dest_root).as_posix()
            else:
                folder_name = src_path.stem if mod_root == stage_root else mod_root.name
                dest_dir = dest_root / folder_name
                installed_rel = folder_name

            saved_configs = (
                _snapshot_mod_configs(dest_dir) if preserve_configs and dest_dir.exists() else {}
            )

            if dest_dir.exists():
                shutil.rmtree(dest_dir)
            dest_dir.parent.mkdir(parents=True, exist_ok=True)
            if mod_root == stage_root:
                dest_dir.mkdir(parents=True, exist_ok=True)
                for item in stage_root.iterdir():
                    shutil.move(str(item), str(dest_dir / item.name))
            else:
                shutil.move(str(mod_root), str(dest_dir))

            if saved_configs:
                _restore_mod_configs(dest_dir, saved_configs)
            installed.append(installed_rel)

        return installed


def install_mod_zip(
    zip_path: str | Path,
    modpack_dir: str | Path,
    *,
    preserve_configs: bool = True,
) -> list[str]:
    """Backward-compatible wrapper for install_mod_archive."""
    return install_mod_archive(zip_path, modpack_dir, preserve_configs=preserve_configs)


def parse_dropped_archive_paths(raw_drop_data: str) -> list[Path]:
    """Parse a TkDND <<Drop>> data string into existing .zip/.7z/.rar archive paths."""
    if not raw_drop_data or not raw_drop_data.strip():
        return []

    tokens: list[str] = []
    i = 0
    n = len(raw_drop_data)
    while i < n:
        if raw_drop_data[i].isspace():
            i += 1
            continue
        if raw_drop_data[i] == "{":
            end = raw_drop_data.find("}", i + 1)
            if end == -1:
                tokens.append(raw_drop_data[i + 1 :].strip())
                break
            tokens.append(raw_drop_data[i + 1 : end])
            i = end + 1
        else:
            end = i
            while end < n and not raw_drop_data[end].isspace():
                end += 1
            tokens.append(raw_drop_data[i:end])
            i = end

    archives: list[Path] = []
    for tok in tokens:
        path = Path(tok)
        if path.is_file() and path.suffix.lower() in (".zip", ".7z", ".rar"):
            archives.append(path)
    return archives
