"""Configuration management for Stardew Valley Mod Manager."""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, TypedDict

DEFAULT_GAME_PATH = r"C:\Program Files (x86)\Steam\steamapps\common\Stardew Valley"

_INVALID_PROFILE_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ProfileData(TypedDict):
    """Schema for a single modpack profile entry."""

    name: str
    enabled_mods: list[str]


class AppConfig(TypedDict):
    """Schema for the root SVMM configuration file."""

    game_path: str
    active_profile: str
    appearance_mode: str
    theme: str
    ui_layout: str
    mod_view_mode: str
    custom_theme: dict[str, str]
    github_token: str
    nexus_api_key: str
    auto_backup_saves: bool
    max_auto_backups: int
    launch_via_steam: bool
    launch_args: str
    save_bindings: dict[str, str]
    profiles: dict[str, ProfileData]


DEFAULT_CUSTOM_THEME: dict[str, str] = {
    "mode": "dark",
    "bg_app": "#11141A",
    "bg_sidebar": "#161A22",
    "surface": "#1B2029",
    "accent": "#2563EB",
    "success": "#16A34A",
    "text_primary": "#F1F5F9",
}

DEFAULT_CONFIG: AppConfig = {
    "game_path": DEFAULT_GAME_PATH,
    "active_profile": "Default",
    "appearance_mode": "dark",
    "theme": "Switch Dark",
    "ui_layout": "switch",
    "mod_view_mode": "grid",
    "custom_theme": dict(DEFAULT_CUSTOM_THEME),
    "github_token": "",
    "nexus_api_key": "",
    "auto_backup_saves": False,
    "max_auto_backups": 5,
    "launch_via_steam": False,
    "launch_args": "",
    "save_bindings": {},
    "profiles": {
        "Default": {
            "name": "Default",
            "enabled_mods": [],
        }
    },
}


def detect_game_path() -> str:
    """Return the first existing common Stardew Valley install path, or default."""
    if sys.platform == "win32":
        candidates = [
            Path(r"C:\Program Files (x86)\Steam\steamapps\common\Stardew Valley"),
            Path(r"C:\Program Files\Steam\steamapps\common\Stardew Valley"),
            Path(r"D:\Steam\steamapps\common\Stardew Valley"),
            Path(r"D:\SteamLibrary\steamapps\common\Stardew Valley"),
            Path(r"C:\Program Files (x86)\GOG Galaxy\Games\Stardew Valley"),
        ]
    elif sys.platform == "darwin":
        home = Path.home()
        candidates = [
            home
            / "Library/Application Support/Steam/steamapps/common"
            / "Stardew Valley/Contents/MacOS",
        ]
    else:
        home = Path.home()
        candidates = [
            home / ".steam/steam/steamapps/common/Stardew Valley",
            home / ".local/share/Steam/steamapps/common/Stardew Valley",
        ]

    for candidate in candidates:
        if candidate.is_dir():
            return str(candidate)
    return DEFAULT_GAME_PATH


def validate_profile_name(name: str) -> str:
    """Validate and normalize a profile name for safe use as a folder name."""
    clean = name.strip()
    if not clean:
        raise ValueError("Profile name cannot be empty.")
    if clean in (".", "..") or clean.endswith((".", " ")):
        raise ValueError("Profile name cannot end with a dot or space.")
    if _INVALID_PROFILE_CHARS_RE.search(clean):
        raise ValueError('Profile name contains invalid characters (< > : " / \\ | ? *).')
    return clean


class ConfigManager:
    """Loads, validates, and persists SVMM configuration in JSON format."""

    def __init__(self, config_path: str | Path = Path("SVMM_Data") / "config.json") -> None:
        self.config_path = Path(config_path)
        self._lock = threading.RLock()
        self.data: AppConfig = self.load()

    def load(self) -> AppConfig:
        """Load configuration from disk, creating defaults if missing or invalid."""
        with self._lock:
            if not self.config_path.exists():
                self.data = copy.deepcopy(DEFAULT_CONFIG)
                self.data["game_path"] = detect_game_path()
                self.save()
                return self.data

            try:
                raw_text = self.config_path.read_text(encoding="utf-8")
                loaded = json.loads(raw_text)
                if not isinstance(loaded, dict):
                    raise ValueError("Configuration root must be a JSON object.")
            except (OSError, ValueError, json.JSONDecodeError):
                self.data = copy.deepcopy(DEFAULT_CONFIG)
                self.data["game_path"] = detect_game_path()
                self.save()
                return self.data

            self.data = self._normalize_config(loaded)
            return self.data

    def save(self) -> None:
        """Atomically persist the current configuration to disk."""
        with self._lock:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self.data, indent=2, ensure_ascii=False) + "\n"
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{self.config_path.name}.",
                suffix=".tmp",
                dir=str(self.config_path.parent),
            )
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_path, self.config_path)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise

    def _normalize_config(self, raw: dict[str, Any]) -> AppConfig:
        """Ensure required top-level keys and at least one valid profile exist."""
        normalized: AppConfig = copy.deepcopy(DEFAULT_CONFIG)

        if isinstance(raw.get("game_path"), str):
            normalized["game_path"] = raw["game_path"]

        mode = raw.get("appearance_mode")
        if isinstance(mode, str) and mode.lower() in ("dark", "light", "system"):
            normalized["appearance_mode"] = mode.lower()

        raw_theme = raw.get("theme")
        if isinstance(raw_theme, str) and raw_theme.strip():
            normalized["theme"] = raw_theme.strip()
        elif normalized["appearance_mode"] == "light":
            normalized["theme"] = "Daylight"

        raw_layout = raw.get("ui_layout")
        if isinstance(raw_layout, str) and raw_layout.lower() in ("switch", "classic"):
            normalized["ui_layout"] = raw_layout.lower()

        raw_view = raw.get("mod_view_mode")
        if isinstance(raw_view, str) and raw_view.lower() in ("grid", "list"):
            normalized["mod_view_mode"] = raw_view.lower()

        raw_custom = raw.get("custom_theme")
        if isinstance(raw_custom, dict):
            clean_custom = dict(DEFAULT_CUSTOM_THEME)
            c_mode = str(raw_custom.get("mode", "")).lower()
            if c_mode in ("dark", "light"):
                clean_custom["mode"] = c_mode
            for key in ("bg_app", "bg_sidebar", "surface", "accent", "success", "text_primary"):
                val = raw_custom.get(key)
                if isinstance(val, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", val.strip()):
                    clean_custom[key] = val.strip().upper()
            normalized["custom_theme"] = clean_custom

        token = raw.get("github_token")
        if isinstance(token, str):
            normalized["github_token"] = token.strip()

        nexus_key = raw.get("nexus_api_key")
        if isinstance(nexus_key, str):
            normalized["nexus_api_key"] = nexus_key.strip()

        auto_backup = raw.get("auto_backup_saves")
        if isinstance(auto_backup, bool):
            normalized["auto_backup_saves"] = auto_backup

        max_backups = raw.get("max_auto_backups")
        if isinstance(max_backups, int) and max_backups >= 1:
            normalized["max_auto_backups"] = max_backups

        via_steam = raw.get("launch_via_steam")
        if isinstance(via_steam, bool):
            normalized["launch_via_steam"] = via_steam

        l_args = raw.get("launch_args")
        if isinstance(l_args, str):
            normalized["launch_args"] = l_args.strip()

        raw_profiles = raw.get("profiles")
        if isinstance(raw_profiles, dict) and raw_profiles:
            profiles: dict[str, ProfileData] = {}
            for profile_id, profile_data in raw_profiles.items():
                if not isinstance(profile_id, str) or not isinstance(profile_data, dict):
                    continue
                name = profile_data.get("name")
                enabled_mods = profile_data.get("enabled_mods")
                profiles[profile_id] = {
                    "name": name if isinstance(name, str) and name.strip() else profile_id,
                    "enabled_mods": [m for m in enabled_mods if isinstance(m, str)]
                    if isinstance(enabled_mods, list)
                    else [],
                }
            if profiles:
                normalized["profiles"] = profiles

        active_profile = raw.get("active_profile")
        if isinstance(active_profile, str) and active_profile in normalized["profiles"]:
            normalized["active_profile"] = active_profile
        else:
            normalized["active_profile"] = next(iter(normalized["profiles"]))

        raw_bindings = raw.get("save_bindings")
        if isinstance(raw_bindings, dict):
            normalized["save_bindings"] = {
                str(save_folder): str(pid)
                for save_folder, pid in raw_bindings.items()
                if isinstance(save_folder, str)
                and isinstance(pid, str)
                and pid in normalized["profiles"]
            }

        return normalized

    @property
    def game_path(self) -> str:
        """Return the configured Stardew Valley installation path."""
        return str(self.data.get("game_path", DEFAULT_GAME_PATH))

    @game_path.setter
    def game_path(self, path: str | Path) -> None:
        self.data["game_path"] = str(path)
        self.save()

    @property
    def appearance_mode(self) -> str:
        """Return the configured UI appearance mode ('dark', 'light', or 'system')."""
        return str(self.data.get("appearance_mode", "dark"))

    @appearance_mode.setter
    def appearance_mode(self, mode: str) -> None:
        clean = mode.lower()
        if clean not in ("dark", "light", "system"):
            raise ValueError(f"Unsupported appearance mode: {mode}")
        self.data["appearance_mode"] = clean
        self.save()

    @property
    def theme(self) -> str:
        """Return the active UI theme name."""
        return str(self.data.get("theme", "Switch Dark"))

    @theme.setter
    def theme(self, name: str) -> None:
        with self._lock:
            self.data["theme"] = name.strip() or "Switch Dark"
            self.save()

    @property
    def ui_layout(self) -> str:
        """Return the active UI layout ('switch' or 'classic')."""
        val = str(self.data.get("ui_layout", "switch")).lower()
        return val if val in ("switch", "classic") else "switch"

    @ui_layout.setter
    def ui_layout(self, layout: str) -> None:
        clean = layout.strip().lower()
        if clean not in ("switch", "classic"):
            raise ValueError(f"Unsupported UI layout: {layout}")
        with self._lock:
            self.data["ui_layout"] = clean
            self.save()

    @property
    def mod_view_mode(self) -> str:
        """Return preferred Mod Library display mode ('grid' or 'list')."""
        val = str(self.data.get("mod_view_mode", "grid")).lower()
        return val if val in ("grid", "list") else "grid"

    @mod_view_mode.setter
    def mod_view_mode(self, mode: str) -> None:
        clean = mode.strip().lower()
        if clean not in ("grid", "list"):
            raise ValueError(f"Unsupported mod view mode: {mode}")
        with self._lock:
            self.data["mod_view_mode"] = clean
            self.save()

    @property
    def custom_theme(self) -> dict[str, str]:
        """Return the user's custom theme color map."""
        raw = self.data.get("custom_theme")
        if isinstance(raw, dict):
            return {str(k): str(v) for k, v in raw.items()}
        return dict(DEFAULT_CUSTOM_THEME)

    @custom_theme.setter
    def custom_theme(self, palette: dict[str, str]) -> None:
        clean = dict(DEFAULT_CUSTOM_THEME)
        c_mode = str(palette.get("mode", "")).lower()
        if c_mode in ("dark", "light"):
            clean["mode"] = c_mode
        for key in ("bg_app", "bg_sidebar", "surface", "accent", "success", "text_primary"):
            val = palette.get(key, "")
            if isinstance(val, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", val.strip()):
                clean[key] = val.strip().upper()
        self.data["custom_theme"] = clean
        self.save()

    @property
    def github_token(self) -> str:
        """Return optional user-configured GitHub token for higher API rate limits."""
        return str(self.data.get("github_token", ""))

    @github_token.setter
    def github_token(self, token: str) -> None:
        self.data["github_token"] = token.strip()
        self.save()

    @property
    def nexus_api_key(self) -> str:
        """Return optional user-configured Nexus Mods API key."""
        return str(self.data.get("nexus_api_key", ""))

    @nexus_api_key.setter
    def nexus_api_key(self, key: str) -> None:
        self.data["nexus_api_key"] = key.strip()
        self.save()

    @property
    def auto_backup_saves(self) -> bool:
        """Return whether saves are automatically backed up before modded launches."""
        return bool(self.data.get("auto_backup_saves", False))

    @auto_backup_saves.setter
    def auto_backup_saves(self, enabled: bool) -> None:
        self.data["auto_backup_saves"] = bool(enabled)
        self.save()

    @property
    def max_auto_backups(self) -> int:
        """Return maximum number of automatic save backups to retain."""
        val = self.data.get("max_auto_backups", 5)
        return val if isinstance(val, int) and val >= 1 else 5

    @max_auto_backups.setter
    def max_auto_backups(self, count: int) -> None:
        if not isinstance(count, int) or count < 1:
            raise ValueError("max_auto_backups must be an integer >= 1.")
        with self._lock:
            self.data["max_auto_backups"] = count
            self.save()

    @property
    def launch_via_steam(self) -> bool:
        """Return whether to launch via Steam URI (steam://rungameid/413150)."""
        return bool(self.data.get("launch_via_steam", False))

    @launch_via_steam.setter
    def launch_via_steam(self, enabled: bool) -> None:
        self.data["launch_via_steam"] = bool(enabled)
        self.save()

    @property
    def launch_args(self) -> str:
        """Return optional custom CLI arguments passed to the game executable."""
        return str(self.data.get("launch_args", ""))

    @launch_args.setter
    def launch_args(self, args: str) -> None:
        self.data["launch_args"] = args.strip()
        self.save()

    @property
    def active_profile(self) -> str:
        """Return the active profile ID."""
        return str(self.data["active_profile"])

    @active_profile.setter
    def active_profile(self, profile_id: str) -> None:
        if profile_id not in self.data["profiles"]:
            raise KeyError(f"Profile '{profile_id}' does not exist.")
        self.data["active_profile"] = profile_id
        self.save()

    @property
    def profiles(self) -> dict[str, ProfileData]:
        """Return the mapping of profile IDs to profile data."""
        return self.data["profiles"]

    def get_enabled_mods(self, profile_id: str | None = None) -> list[str]:
        """Return enabled mod folder names for the given or active profile."""
        pid = profile_id or self.active_profile
        profile = self.profiles.get(pid)
        if profile is None:
            return []
        return list(profile.get("enabled_mods", []))

    def set_enabled_mods(self, mods: list[str], profile_id: str | None = None) -> None:
        """Update enabled mod folder names for the given or active profile."""
        pid = profile_id or self.active_profile
        if pid not in self.profiles:
            raise KeyError(f"Profile '{pid}' does not exist.")
        self.profiles[pid]["enabled_mods"] = list(dict.fromkeys(mods))
        self.save()

    def create_profile(self, profile_id: str, display_name: str | None = None) -> str:
        """Validate, create a new profile, save configuration, and return its ID."""
        with self._lock:
            clean_id = validate_profile_name(profile_id)
            if clean_id in self.profiles:
                raise ValueError(f"Profile '{clean_id}' already exists.")
            self.profiles[clean_id] = {
                "name": display_name.strip() if display_name and display_name.strip() else clean_id,
                "enabled_mods": [],
            }
            self.save()
            return clean_id

    def delete_profile(self, profile_id: str) -> None:
        """Delete a profile, ensuring at least one profile always remains."""
        with self._lock:
            if profile_id not in self.profiles:
                raise KeyError(f"Profile '{profile_id}' does not exist.")
            if len(self.profiles) <= 1:
                raise ValueError("Cannot delete the last remaining profile.")
            del self.profiles[profile_id]
            self.data["save_bindings"] = {
                s: pid for s, pid in self.save_bindings.items() if pid != profile_id
            }
            if self.active_profile == profile_id:
                self.data["active_profile"] = next(iter(self.profiles))
            self.save()

    def export_profile(self, export_path: str | Path, profile_id: str | None = None) -> None:
        """Export a profile's metadata and enabled mod list to a JSON file."""
        pid = profile_id or self.active_profile
        if pid not in self.profiles:
            raise KeyError(f"Profile '{pid}' does not exist.")
        payload = {
            "profile_id": pid,
            "name": self.profiles[pid]["name"],
            "enabled_mods": self.get_enabled_mods(pid),
        }
        Path(export_path).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def import_profile(self, import_path: str | Path) -> str:
        """Import a profile JSON file and return the created profile ID."""
        raw = json.loads(Path(import_path).read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("Imported profile must be a JSON object.")

        base_name = str(raw.get("profile_id") or raw.get("name") or "Imported").strip()
        clean_base = validate_profile_name(base_name)
        candidate = clean_base
        idx = 1
        while candidate in self.profiles:
            candidate = f"{clean_base}_{idx}"
            idx += 1

        display_name = str(raw.get("name") or candidate).strip() or candidate
        enabled_raw = raw.get("enabled_mods", [])
        enabled_mods = (
            [m for m in enabled_raw if isinstance(m, str)] if isinstance(enabled_raw, list) else []
        )
        self.create_profile(candidate, display_name)
        self.set_enabled_mods(enabled_mods, candidate)
        return candidate

    def duplicate_profile(self, source_id: str, new_id: str | None = None) -> str:
        """Duplicate an existing profile's configuration and return the new profile ID."""
        if source_id not in self.profiles:
            raise KeyError(f"Profile '{source_id}' does not exist.")
        if new_id is not None:
            target_id = validate_profile_name(new_id)
            if target_id in self.profiles:
                raise ValueError(f"Profile '{target_id}' already exists.")
        else:
            idx = 1
            target_id = f"{source_id}_copy"
            while target_id in self.profiles:
                idx += 1
                target_id = f"{source_id}_copy_{idx}"

        self.profiles[target_id] = {
            "name": target_id,
            "enabled_mods": self.get_enabled_mods(source_id),
        }
        self.save()
        return target_id

    def rename_profile(self, old_id: str, new_id: str) -> str:
        """Rename an existing profile ID and return the validated new ID."""
        if old_id not in self.profiles:
            raise KeyError(f"Profile '{old_id}' does not exist.")
        clean_new = validate_profile_name(new_id)
        if clean_new == old_id:
            return old_id
        if clean_new in self.profiles:
            raise ValueError(f"Profile '{clean_new}' already exists.")

        rebuilt: dict[str, ProfileData] = {}
        for pid, pdata in self.profiles.items():
            if pid == old_id:
                rebuilt[clean_new] = {
                    "name": clean_new,
                    "enabled_mods": list(pdata.get("enabled_mods", [])),
                }
            else:
                rebuilt[pid] = pdata

        self.data["profiles"] = rebuilt
        self.data["save_bindings"] = {
            s: (clean_new if pid == old_id else pid) for s, pid in self.save_bindings.items()
        }
        if self.active_profile == old_id:
            self.data["active_profile"] = clean_new
        self.save()
        return clean_new

    @property
    def save_bindings(self) -> dict[str, str]:
        """Return mapping of farm save folder names to bound profile IDs."""
        return dict(self.data.get("save_bindings", {}))

    def bind_save(self, save_folder: str, profile_id: str | None) -> None:
        """Bind a farm save folder to profile_id, or unbind if profile_id is None."""
        bindings = dict(self.data.get("save_bindings", {}))
        if profile_id is None:
            bindings.pop(save_folder, None)
        else:
            if profile_id not in self.profiles:
                raise KeyError(f"Profile '{profile_id}' does not exist.")
            bindings[save_folder] = profile_id
        self.data["save_bindings"] = bindings
        self.save()

    def get_saves_for_profile(self, profile_id: str | None = None) -> list[str]:
        """Return all farm save folder names bound to the given or active profile."""
        pid = profile_id or self.active_profile
        return [s for s, bound in self.save_bindings.items() if bound == pid]
