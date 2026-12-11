"""SemVer-aware version parsing and comparison for SMAPI mods, SMAPI, and SVMM."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import total_ordering

_PRERELEASE_SEP_RE = re.compile(r"[.\-_]+")


@total_ordering
@dataclass(frozen=True)
class ParsedVersion:
    """Normalized representation of a SemVer-like version string."""

    release: tuple[int, ...]
    prerelease: tuple[tuple[int, int | str], ...] = ()

    @property
    def is_prerelease(self) -> bool:
        return bool(self.prerelease)

    def _compare(self, other: ParsedVersion) -> int:
        max_len = max(len(self.release), len(other.release))
        a_rel = self.release + (0,) * (max_len - len(self.release))
        b_rel = other.release + (0,) * (max_len - len(other.release))
        if a_rel != b_rel:
            return -1 if a_rel < b_rel else 1

        # Stable release > prerelease of the same numeric version (e.g. 1.0.0 > 1.0.0-beta.1)
        if self.is_prerelease != other.is_prerelease:
            return -1 if self.is_prerelease else 1

        if self.prerelease != other.prerelease:
            return -1 if self.prerelease < other.prerelease else 1
        return 0

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self._compare(other) == 0

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self._compare(other) < 0


def parse_version(version: str) -> ParsedVersion:
    """Parse a SemVer-like version string (supporting v-prefix, prereleases, and +build)."""
    cleaned = version.strip().lstrip("vV")
    if not cleaned:
        return ParsedVersion(release=(0,))

    # Drop build metadata (+...)
    without_build = cleaned.split("+", 1)[0].strip()
    if "-" in without_build:
        core_part, pre_part = without_build.split("-", 1)
    else:
        core_part, pre_part = without_build, ""

    nums = [int(n) for n in re.findall(r"\d+", core_part)]
    release = tuple(nums) if nums else (0,)

    # Handle attached prerelease suffix without hyphen (e.g. "1.0.0beta1")
    if not pre_part and nums:
        tail_match = re.search(r"([A-Za-z][A-Za-z0-9._-]*)$", core_part)
        if tail_match:
            pre_part = tail_match.group(1)

    pre_tokens: list[tuple[int, int | str]] = []
    if pre_part.strip():
        for raw_token in _PRERELEASE_SEP_RE.split(pre_part.strip()):
            if not raw_token:
                continue
            # Split mixed alpha+digit tokens like "beta1" into ("beta", "1")
            for sub in re.findall(r"\d+|[A-Za-z]+", raw_token):
                if sub.isdigit():
                    pre_tokens.append((0, int(sub)))
                else:
                    pre_tokens.append((1, sub.lower()))

    return ParsedVersion(release=release, prerelease=tuple(pre_tokens))


def is_newer_version(current: str, latest: str) -> bool:
    """Return True if latest is strictly newer than current."""
    return parse_version(latest) > parse_version(current)
