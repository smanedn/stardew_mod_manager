"""Controller for mod scanning, installing, uninstalling, dependencies, conflicts, and icons."""

from __future__ import annotations

import functools
import threading
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING

from src.app.helpers import open_in_file_manager
from src.core.asset_conflicts import detect_asset_conflicts
from src.core.dependencies import (
    analyze_mod_dependencies,
    resolve_enableable_dependencies,
)
from src.core.launcher import get_installed_smapi_version
from src.core.mod_icons import extract_nexus_mod_id, fetch_nexus_mod_thumbnail, load_mod_icon
from src.core.mod_installer import install_mod_archive, parse_dropped_archive_paths
from src.core.mod_manager import TrashedMod, restore_trashed_mod, uninstall_mod
from src.core.mod_scanner import ModInfo, scan_mod_pool
from src.core.nexus_installer import install_from_nexus
from src.core.nxm_handler import build_nxm_command, register_nxm_protocol
from src.ui.asset_conflict_dialog import AssetConflictDialog
from src.ui.mod_details_dialog import ModDetailsDialog
from src.ui.nexus_dialog import NexusBrowserDialog
from src.ui.trash_dialog import TrashBinDialog

if TYPE_CHECKING:
    from src.app.window import SVModManagerApp


class ModController:
    """Manages mod list state, archive/Nexus installs, trash bin, and dependency warnings."""

    def __init__(self, app: SVModManagerApp) -> None:
        self.app = app
        self._scan_generation = 0
        self.current_mods: list[ModInfo] = []

    def refresh_mods(self) -> None:
        self._scan_generation += 1
        generation = self._scan_generation
        active = self.app.config_manager.active_profile
        modpack_dir = self.app.profiles.active_modpack_dir()

        self.app.mod_list.set_loading(True, f"Scanning '{active}'...")

        def worker() -> None:
            mods = scan_mod_pool(modpack_dir)
            self.app.safe_ui(lambda: self._on_scan_complete(generation, active, mods))

        threading.Thread(target=worker, daemon=True).start()

    def _on_scan_complete(self, generation: int, profile_id: str, mods: list[ModInfo]) -> None:
        if generation != self._scan_generation:
            return
        self.current_mods = mods
        self.app.mod_list.set_loading(False)
        enabled = self.app.config_manager.get_enabled_mods(profile_id)
        self.app.mod_list.set_mods(mods, enabled, profile_id)
        self.refresh_dependency_warnings(set(enabled))
        self.app.updates.reapply_badges_to_mod_list()
        self.app.set_status(f"Found {len(mods)} mod(s) in modpack '{profile_id}'.", level="info")
        self._prefetch_mod_icons_async(generation, mods)

    def _prefetch_mod_icons_async(self, generation: int, mods: list[ModInfo]) -> None:
        api_key = self.app.config_manager.nexus_api_key.strip()
        if not api_key or not mods:
            return
        icons_dir = self.app.paths.mod_icons_dir

        def worker() -> None:
            for mod in mods:
                if generation != self._scan_generation:
                    return
                nexus_id = extract_nexus_mod_id(mod)
                if not nexus_id:
                    continue
                target = icons_dir / f"nexus_{nexus_id}.png"
                if target.is_file():
                    continue
                fetched = fetch_nexus_mod_thumbnail(nexus_id, api_key, icons_dir)
                if fetched is not None:
                    img = load_mod_icon(mod, icons_dir, size=84)
                    self.app.safe_ui(
                        functools.partial(self.app.mod_list.update_mod_icon, mod.folder_name, img)
                    )

        threading.Thread(target=worker, daemon=True).start()

    def on_mods_toggled(self, enabled_mods: list[str]) -> None:
        self.app.config_manager.set_enabled_mods(enabled_mods)
        self.app.profiles.refresh_profiles()
        self.refresh_dependency_warnings(set(enabled_mods))

    def refresh_dependency_warnings(self, enabled_set: set[str]) -> None:
        smapi_ver = get_installed_smapi_version(self.app.config_manager.game_path)
        issues = analyze_mod_dependencies(self.current_mods, enabled_set, smapi_version=smapi_ver)
        self.app.mod_list.set_issues(issues)
        fixable = resolve_enableable_dependencies(self.current_mods, enabled_set)
        self.app.mod_list.set_fixable_deps_count(len(fixable))

    def fix_missing_dependencies(self) -> None:
        active = self.app.config_manager.active_profile
        current = self.app.config_manager.get_enabled_mods(active)
        to_enable = resolve_enableable_dependencies(self.current_mods, set(current))
        if not to_enable:
            return
        updated = current + to_enable
        self.app.config_manager.set_enabled_mods(updated, active)
        self.app.mod_list.sync_enabled(updated)
        self.refresh_dependency_warnings(set(updated))
        self.app.set_status(
            f"Enabled {len(to_enable)} missing dependency mod(s): {', '.join(to_enable)}",
            level="success",
            auto_clear_ms=5000,
        )

    def install_zip(self) -> None:
        archive_path = filedialog.askopenfilename(
            title="Select Mod Archive (.zip, .7z, or .rar)",
            filetypes=[
                ("Mod archives", "*.zip *.7z *.rar"),
                ("Zip archives", "*.zip"),
                ("7z archives", "*.7z"),
                ("RAR archives", "*.rar"),
            ],
        )
        if not archive_path:
            return

        active = self.app.config_manager.active_profile
        modpack_dir = self.app.profiles.active_modpack_dir()
        self.app.mod_list.set_loading(True, f"Installing {Path(archive_path).name}...")

        def worker() -> None:
            try:
                installed = install_mod_archive(archive_path, modpack_dir)
                err = None
            except (OSError, ValueError) as exc:
                installed = []
                err = str(exc)
            self.app.safe_ui(lambda: self.on_install_complete(active, installed, err))

        threading.Thread(target=worker, daemon=True).start()

    def on_files_dropped(self, event: object) -> None:
        raw_data = str(getattr(event, "data", "") or "")
        archives = parse_dropped_archive_paths(raw_data)
        if not archives:
            self.app.set_status(
                "Drop .zip, .7z, or .rar mod archives to install them.",
                level="warning",
                auto_clear_ms=4000,
            )
            return

        active = self.app.config_manager.active_profile
        modpack_dir = self.app.profiles.active_modpack_dir()
        self.app.mod_list.set_loading(True, f"Installing {len(archives)} dropped archive(s)...")

        def worker() -> None:
            installed_all: list[str] = []
            err: str | None = None
            try:
                for archive in archives:
                    installed_all.extend(install_mod_archive(archive, modpack_dir))
            except (OSError, ValueError) as exc:
                err = str(exc)
            self.app.safe_ui(lambda: self.on_install_complete(active, installed_all, err))

        threading.Thread(target=worker, daemon=True).start()

    def handle_incoming_nxm_url(self, nxm_url: str) -> None:
        """Install an nxm:// URL forwarded to this running instance via single-instance IPC."""
        active = self.app.config_manager.active_profile
        modpack_dir = self.app.profiles.active_modpack_dir()
        api_key = self.app.config_manager.nexus_api_key
        self.app.set_status(f"Downloading mod via nxm:// into '{active}'...", level="info")
        self.app.lift()

        def worker() -> None:
            try:
                installed = install_from_nexus(nxm_url, api_key, modpack_dir)
                err = None
            except (OSError, ValueError) as exc:
                installed = []
                err = str(exc)
            self.app.safe_ui(lambda: self.on_install_complete(active, installed, err))

        threading.Thread(target=worker, daemon=True).start()

    def on_install_complete(self, profile_id: str, installed: list[str], error: str | None) -> None:
        self.app.mod_list.set_loading(False)
        if error:
            self.app.set_status(f"Install failed: {error}", level="error")
            self.refresh_mods()
            return

        current = self.app.config_manager.get_enabled_mods(profile_id)
        self.app.config_manager.set_enabled_mods(current + installed, profile_id)
        self.refresh_mods()
        self.app.set_status(
            f"Installed {', '.join(installed)} into '{profile_id}'.",
            level="success",
            auto_clear_ms=5000,
        )

    def open_nexus_dialog(self) -> None:
        active = self.app.config_manager.active_profile
        NexusBrowserDialog(
            self.app,
            initial_api_key=self.app.config_manager.nexus_api_key,
            modpack_dir=self.app.profiles.active_modpack_dir(),
            on_save_api_key=self._save_nexus_api_key,
            on_installed=lambda folders: self.on_install_complete(active, folders, None),
            on_register_nxm=self._register_nxm_handler,
        )

    def _register_nxm_handler(self) -> None:
        try:
            cmd = build_nxm_command(self.app.paths.is_frozen, self.app.paths.project_root)
            register_nxm_protocol(cmd)
            messagebox.showinfo(
                "nxm:// Registered",
                "Registered SVModManager for 'Mod Manager Download' (nxm://) links on Nexus Mods!",
            )
        except OSError as exc:
            messagebox.showerror("Registration Failed", str(exc))

    def _save_nexus_api_key(self, api_key: str) -> None:
        if api_key != self.app.config_manager.nexus_api_key:
            self.app.config_manager.nexus_api_key = api_key

    def show_mod_details(self, mod: ModInfo) -> None:
        ModDetailsDialog(
            self.app,
            mod=mod,
            on_open_folder=open_in_file_manager,
            on_uninstall=self.uninstall_single_mod,
        )

    def uninstall_single_mod(self, mod: ModInfo) -> None:
        active = self.app.config_manager.active_profile
        try:
            uninstall_mod(
                mod.folder_name,
                self.app.profiles.active_modpack_dir(),
                profiles_root=self.app.paths.profiles_dir,
                profile_id=active,
                trash_root=self.app.paths.trash_dir,
            )
        except (OSError, ValueError) as exc:
            self.app.set_status(f"Uninstall failed: {exc}", level="error")
            return

        remaining = [
            m for m in self.app.config_manager.get_enabled_mods(active) if m != mod.folder_name
        ]
        self.app.config_manager.set_enabled_mods(remaining, active)
        self.refresh_mods()
        self.app.set_status(
            f"Moved '{mod.name}' to Trash Bin (Tools ▾ → Mod Trash Bin to restore).",
            level="success",
            auto_clear_ms=5000,
        )

    def bulk_uninstall_mods(self, mods: list[ModInfo]) -> None:
        if not messagebox.askyesno(
            "Uninstall Selected Mods",
            f"Move {len(mods)} selected mod(s) to the Trash Bin?",
        ):
            return
        active = self.app.config_manager.active_profile
        modpack_dir = self.app.profiles.active_modpack_dir()
        removed: set[str] = set()
        for mod in mods:
            try:
                uninstall_mod(
                    mod.folder_name,
                    modpack_dir,
                    profiles_root=self.app.paths.profiles_dir,
                    profile_id=active,
                    trash_root=self.app.paths.trash_dir,
                )
                removed.add(mod.folder_name)
            except (OSError, ValueError):
                pass
        remaining = [
            m for m in self.app.config_manager.get_enabled_mods(active) if m not in removed
        ]
        self.app.config_manager.set_enabled_mods(remaining, active)
        self.refresh_mods()
        self.app.set_status(
            f"Moved {len(removed)} mod(s) to Trash Bin.",
            level="success",
            auto_clear_ms=5000,
        )

    def open_trash_bin(self) -> None:
        TrashBinDialog(
            self.app,
            trash_root=self.app.paths.trash_dir,
            on_restore=self._restore_trashed_mod,
            on_emptied=lambda n: self.app.set_status(
                f"Permanently deleted {n} mod(s) from Trash.",
                level="info",
                auto_clear_ms=4000,
            ),
        )

    def _restore_trashed_mod(self, item: TrashedMod) -> None:
        target_profile = (
            item.profile_id
            if item.profile_id in self.app.config_manager.profiles
            else self.app.config_manager.active_profile
        )
        try:
            restored_folder = restore_trashed_mod(
                item.entry_dir, self.app.paths.modpacks_dir / target_profile
            )
        except (OSError, ValueError) as exc:
            self.app.set_status(f"Restore failed: {exc}", level="error")
            return

        current = self.app.config_manager.get_enabled_mods(target_profile)
        if restored_folder not in current:
            self.app.config_manager.set_enabled_mods(current + [restored_folder], target_profile)
        self.app.profiles.refresh_profiles()
        if target_profile == self.app.config_manager.active_profile:
            self.refresh_mods()
        self.app.set_status(
            f"Restored '{restored_folder}' to modpack '{target_profile}'.",
            level="success",
            auto_clear_ms=4000,
        )

    def open_asset_conflicts(self) -> None:
        active = self.app.config_manager.active_profile
        enabled = set(self.app.config_manager.get_enabled_mods(active))
        conflicts = detect_asset_conflicts(self.current_mods, enabled)
        AssetConflictDialog(
            self.app,
            conflicts=conflicts,
            on_disable_mod=self._disable_mod_from_conflict,
            on_open_details=self.show_mod_details,
        )

    def _disable_mod_from_conflict(self, mod: ModInfo) -> None:
        active = self.app.config_manager.active_profile
        current = self.app.config_manager.get_enabled_mods(active)
        updated = [m for m in current if m != mod.folder_name]
        self.app.config_manager.set_enabled_mods(updated, active)
        self.app.mod_list.sync_enabled(updated)
        self.app.profiles.refresh_profiles()
        self.refresh_dependency_warnings(set(updated))
        self.app.set_status(
            f"Disabled '{mod.name}' to resolve asset conflict.",
            level="info",
            auto_clear_ms=4000,
        )
