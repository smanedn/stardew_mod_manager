"""Controller for modpack profile lifecycle, bundles, co-op parity, presets, and shortcuts."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk

from src.app.helpers import open_in_file_manager
from src.core.config_presets import restore_config_preset, save_config_preset
from src.core.coop_parity import (
    CoopParityReport,
    compare_with_friend_modlist,
    load_friend_modlist,
)
from src.core.modlist_export import export_modlist
from src.core.modpack_bundle import (
    ExtractedModpackBundle,
    export_modpack_bundle,
    extract_modpack_bundle,
)
from src.core.save_binding import list_farm_saves
from src.core.shortcuts import create_modpack_shortcut
from src.ui.coop_parity_dialog import CoopParityDialog

if TYPE_CHECKING:
    from src.app.window import SVModManagerApp


class ProfileController:
    """Handles profile creation, switching, import/export, co-op sync, and shortcuts."""

    def __init__(self, app: SVModManagerApp) -> None:
        self.app = app

    def ensure_modpack_folders(self) -> None:
        for pid in self.app.config_manager.profiles:
            (self.app.paths.modpacks_dir / pid).mkdir(parents=True, exist_ok=True)

    def active_modpack_dir(self) -> Path:
        modpack_dir = self.app.paths.modpacks_dir / self.app.config_manager.active_profile
        modpack_dir.mkdir(parents=True, exist_ok=True)
        return modpack_dir

    def refresh_profiles(self) -> None:
        active = self.app.config_manager.active_profile
        self.app.sidebar.render_profiles(self.app.config_manager.profiles, active)
        self.app.top_bar.set_active_modpack(active)
        self.refresh_bound_farms()

    def refresh_bound_farms(self) -> None:
        bound_folders = set(self.app.config_manager.get_saves_for_profile())
        if not bound_folders:
            self.app.top_bar.set_bound_farms([])
            return
        farms = {f.folder_name: f.display_label for f in list_farm_saves()}
        labels = [farms.get(folder, folder) for folder in sorted(bound_folders)]
        self.app.top_bar.set_bound_farms(labels)

    def on_bind_save(self, save_folder: str, profile_id: str | None) -> None:
        self.app.config_manager.bind_save(save_folder, profile_id)
        self.refresh_bound_farms()
        msg = (
            f"Bound '{save_folder}' to modpack '{profile_id}'."
            if profile_id
            else f"Unbound '{save_folder}'."
        )
        self.app.set_status(msg, level="info", auto_clear_ms=4000)

    def select_profile(self, profile_id: str) -> None:
        self.app.config_manager.active_profile = profile_id
        self.refresh_profiles()
        self.app.mods.refresh_mods()
        self.app.set_status(f"Switched to modpack '{profile_id}'.", level="info")

    def create_profile(self, name: str) -> None:
        if not name:
            self.app.set_status("Enter a modpack name first.", level="warning")
            return
        try:
            pid = self.app.config_manager.create_profile(name, name)
            self.app.config_manager.active_profile = pid
        except ValueError as exc:
            self.app.set_status(str(exc), level="error")
            return

        (self.app.paths.modpacks_dir / pid).mkdir(parents=True, exist_ok=True)
        self.app.sidebar.clear_new_profile_entry()
        self.refresh_profiles()
        self.app.mods.refresh_mods()
        self.app.set_status(
            f"Created modpack '{pid}' at SVMM_Data/modpacks/{pid}.",
            level="success",
            auto_clear_ms=4000,
        )

    def delete_active_profile(self) -> None:
        active = self.app.config_manager.active_profile
        confirmed = messagebox.askyesno(
            "Delete Modpack",
            f"Delete modpack profile '{active}'?\n\n"
            f"Your mod files in SVMM_Data/modpacks/{active} will NOT be deleted.",
        )
        if not confirmed:
            return

        try:
            self.app.config_manager.delete_profile(active)
        except ValueError as exc:
            self.app.set_status(str(exc), level="error")
            return

        self.refresh_profiles()
        self.app.mods.refresh_mods()
        self.app.set_status(f"Deleted profile '{active}' (mod files kept on disk).", level="info")

    def rename_active_profile(self) -> None:
        active = self.app.config_manager.active_profile
        dialog = ctk.CTkInputDialog(
            text=f"Rename modpack '{active}' to:",
            title="Rename Modpack",
        )
        new_name = dialog.get_input()
        if not new_name:
            return
        try:
            new_id = self.app.config_manager.rename_profile(active, new_name)
            if new_id != active:
                old_dir = self.app.paths.modpacks_dir / active
                new_dir = self.app.paths.modpacks_dir / new_id
                if old_dir.is_dir() and not new_dir.exists():
                    old_dir.rename(new_dir)
                else:
                    new_dir.mkdir(parents=True, exist_ok=True)
                old_profile_dir = self.app.paths.profiles_dir / active
                if old_profile_dir.is_dir():
                    shutil.rmtree(old_profile_dir, ignore_errors=True)
        except (OSError, ValueError, KeyError) as exc:
            self.app.set_status(f"Rename failed: {exc}", level="error")
            return

        self.refresh_profiles()
        self.app.mods.refresh_mods()
        self.app.set_status(
            f"Renamed '{active}' to '{new_id}'.", level="success", auto_clear_ms=4000
        )

    def duplicate_profile(self) -> None:
        active = self.app.config_manager.active_profile
        try:
            new_id = self.app.config_manager.duplicate_profile(active)
            src_dir = self.app.paths.modpacks_dir / active
            dst_dir = self.app.paths.modpacks_dir / new_id
            if src_dir.is_dir():
                shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True)
            else:
                dst_dir.mkdir(parents=True, exist_ok=True)
            self.app.config_manager.active_profile = new_id
        except (OSError, ValueError, KeyError) as exc:
            self.app.set_status(f"Duplicate failed: {exc}", level="error")
            return

        self.refresh_profiles()
        self.app.mods.refresh_mods()
        self.app.set_status(
            f"Duplicated '{active}' as '{new_id}'.", level="success", auto_clear_ms=4000
        )

    def export_profile(self) -> None:
        active = self.app.config_manager.active_profile
        dest = filedialog.asksaveasfilename(
            title="Export Modpack Profile",
            defaultextension=".json",
            initialfile=f"{active}.json",
            filetypes=[("JSON files", "*.json")],
        )
        if not dest:
            return
        try:
            self.app.config_manager.export_profile(dest, active)
            self.app.set_status(
                f"Exported '{active}' to {Path(dest).name}.",
                level="success",
                auto_clear_ms=4000,
            )
        except OSError as exc:
            self.app.set_status(f"Export failed: {exc}", level="error")

    def import_profile(self) -> None:
        src = filedialog.askopenfilename(
            title="Import Modpack Profile",
            filetypes=[("JSON files", "*.json")],
        )
        if not src:
            return
        try:
            pid = self.app.config_manager.import_profile(src)
            self.app.config_manager.active_profile = pid
        except (OSError, ValueError) as exc:
            self.app.set_status(f"Import failed: {exc}", level="error")
            return

        (self.app.paths.modpacks_dir / pid).mkdir(parents=True, exist_ok=True)
        self.refresh_profiles()
        self.app.mods.refresh_mods()
        self.app.set_status(
            f"Imported modpack '{pid}'. Drop its mods into SVMM_Data/modpacks/{pid}.",
            level="success",
            auto_clear_ms=5000,
        )

    def share_modlist(self) -> None:
        active = self.app.config_manager.active_profile
        enabled = set(self.app.config_manager.get_enabled_mods(active))
        dest = filedialog.asksaveasfilename(
            title="Export Shareable Multiplayer Modlist",
            defaultextension=".md",
            initialfile=f"{active}_modlist.md",
            filetypes=[("Markdown (*.md)", "*.md"), ("JSON (*.json)", "*.json")],
        )
        if not dest:
            return
        try:
            export_modlist(dest, active, self.app.mods.current_mods, enabled)
            self.app.set_status(
                f"Exported modlist for '{active}' to {Path(dest).name}.",
                level="success",
                auto_clear_ms=4000,
            )
        except OSError as exc:
            self.app.set_status(f"Export failed: {exc}", level="error")

    def coop_parity_check(self) -> None:
        src = filedialog.askopenfilename(
            title="Select Friend's Exported Modlist (.json)",
            filetypes=[("JSON files", "*.json")],
        )
        if not src:
            return
        try:
            friend_name, friend_mods = load_friend_modlist(src)
        except (OSError, ValueError) as exc:
            self.app.set_status(f"Co-op check failed: {exc}", level="error")
            return

        active = self.app.config_manager.active_profile
        enabled = set(self.app.config_manager.get_enabled_mods(active))
        report = compare_with_friend_modlist(
            friend_name, friend_mods, self.app.mods.current_mods, enabled
        )
        CoopParityDialog(self.app, report=report, on_sync_toggles=self.apply_coop_sync)

    def apply_coop_sync(self, report: CoopParityReport) -> None:
        active = self.app.config_manager.active_profile
        current = set(self.app.config_manager.get_enabled_mods(active))
        for mod in report.extra_mods:
            current.discard(mod.folder_name)
        for item in report.missing_mods:
            if item.local_folder_if_installed:
                current.add(item.local_folder_if_installed)

        ordered = [m.folder_name for m in self.app.mods.current_mods if m.folder_name in current]
        self.app.config_manager.set_enabled_mods(ordered, active)
        self.app.mod_list.sync_enabled(ordered)
        self.refresh_profiles()
        self.app.mods.refresh_dependency_warnings(set(ordered))
        self.app.set_status(
            f"Synced local toggles to match '{report.friend_profile}'.",
            level="success",
            auto_clear_ms=4000,
        )

    def export_bundle(self) -> None:
        active = self.app.config_manager.active_profile
        profile_name = self.app.config_manager.profiles[active]["name"]
        enabled = self.app.config_manager.get_enabled_mods(active)
        dest = filedialog.asksaveasfilename(
            title="Export Full Modpack Bundle (.zip)",
            defaultextension=".zip",
            initialfile=f"{active}_modpack.zip",
            filetypes=[("Zip archive", "*.zip")],
        )
        if not dest:
            return

        modpack_dir = self.active_modpack_dir()
        self.app.set_status(f"Packaging '{active}' bundle...", level="info")

        def worker() -> None:
            try:
                out = export_modpack_bundle(dest, active, profile_name, modpack_dir, enabled)
                msg, lvl = f"Exported modpack bundle to {out.name}.", "success"
            except OSError as exc:
                msg, lvl = f"Bundle export failed: {exc}", "error"
            self.app.safe_ui(lambda: self.app.set_status(msg, level=lvl, auto_clear_ms=5000))

        threading.Thread(target=worker, daemon=True).start()

    def import_bundle(self) -> None:
        src = filedialog.askopenfilename(
            title="Import Modpack Bundle (.zip)",
            filetypes=[("Zip archive", "*.zip")],
        )
        if not src:
            return

        existing_ids = set(self.app.config_manager.profiles.keys())
        modpacks_root = self.app.paths.modpacks_dir
        self.app.mod_list.set_loading(True, f"Importing {Path(src).name}...")
        self.app.set_status(f"Importing modpack bundle {Path(src).name}...", level="info")

        def worker() -> None:
            extracted: ExtractedModpackBundle | None = None
            err: str | None = None
            try:
                extracted = extract_modpack_bundle(src, modpacks_root, existing_ids)
            except (OSError, ValueError) as exc:
                err = str(exc)
            self.app.safe_ui(lambda: self._on_bundle_extracted(extracted, err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_bundle_extracted(
        self, extracted: ExtractedModpackBundle | None, error: str | None
    ) -> None:
        self.app.mod_list.set_loading(False)
        if error or extracted is None:
            self.app.set_status(f"Bundle import failed: {error}", level="error")
            self.app.mods.refresh_mods()
            return

        # Register profile on the main UI thread
        try:
            self.app.config_manager.create_profile(extracted.profile_id, extracted.display_name)
            self.app.config_manager.set_enabled_mods(
                list(extracted.enabled_mods), extracted.profile_id
            )
            self.app.config_manager.active_profile = extracted.profile_id
        except (OSError, ValueError, KeyError) as exc:
            self.app.set_status(f"Bundle registration failed: {exc}", level="error")
            self.app.mods.refresh_mods()
            return

        self.refresh_profiles()
        self.app.mods.refresh_mods()
        self.app.set_status(
            f"Imported modpack bundle as '{extracted.profile_id}'.",
            level="success",
            auto_clear_ms=5000,
        )

    def open_modpack_folder(self) -> None:
        open_in_file_manager(self.active_modpack_dir())

    def create_shortcut(self) -> None:
        active = self.app.config_manager.active_profile
        profile_name = self.app.config_manager.profiles[active]["name"]
        icon_file = self.app.paths.icon_file
        try:
            shortcut = create_modpack_shortcut(
                active,
                shortcut_name=f"Stardew - {profile_name}",
                icon_path=icon_file if icon_file.is_file() else None,
            )
            self.app.set_status(
                f"Created Desktop shortcut: {shortcut.name}",
                level="success",
                auto_clear_ms=5000,
            )
        except OSError as exc:
            self.app.set_status(f"Shortcut failed: {exc}", level="error")

    def save_config_preset(self) -> None:
        active = self.app.config_manager.active_profile
        count = save_config_preset(
            self.active_modpack_dir(), self.app.paths.config_presets_dir / active
        )
        self.app.set_status(
            f"Saved {count} mod config.json snapshot(s) for '{active}'.",
            level="success" if count else "warning",
            auto_clear_ms=4000,
        )

    def restore_config_preset(self) -> None:
        active = self.app.config_manager.active_profile
        count = restore_config_preset(
            self.active_modpack_dir(), self.app.paths.config_presets_dir / active
        )
        if count:
            self.app.set_status(
                f"Restored {count} mod config.json snapshot(s) for '{active}'.",
                level="success",
                auto_clear_ms=4000,
            )
        else:
            self.app.set_status(
                f"No saved config.json snapshot found for '{active}'.",
                level="warning",
                auto_clear_ms=4000,
            )
