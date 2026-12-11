"""Controller for Modded (SMAPI) and Vanilla game launching with pre-launch checks."""

from __future__ import annotations

import threading
from tkinter import messagebox
from typing import TYPE_CHECKING

from src.app.helpers import sync_and_launch_modded_profile
from src.core.asset_conflicts import detect_asset_conflicts, format_asset_conflicts
from src.core.dependencies import analyze_mod_dependencies, format_issue_summary
from src.core.launcher import get_installed_smapi_version, launch_game
from src.core.mod_manager import unlink_game_mods

if TYPE_CHECKING:
    from src.app.window import SVModManagerApp


class LaunchController:
    """Runs pre-launch dependency/conflict/save-binding checks and starts Stardew Valley."""

    def __init__(self, app: SVModManagerApp) -> None:
        self.app = app

    def launch_modded(self) -> None:
        game_path = self.app.top_bar.get_path()
        self.app.on_game_path_changed(game_path)
        active = self.app.config_manager.active_profile
        enabled = self.app.config_manager.get_enabled_mods(active)
        smapi_ver = get_installed_smapi_version(game_path)

        issues = analyze_mod_dependencies(
            self.app.mods.current_mods, set(enabled), smapi_version=smapi_ver
        )
        conflicts = detect_asset_conflicts(self.app.mods.current_mods, set(enabled))

        other_bound = [
            f"{save} → {pid}"
            for save, pid in sorted(self.app.config_manager.save_bindings.items())
            if pid != active
        ]
        own_bound = self.app.config_manager.get_saves_for_profile(active)

        sections: list[str] = []
        if issues:
            sections.append(
                "Dependency / Version Issues:\n"
                + format_issue_summary(issues, self.app.mods.current_mods)
            )
        if conflicts:
            sections.append(
                "Content Patcher Asset Conflicts:\n" + format_asset_conflicts(conflicts)
            )
        if other_bound and not own_bound:
            preview = "\n".join(f"• {entry}" for entry in other_bound[:5])
            sections.append(
                "Save-to-Modpack Binding Notice (avoid loading farms bound to other profiles):\n"
                + preview
            )

        if sections:
            proceed = messagebox.askyesno(
                "Pre-Launch Warnings",
                f"Issues detected in modpack '{active}':\n\n"
                + "\n\n".join(sections)
                + "\n\nLaunch SMAPI anyway?",
            )
            if not proceed:
                return

        auto_backup = self.app.config_manager.auto_backup_saves
        max_auto = self.app.config_manager.max_auto_backups
        launch_args = self.app.config_manager.launch_args
        via_steam = self.app.config_manager.launch_via_steam

        self.app.launch_bar.set_busy(True)
        self.app.set_status(f"Syncing '{active}' and launching SMAPI...", level="info")

        def worker() -> None:
            ok, msg = sync_and_launch_modded_profile(
                self.app.paths,
                self.app.config_manager,
                active,
                game_path=game_path,
                enabled_mods=enabled,
                auto_backup=auto_backup,
                max_auto_backups=max_auto,
                launch_args=launch_args,
                via_steam=via_steam,
                bound_farms_only=bool(own_bound),
            )
            self.app.safe_ui(lambda: self._on_launch_complete(ok, msg))

        threading.Thread(target=worker, daemon=True).start()

    def launch_vanilla(self) -> None:
        game_path = self.app.top_bar.get_path()
        self.app.on_game_path_changed(game_path)
        launch_args = self.app.config_manager.launch_args
        via_steam = self.app.config_manager.launch_via_steam

        self.app.launch_bar.set_busy(True)
        self.app.set_status("Unlinking Mods and launching Vanilla...", level="info")

        def worker() -> None:
            ok, msg = unlink_game_mods(game_path)
            if ok:
                ok, msg = launch_game(
                    game_path,
                    modded=False,
                    launch_args=launch_args,
                    launch_via_steam=via_steam,
                )
            self.app.safe_ui(lambda: self._on_launch_complete(ok, msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_launch_complete(self, ok: bool, msg: str) -> None:
        self.app.launch_bar.set_busy(False)
        self.app.set_status(msg, level="success" if ok else "error")
