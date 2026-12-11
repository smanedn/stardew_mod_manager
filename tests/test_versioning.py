from __future__ import annotations

from src.core.versioning import is_newer_version, parse_version


def test_semver_ordering_and_padding() -> None:
    assert is_newer_version("1.0.0", "1.0.1")
    assert is_newer_version("1.2", "1.2.1")
    assert not is_newer_version("2.0.0", "1.9.9")
    assert not is_newer_version("1.0.0", "1.0.0")
    assert parse_version("v1.2.0") == parse_version("1.2")


def test_semver_prerelease_precedence() -> None:
    # Prerelease is strictly older than its corresponding stable release
    assert is_newer_version("1.0.0-beta.1", "1.0.0")
    assert not is_newer_version("1.0.0", "1.0.0-beta.1")
    assert not is_newer_version("1.0.0", "1.0.0-rc.2")

    # Prerelease ordering among alpha / beta / rc and numeric suffixes
    assert is_newer_version("1.0.0-alpha.1", "1.0.0-beta.1")
    assert is_newer_version("1.0.0-beta.2", "1.0.0-beta.10")
    assert is_newer_version("1.0.0-beta.1", "1.0.0-rc.1")
    assert is_newer_version("1.0.0", "1.0.1-alpha.1")

    # Build metadata does not affect precedence
    assert parse_version("1.2.3+build.45") == parse_version("1.2.3")
