"""Shared OS and profile-launching helpers used by GUI and CLI entry points."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from src.app.paths import AppPaths
from src.core.config import ConfigManager
from src.core.launcher import launch_game
from src.core.mod_manager import link_game_mods, sync_profile
from src.core.save_backup import create_save_backup, get_default_saves_dir, prune_auto_backups


def open_in_file_manager(target: Path) -> None:
    """Open a file or directory using the OS default handler."""
    if sys.platform == "win32":
        os.startfile(str(target))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


def sync_and_launch_modded_profile(
    paths: AppPaths,
    config_manager: ConfigManager,
    profile_id: str,
    *,
    game_path: str | None = None,
    enabled_mods: list[str] | None = None,
    auto_backup: bool | None = None,
    max_auto_backups: int | None = None,
    launch_args: str | None = None,
    via_steam: bool | None = None,
    bound_farms_only: bool = False,
) -> tuple[bool, str]:
    """Run optional save auto-backup, sync profile junctions, link Mods, and launch SMAPI."""
    resolved_game_path = game_path if game_path is not None else config_manager.game_path
    resolved_enabled = (
        enabled_mods if enabled_mods is not None else config_manager.get_enabled_mods(profile_id)
    )
    do_backup = auto_backup if auto_backup is not None else config_manager.auto_backup_saves
    keep_backups = (
        max_auto_backups if max_auto_backups is not None else config_manager.max_auto_backups
    )
    args = launch_args if launch_args is not None else config_manager.launch_args
    steam = via_steam if via_steam is not None else config_manager.launch_via_steam

    try:
        if do_backup:
            saves_dir = get_default_saves_dir()
            if saves_dir.is_dir():
                bound_farms = (
                    config_manager.get_saves_for_profile(profile_id) if bound_farms_only else None
                )
                selected = bound_farms if bound_farms else None
                create_save_backup(
                    saves_dir,
                    paths.save_backups_dir,
                    label="auto",
                    selected_farms=selected,
                )
                prune_auto_backups(paths.save_backups_dir, keep=keep_backups)

        modpack_dir = paths.modpacks_dir / profile_id
        modpack_dir.mkdir(parents=True, exist_ok=True)
        profile_dir = sync_profile(profile_id, resolved_enabled, modpack_dir, paths.profiles_dir)
        ok, msg = link_game_mods(resolved_game_path, profile_dir)
        if ok:
            ok, msg = launch_game(
                resolved_game_path,
                modded=True,
                launch_args=args,
                launch_via_steam=steam,
            )
        return ok, msg
    except OSError as exc:
        return False, f"Sync failed: {exc}"
