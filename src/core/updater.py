"""Mod update checking via UpdateKeys with caching, parallel fetches, and offline handling."""

from __future__ import annotations

import json
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from src.core.mod_installer import install_mod_zip
from src.core.mod_scanner import ModInfo
from src.core.nexus_installer import install_from_nexus
from src.core.versioning import is_newer_version

__all__ = [
    "GitHubUpdateProvider",
    "NexusUpdateProvider",
    "RemoteReleaseInfo",
    "UpdateChecker",
    "UpdateProvider",
    "UpdateResult",
    "can_direct_update",
    "check_smapi_update",
    "install_mod_update",
    "is_newer_version",
]


@dataclass(frozen=True)
class RemoteReleaseInfo:
    """Stateless release metadata returned by an update provider."""

    version: str
    url: str
    download_url: str = ""


@dataclass(frozen=True)
class UpdateResult:
    """Result of checking a single mod for updates."""

    folder_name: str
    mod_name: str
    current_version: str
    latest_version: str = ""
    url: str = ""
    download_url: str = ""
    update_key: str = ""
    has_update: bool = False
    error: str | None = None


class UpdateProvider(Protocol):
    """Interface for resolving latest version info from a SMAPI UpdateKey."""

    def supports(self, update_key: str) -> bool: ...

    def fetch_latest(self, update_key: str, timeout: float = 5.0) -> tuple[str, str] | None: ...


class GitHubUpdateProvider:
    """Checks GitHub Releases API for `GitHub:owner/repo` UpdateKeys."""

    def __init__(self, token: str = "") -> None:
        self.token = token.strip()

    def supports(self, update_key: str) -> bool:
        return update_key.lower().startswith("github:") and "/" in update_key.split(":", 1)[1]

    def fetch_release(self, update_key: str, timeout: float = 5.0) -> RemoteReleaseInfo | None:
        """Fetch latest release metadata (stateless and thread-safe)."""
        repo = update_key.split(":", 1)[1].strip()
        api_url = f"https://api.github.com/repos/{repo}/releases/latest"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "SVMM-UpdateChecker",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        tag = str(payload.get("tag_name") or "").strip()
        html_url = str(payload.get("html_url") or f"https://github.com/{repo}/releases").strip()
        if not tag:
            return None

        zip_url = ""
        assets = payload.get("assets")
        if isinstance(assets, list):
            for asset in assets:
                if isinstance(asset, dict):
                    dl = str(asset.get("browser_download_url") or "").strip()
                    if dl.lower().endswith(".zip") and dl.startswith("https://"):
                        zip_url = dl
                        break

        return RemoteReleaseInfo(
            version=tag.lstrip("vV"),
            url=html_url,
            download_url=zip_url,
        )

    def fetch_latest(self, update_key: str, timeout: float = 5.0) -> tuple[str, str] | None:
        info = self.fetch_release(update_key, timeout=timeout)
        if info is None:
            return None
        return info.version, info.url


class NexusUpdateProvider:
    """Checks Nexus Mods API v1 for `Nexus:<mod_id>` UpdateKeys when an API key is configured."""

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key.strip()

    def _extract_mod_id(self, update_key: str) -> str | None:
        if not update_key.lower().startswith("nexus:"):
            return None
        raw_id = update_key.split(":", 1)[1].split("@", 1)[0].strip()
        return raw_id if raw_id.isdigit() else None

    def supports(self, update_key: str) -> bool:
        return bool(self.api_key) and self._extract_mod_id(update_key) is not None

    def fetch_release(self, update_key: str, timeout: float = 5.0) -> RemoteReleaseInfo | None:
        """Fetch latest Nexus Mods version info (stateless and thread-safe)."""
        mod_id = self._extract_mod_id(update_key)
        if not mod_id or not self.api_key:
            return None
        api_url = f"https://api.nexusmods.com/v1/games/stardewvalley/mods/{mod_id}.json"
        headers = {
            "apikey": self.api_key,
            "Accept": "application/json",
            "User-Agent": "SVMM-UpdateChecker",
        }
        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        version = str(payload.get("version") or "").strip()
        if not version:
            return None
        return RemoteReleaseInfo(
            version=version.lstrip("vV"),
            url=f"https://www.nexusmods.com/stardewvalley/mods/{mod_id}",
            download_url="",
        )

    def fetch_latest(self, update_key: str, timeout: float = 5.0) -> tuple[str, str] | None:
        info = self.fetch_release(update_key, timeout=timeout)
        if info is None:
            return None
        return info.version, info.url


def _query_provider(
    provider: UpdateProvider, update_key: str, timeout: float
) -> RemoteReleaseInfo | None:
    fetch_release = getattr(provider, "fetch_release", None)
    if callable(fetch_release):
        release = fetch_release(update_key, timeout=timeout)
        return release if isinstance(release, RemoteReleaseInfo) else None
    latest = provider.fetch_latest(update_key, timeout=timeout)
    if latest is None:
        return None
    return RemoteReleaseInfo(version=latest[0], url=latest[1], download_url="")


class UpdateChecker:
    """Checks mods against UpdateProviders with JSON file caching and parallel HTTP fetches."""

    def __init__(
        self,
        providers: Sequence[UpdateProvider] | None = None,
        cache_path: str | Path | None = None,
        cache_ttl_seconds: float = 3600.0,
        max_workers: int = 6,
    ) -> None:
        self.providers: list[UpdateProvider] = (
            list(providers) if providers is not None else [GitHubUpdateProvider()]
        )
        self.cache_path = Path(cache_path) if cache_path else None
        self.cache_ttl_seconds = cache_ttl_seconds
        self.max_workers = max(1, max_workers)

    def _load_cache(self) -> dict[str, dict[str, object]]:
        if not self.cache_path or not self.cache_path.is_file():
            return {}
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_cache(self, cache: dict[str, dict[str, object]]) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")
        except OSError:
            pass

    def check_mods(self, mods: list[ModInfo], timeout: float = 5.0) -> list[UpdateResult]:
        """Check mods with supported UpdateKeys, fetching uncached keys in parallel."""
        cache = self._load_cache()
        now = time.time()

        # Prepare per-mod work items while deduplicating identical UpdateKeys
        entries: list[tuple[ModInfo, str, RemoteReleaseInfo | None]] = []
        keys_to_fetch: dict[str, UpdateProvider] = {}

        for mod in mods:
            supported_key = next(
                (k for k in mod.update_keys if any(p.supports(k) for p in self.providers)),
                None,
            )
            if supported_key is None:
                continue

            cached_info: RemoteReleaseInfo | None = None
            cached = cache.get(supported_key)
            if isinstance(cached, dict):
                ts = cached.get("timestamp")
                ver = cached.get("version")
                url = cached.get("url")
                dl = cached.get("download_url", "")
                if (
                    isinstance(ts, (int, float))
                    and (now - ts) < self.cache_ttl_seconds
                    and isinstance(ver, str)
                    and isinstance(url, str)
                ):
                    cached_info = RemoteReleaseInfo(
                        version=ver,
                        url=url,
                        download_url=dl if isinstance(dl, str) else "",
                    )

            entries.append((mod, supported_key, cached_info))
            if cached_info is None and supported_key not in keys_to_fetch:
                keys_to_fetch[supported_key] = next(
                    p for p in self.providers if p.supports(supported_key)
                )

        fetched: dict[str, RemoteReleaseInfo | None] = {}
        errors: dict[str, str] = {}
        cache_dirty = False

        if keys_to_fetch:

            def _fetch_one(
                item: tuple[str, UpdateProvider],
            ) -> tuple[str, RemoteReleaseInfo | None, str | None]:
                key, provider = item
                try:
                    return key, _query_provider(provider, key, timeout), None
                except (
                    urllib.error.URLError,
                    TimeoutError,
                    OSError,
                    json.JSONDecodeError,
                ) as exc:
                    return key, None, f"Update check failed: {exc}"

            workers = min(self.max_workers, len(keys_to_fetch))
            if workers <= 1:
                outcomes = [_fetch_one(item) for item in keys_to_fetch.items()]
            else:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    outcomes = list(pool.map(_fetch_one, keys_to_fetch.items()))

            for key, info, err in outcomes:
                if err is not None:
                    errors[key] = err
                    continue
                fetched[key] = info
                if info is not None:
                    cache[key] = {
                        "timestamp": now,
                        "version": info.version,
                        "url": info.url,
                        "download_url": info.download_url,
                    }
                    cache_dirty = True

        if cache_dirty:
            self._save_cache(cache)

        results: list[UpdateResult] = []
        for mod, supported_key, cached_info in entries:
            if supported_key in errors:
                results.append(
                    UpdateResult(
                        folder_name=mod.folder_name,
                        mod_name=mod.name,
                        current_version=mod.version,
                        update_key=supported_key,
                        error=errors[supported_key],
                    )
                )
                continue

            info = cached_info if cached_info is not None else fetched.get(supported_key)
            if info is None:
                continue

            results.append(
                UpdateResult(
                    folder_name=mod.folder_name,
                    mod_name=mod.name,
                    current_version=mod.version,
                    latest_version=info.version,
                    url=info.url,
                    download_url=info.download_url,
                    update_key=supported_key,
                    has_update=is_newer_version(mod.version, info.version),
                )
            )

        return results


def install_mod_update(
    result: UpdateResult,
    modpack_dir: str | Path,
    nexus_api_key: str = "",
    github_token: str = "",
    timeout: float = 30.0,
) -> list[str]:
    """Download and install an available mod update into modpack_dir."""
    key_lower = result.update_key.lower()
    if key_lower.startswith("nexus:"):
        mod_id = result.update_key.split(":", 1)[1].split("@", 1)[0].strip()
        return install_from_nexus(mod_id, nexus_api_key, modpack_dir, timeout=timeout)

    if key_lower.startswith("github:") and result.download_url.startswith("https://"):
        headers = {"User-Agent": "SVMM-UpdateChecker"}
        if github_token.strip():
            headers["Authorization"] = f"Bearer {github_token.strip()}"
        req = urllib.request.Request(result.download_url, headers=headers)
        with tempfile.TemporaryDirectory() as tmp_dir:
            zip_path = Path(tmp_dir) / f"{result.folder_name.replace('/', '_')}.zip"
            with urllib.request.urlopen(req, timeout=timeout) as resp, zip_path.open("wb") as dst:
                shutil.copyfileobj(resp, dst)
            return install_mod_zip(zip_path, modpack_dir)

    raise ValueError("No direct .zip download available for this release; open the release page.")


def can_direct_update(result: UpdateResult, has_nexus_key: bool = False) -> bool:
    """Return True if result can be updated directly via install_mod_update()."""
    if not result.has_update:
        return False
    key_lower = result.update_key.lower()
    if key_lower.startswith("github:") and result.download_url.startswith("https://"):
        return True
    if key_lower.startswith("nexus:") and has_nexus_key:
        return True
    return False


def check_smapi_update(
    installed_version: str | None,
    github_token: str = "",
    cache_path: str | Path | None = None,
    cache_ttl_seconds: float = 3600.0,
) -> tuple[str, str] | None:
    """Return (latest_version, release_url) if a newer SMAPI release exists, else None."""
    if not installed_version or not installed_version.strip():
        return None

    dummy_smapi = ModInfo(
        folder_name="SMAPI",
        name="SMAPI",
        version=installed_version.strip(),
        path=Path("."),
        update_keys=("GitHub:Pathoschild/SMAPI",),
    )
    checker = UpdateChecker(
        providers=[GitHubUpdateProvider(token=github_token)],
        cache_path=cache_path,
        cache_ttl_seconds=cache_ttl_seconds,
    )
    results = checker.check_mods([dummy_smapi])
    if results and results[0].has_update and not results[0].error:
        return results[0].latest_version, results[0].url
    return None
