"""Self-update checker for SVMM via GitHub Releases."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from src.core.versioning import is_newer_version

SVMM_RELEASES_API = "https://api.github.com/repos/smanedn/stardew_mod_manager/releases/latest"


def check_svmm_update(
    current_version: str,
    github_token: str = "",
    timeout: float = 5.0,
) -> tuple[str, str] | None:
    """Return (latest_version, release_url) if a newer SVMM release exists on GitHub."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"SVMM/{current_version}",
    }
    if github_token.strip():
        headers["Authorization"] = f"Bearer {github_token.strip()}"

    req = urllib.request.Request(SVMM_RELEASES_API, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return None

    if not isinstance(payload, dict):
        return None

    tag = str(payload.get("tag_name") or "").lstrip("vV").strip()
    html_url = str(payload.get("html_url") or "")
    if not tag or not html_url:
        return None

    if is_newer_version(current_version, tag):
        return tag, html_url
    return None
