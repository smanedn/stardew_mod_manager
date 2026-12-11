from __future__ import annotations

import stat
import zipfile
from pathlib import Path

import pytest

from src.core.archive_utils import safe_extract_zip, validate_archive_member


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "../../escape.txt",
        "ModA/../../../escape.txt",
        "/etc/passwd",
        "\\Windows\\System32\\evil.dll",
        "C:\\evil.txt",
        "C:evil.txt",
        "ModA/\x00evil.txt",
    ],
)
def test_validate_archive_member_rejects_unsafe_paths(tmp_path: Path, bad_name: str) -> None:
    with pytest.raises(ValueError, match="Unsafe archive path"):
        validate_archive_member(bad_name, tmp_path)


def test_safe_extract_zip_blocks_symlinks_and_extracts_valid_files(tmp_path: Path) -> None:
    valid_zip = tmp_path / "valid.zip"
    with zipfile.ZipFile(valid_zip, "w") as zf:
        zf.writestr("ModA/manifest.json", '{"Name": "ModA"}')

    stage = tmp_path / "stage_ok"
    safe_extract_zip(valid_zip, stage)
    assert (stage / "ModA" / "manifest.json").is_file()

    symlink_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(symlink_zip, "w") as zf:
        info = zipfile.ZipInfo("ModA/link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")

    with pytest.raises(ValueError, match="Unsafe archive symlink"):
        safe_extract_zip(symlink_zip, tmp_path / "stage_bad")
