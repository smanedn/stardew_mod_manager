"""Main SVMM window wiring Switch Console & Classic UI layouts, themes, IPC, and controllers."""

from __future__ import annotations

import sys
import tkinter as tk
from collections.abc import Callable
from tkinter import filedialog
from typing import Literal

import customtkinter as ctk

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _HAS_DND = True
except ImportError:
    DND_FILES = "DND_Files"
    _HAS_DND = False

    class _DummyDnDWrapper:
        pass

    class TkinterDnD:  # type: ignore[no-redef]
        DnDWrapper = _DummyDnDWrapper

        @staticmethod
        def _require(_widget: object) -> str:
            return ""


from src import __version__
from src.app.controllers.launch_controller import LaunchController
from src.app.controllers.mod_controller import ModController
from src.app.controllers.profile_controller import ProfileController
from src.app.controllers.update_controller import UpdateController
from src.app.helpers import open_in_file_manager
from src.app.paths import AppPaths
from src.core.config import ConfigManager
from src.core.launcher import (
    get_installed_smapi_version,
    get_smapi_log_path,
    validate_game_path,
)
from src.core.nxm_ipc import NxmIpcServer
from src.ui.launch_bar import LaunchBar
from src.ui.mod_list import ModListPanel
from src.ui.onboarding_dialog import OnboardingDialog
from src.ui.profile_sidebar import ProfileSidebar
from src.ui.save_backup_dialog import SaveBackupDialog
from src.ui.settings_dialog import SettingsDialog
from src.ui.smapi_log_dialog import SmapiLogDialog
from src.ui.switch.footer_bar import SwitchFooterBar
from src.ui.switch.home_view import SwitchHomeView
from src.ui.switch.top_bar import SwitchTopBar
from src.ui.theme import COLORS, SPACING, apply_theme
from src.ui.top_bar import TopBar


class SVModManagerApp(ctk.CTk, TkinterDnD.DnDWrapper):  # type: ignore[misc]
    """Main application window supporting live-switchable Switch Console and Classic layouts."""

    def __init__(self, paths: AppPaths) -> None:
        super().__init__()
        self.paths = paths
        if _HAS_DND:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
            except tk.TclError:
                pass

        self.title(f"Stardew Valley Mod Manager v{__version__}")
        self.geometry("1120x720")
        self.minsize(880, 580)
        self.configure(fg_color=COLORS["bg_app"])
        self._set_app_icon()
        if sys.platform == "win32":
            self.after(250, self._set_app_icon)

        self.paths.ensure_base_dirs()
        self.config_manager = ConfigManager(self.paths.config_file)
        apply_theme(self.config_manager.theme, self.config_manager.custom_theme)
        self.configure(fg_color=COLORS["bg_app"])

        self._switch_view: Literal["home", "mods"] = "home"
        self.sidebar: ProfileSidebar | SwitchHomeView
        self.top_bar: TopBar | SwitchTopBar
        self.mod_list: ModListPanel
        self.launch_bar: LaunchBar | SwitchFooterBar

        # Domain controllers
        self.profiles = ProfileController(self)
        self.mods = ModController(self)
        self.updates = UpdateController(self)
        self.launcher = LaunchController(self)

        self.profiles.ensure_modpack_folders()

        self._build_layout()
        self._bind_shortcuts()
        self._setup_drag_and_drop()

        # Start single-instance nxm:// IPC listener
        self._ipc_server = NxmIpcServer(
            self.paths.ipc_session_file,
            on_nxm_url=lambda url: self.safe_ui(lambda: self.mods.handle_incoming_nxm_url(url)),
        )
        self._ipc_server.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.validate_game_path(self.config_manager.game_path)
        self.profiles.refresh_profiles()
        self.mods.refresh_mods()
        self.updates.check_svmm_update_async()
        self._maybe_show_onboarding()

    @property
    def is_switch_layout(self) -> bool:
        return self.config_manager.ui_layout == "switch"

    def safe_ui(self, callback: Callable[[], None]) -> None:
        """Schedule callback on the Tk main loop, silently skipping if window is closed."""

        def _guarded() -> None:
            if not self.winfo_exists():
                return
            try:
                callback()
            except tk.TclError:
                pass

        try:
            self.after(0, _guarded)
        except (tk.TclError, RuntimeError):
            pass

    def set_status(self, message: str, level: str = "info", auto_clear_ms: int = 0) -> None:
        """Safely update the active footer/launch bar status text."""
        if hasattr(self, "launch_bar") and self.launch_bar.winfo_exists():
            self.launch_bar.set_status(message, level=level, auto_clear_ms=auto_clear_ms)

    def set_launch_busy(self, busy: bool) -> None:
        """Disable/enable launch controls across active layout panels."""
        if hasattr(self, "launch_bar") and self.launch_bar.winfo_exists():
            self.launch_bar.set_busy(busy)
        if isinstance(self.sidebar, SwitchHomeView) and self.sidebar.winfo_exists():
            self.sidebar.set_busy(busy)

    def set_bound_farms(self, farm_labels: list[str]) -> None:
        """Update bound farm badges in TopBar and SwitchHomeView."""
        self.top_bar.set_bound_farms(farm_labels)
        if isinstance(self.sidebar, SwitchHomeView):
            self.sidebar.set_bound_farms(farm_labels)

    def _on_close(self) -> None:
        self._cancel_layout_timers()
        self._ipc_server.stop()
        self.destroy()

    def _cancel_layout_timers(self) -> None:
        for attr in ("mod_list", "top_bar", "launch_bar"):
            widget = getattr(self, attr, None)
            if widget is None:
                continue
            cancel_fn = getattr(widget, "cancel_pending_tasks", None)
            if callable(cancel_fn):
                cancel_fn()
            toast_id = getattr(widget, "_toast_after_id", None)
            if toast_id is not None:
                try:
                    widget.after_cancel(toast_id)
                except tk.TclError:
                    pass
                widget._toast_after_id = None

    def _build_layout(self) -> None:
        if self.is_switch_layout:
            self._build_switch_layout()
        else:
            self._build_classic_layout()

    def _build_classic_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)

        self.sidebar = ProfileSidebar(
            self,
            version=__version__,
            logo_path=self.paths.logo_file,
            on_select=self.profiles.select_profile,
            on_create=self.profiles.create_profile,
            on_delete=self.profiles.delete_active_profile,
            on_import=self.profiles.import_profile,
            on_export=self.profiles.export_profile,
            on_duplicate=self.profiles.duplicate_profile,
            on_share_modlist=self.profiles.share_modlist,
            on_export_bundle=self.profiles.export_bundle,
            on_import_bundle=self.profiles.import_bundle,
            on_open_saves=self._open_save_backups,
            on_open_smapi_log=self._open_smapi_log,
            on_open_settings=lambda: self._open_settings("General"),
            on_open_themes=lambda: self._open_settings("Themes"),
            on_rename=self.profiles.rename_active_profile,
            on_coop_check=self.profiles.coop_parity_check,
            on_open_modpack_folder=self.profiles.open_modpack_folder,
            on_create_shortcut=self.profiles.create_shortcut,
            on_save_config_preset=self.profiles.save_config_preset,
            on_restore_config_preset=self.profiles.restore_config_preset,
            on_open_asset_conflicts=self.mods.open_asset_conflicts,
            on_open_trash=self.mods.open_trash_bin,
            on_open_onboarding=self._open_onboarding,
        )
        self.sidebar.grid(row=0, column=0, rowspan=3, sticky="nsew")

        self.top_bar = TopBar(
            self,
            initial_path=self.config_manager.game_path,
            on_path_change=self.on_game_path_changed,
            on_browse=self._browse_game_path,
            on_install_smapi=self.updates.install_or_update_smapi,
            on_switch_layout=lambda: self.switch_ui_layout("switch"),
        )
        self.top_bar.grid(
            row=0,
            column=1,
            sticky="ew",
            padx=SPACING["lg"],
            pady=(SPACING["lg"], SPACING["sm"]),
        )

        self.mod_list = ModListPanel(
            self,
            on_toggle=self.mods.on_mods_toggled,
            on_refresh=self.mods.refresh_mods,
            on_install_zip=self.mods.install_zip,
            on_install_nexus=self.mods.open_nexus_dialog,
            on_check_updates=self.updates.check_mod_updates,
            on_show_details=self.mods.show_mod_details,
            on_update_mod=self.updates.update_single_mod,
            on_update_all=self.updates.update_all_mods,
            on_fix_deps=self.mods.fix_missing_dependencies,
            on_check_compat=self.updates.check_smapi_compat,
            on_bulk_uninstall=self.mods.bulk_uninstall_mods,
            icon_cache_dir=self.paths.mod_icons_dir,
            initial_view_mode=self.config_manager.mod_view_mode,
            on_view_mode_change=self._on_mod_view_mode_changed,
        )
        self.mod_list.grid(
            row=1,
            column=1,
            sticky="nsew",
            padx=SPACING["lg"],
            pady=SPACING["xs"],
        )

        self.launch_bar = LaunchBar(
            self,
            on_launch_modded=self.launcher.launch_modded,
            on_launch_vanilla=self.launcher.launch_vanilla,
        )
        self.launch_bar.grid(
            row=2,
            column=1,
            sticky="ew",
            padx=SPACING["lg"],
            pady=(SPACING["sm"], SPACING["lg"]),
        )

    def _build_switch_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)

        self.top_bar = SwitchTopBar(
            self,
            version=__version__,
            logo_path=self.paths.logo_file,
            initial_path=self.config_manager.game_path,
            on_browse=self._browse_game_path,
            on_go_home=self._show_switch_home,
            on_switch_to_classic=lambda: self.switch_ui_layout("classic"),
            on_install_smapi=self.updates.install_or_update_smapi,
        )
        self.top_bar.grid(row=0, column=0, sticky="ew")

        self.sidebar = SwitchHomeView(
            self,
            modpacks_dir=self.paths.modpacks_dir,
            icon_cache_dir=self.paths.mod_icons_dir,
            on_select=self.profiles.select_profile,
            on_open_mods=self._show_switch_mods,
            on_create=self.profiles.create_profile,
            on_delete=self.profiles.delete_active_profile,
            on_import=self.profiles.import_profile,
            on_export=self.profiles.export_profile,
            on_duplicate=self.profiles.duplicate_profile,
            on_share_modlist=self.profiles.share_modlist,
            on_launch_modded=self.launcher.launch_modded,
            on_launch_vanilla=self.launcher.launch_vanilla,
            on_open_nexus=self.mods.open_nexus_dialog,
            on_open_saves=self._open_save_backups,
            on_open_smapi_log=self._open_smapi_log,
            on_open_settings=lambda: self._open_settings("General"),
            on_open_themes=lambda: self._open_settings("Themes"),
            on_export_bundle=self.profiles.export_bundle,
            on_import_bundle=self.profiles.import_bundle,
            on_rename=self.profiles.rename_active_profile,
            on_coop_check=self.profiles.coop_parity_check,
            on_open_modpack_folder=self.profiles.open_modpack_folder,
            on_create_shortcut=self.profiles.create_shortcut,
            on_save_config_preset=self.profiles.save_config_preset,
            on_restore_config_preset=self.profiles.restore_config_preset,
            on_open_asset_conflicts=self.mods.open_asset_conflicts,
            on_open_trash=self.mods.open_trash_bin,
            on_open_onboarding=self._open_onboarding,
        )

        self.mod_list = ModListPanel(
            self,
            on_toggle=self.mods.on_mods_toggled,
            on_refresh=self.mods.refresh_mods,
            on_install_zip=self.mods.install_zip,
            on_install_nexus=self.mods.open_nexus_dialog,
            on_check_updates=self.updates.check_mod_updates,
            on_show_details=self.mods.show_mod_details,
            on_update_mod=self.updates.update_single_mod,
            on_update_all=self.updates.update_all_mods,
            on_fix_deps=self.mods.fix_missing_dependencies,
            on_check_compat=self.updates.check_smapi_compat,
            on_bulk_uninstall=self.mods.bulk_uninstall_mods,
            icon_cache_dir=self.paths.mod_icons_dir,
            initial_view_mode=self.config_manager.mod_view_mode,
            on_view_mode_change=self._on_mod_view_mode_changed,
        )

        self.launch_bar = SwitchFooterBar(
            self,
            on_launch_modded=self.launcher.launch_modded,
            on_launch_vanilla=self.launcher.launch_vanilla,
        )
        self.launch_bar.grid(row=2, column=0, sticky="ew")

        if self._switch_view == "mods":
            self._show_switch_mods()
        else:
            self._show_switch_home()

    def _show_switch_home(self) -> None:
        if not self.is_switch_layout:
            return
        self._switch_view = "home"
        self.mod_list.grid_remove()
        self.sidebar.grid(row=1, column=0, sticky="nsew")
        if isinstance(self.top_bar, SwitchTopBar):
            self.top_bar.set_view_mode(False)
        if isinstance(self.launch_bar, SwitchFooterBar):
            self.launch_bar.set_view_mode(False)

    def _show_switch_mods(self) -> None:
        if not self.is_switch_layout:
            return
        self._switch_view = "mods"
        self.sidebar.grid_remove()
        self.mod_list.grid(row=1, column=0, sticky="nsew", padx=SPACING["lg"], pady=(4, 8))
        if isinstance(self.top_bar, SwitchTopBar):
            self.top_bar.set_view_mode(True)
        if isinstance(self.launch_bar, SwitchFooterBar):
            self.launch_bar.set_view_mode(True)

    def _on_mod_view_mode_changed(self, mode: str) -> None:
        self.config_manager.mod_view_mode = mode

    def _set_app_icon(self) -> None:
        if sys.platform == "win32" and self.paths.icon_file.is_file():
            try:
                self.iconbitmap(str(self.paths.icon_file))
                return
            except tk.TclError:
                pass
        if self.paths.logo_file.is_file():
            try:
                self._icon_image = tk.PhotoImage(file=str(self.paths.logo_file))
                self.iconphoto(True, self._icon_image)
            except tk.TclError:
                pass

    def _is_typing_in_entry(self) -> bool:
        focused = self.focus_get()
        return isinstance(focused, (tk.Entry, tk.Text))

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-f>", self._on_ctrl_f)
        self.bind("<Escape>", self._on_escape)
        self.bind("<F5>", lambda _e: self.mods.refresh_mods())
        self.bind("<Left>", self._on_arrow_left)
        self.bind("<Right>", self._on_arrow_right)
        self.bind("<Return>", self._on_enter_key)

    def _on_ctrl_f(self, _event: object) -> None:
        if self.is_switch_layout and self._switch_view == "home":
            self._show_switch_mods()
        self.mod_list.focus_search()

    def _on_escape(self, _event: object) -> None:
        if self.mod_list.search_var.get():
            self.mod_list.clear_search()
        elif self.is_switch_layout and self._switch_view == "mods":
            self._show_switch_home()

    def _on_arrow_left(self, _event: object) -> None:
        if (
            self.is_switch_layout
            and self._switch_view == "home"
            and isinstance(self.sidebar, SwitchHomeView)
            and not self._is_typing_in_entry()
        ):
            self.sidebar.select_prev_profile()

    def _on_arrow_right(self, _event: object) -> None:
        if (
            self.is_switch_layout
            and self._switch_view == "home"
            and isinstance(self.sidebar, SwitchHomeView)
            and not self._is_typing_in_entry()
        ):
            self.sidebar.select_next_profile()

    def _on_enter_key(self, _event: object) -> None:
        if self.is_switch_layout and self._switch_view == "home" and not self._is_typing_in_entry():
            self._show_switch_mods()

    def _setup_drag_and_drop(self) -> None:
        if not _HAS_DND:
            return
        targets: list[object] = [self.mod_list]
        if isinstance(self.sidebar, SwitchHomeView):
            targets.append(self.sidebar)
        for target in targets:
            try:
                target.drop_target_register(DND_FILES)  # type: ignore[attr-defined]
                target.dnd_bind("<<Drop>>", self.mods.on_files_dropped)  # type: ignore[attr-defined]
            except (tk.TclError, AttributeError):
                pass

    def validate_game_path(self, path: str) -> None:
        has_vanilla, has_smapi, msg = validate_game_path(path)
        if has_smapi:
            smapi_ver = get_installed_smapi_version(path)
            if smapi_ver:
                msg = f"{msg} (v{smapi_ver})"
                self.updates.check_smapi_update_async(smapi_ver)
            else:
                self.top_bar.set_smapi_update(None)
        else:
            self.top_bar.set_smapi_update(None)
        self.top_bar.set_validation_status(has_vanilla, has_smapi, msg)

    def on_game_path_changed(self, new_path: str) -> None:
        self.config_manager.game_path = new_path
        self.validate_game_path(new_path)

    def _browse_game_path(self) -> None:
        selected = filedialog.askdirectory(title="Select Stardew Valley Installation Folder")
        if selected:
            self.top_bar.set_path(selected)
            self.on_game_path_changed(selected)
            self.set_status(f"Game path set to: {selected}", level="success", auto_clear_ms=4000)

    def _maybe_show_onboarding(self) -> None:
        has_vanilla, has_smapi, _ = validate_game_path(self.config_manager.game_path)
        if not has_vanilla or not has_smapi:
            self.after(350, self._open_onboarding)

    def _open_onboarding(self) -> None:
        OnboardingDialog(
            self,
            initial_path=self.config_manager.game_path,
            initial_nexus_key=self.config_manager.nexus_api_key,
            on_install_smapi=self.updates.install_or_update_smapi,
            on_finish=self._finish_onboarding,
        )

    def _finish_onboarding(self, game_path: str, nexus_key: str) -> None:
        if game_path:
            self.top_bar.set_path(game_path)
            self.on_game_path_changed(game_path)
        if nexus_key:
            self.config_manager.nexus_api_key = nexus_key
        self.set_status("Setup complete!", level="success", auto_clear_ms=4000)

    def _open_smapi_log(self) -> None:
        log_path = get_smapi_log_path()
        if log_path is None:
            self.set_status(
                "SMAPI-latest.txt not found yet (run SMAPI at least once).",
                level="warning",
                auto_clear_ms=5000,
            )
            return
        SmapiLogDialog(self, log_path=log_path, on_open_external=open_in_file_manager)

    def _open_save_backups(self) -> None:
        SaveBackupDialog(
            self,
            backups_root=self.paths.save_backups_dir,
            on_open_folder=open_in_file_manager,
            on_status=lambda msg, lvl: self.set_status(msg, level=lvl, auto_clear_ms=4000),
            profile_ids=list(self.config_manager.profiles.keys()),
            save_bindings=self.config_manager.save_bindings,
            on_bind_save=self.profiles.on_bind_save,
        )

    def _open_settings(self, initial_tab: str = "General") -> None:
        SettingsDialog(
            self,
            github_token=self.config_manager.github_token,
            nexus_api_key=self.config_manager.nexus_api_key,
            auto_backup_saves=self.config_manager.auto_backup_saves,
            max_auto_backups=self.config_manager.max_auto_backups,
            launch_via_steam=self.config_manager.launch_via_steam,
            launch_args=self.config_manager.launch_args,
            current_theme=self.config_manager.theme,
            custom_theme=self.config_manager.custom_theme,
            update_cache_path=self.paths.update_cache_file,
            compat_cache_path=self.paths.smapi_compat_cache_file,
            icon_cache_dir=self.paths.mod_icons_dir,
            on_save=self._save_settings,
            on_apply_theme=self._apply_and_refresh_theme,
            on_cache_cleared=lambda: self.set_status(
                "Cleared update cache.", level="info", auto_clear_ms=3000
            ),
            initial_tab=initial_tab,
            current_layout=self.config_manager.ui_layout,
            on_change_layout=self.switch_ui_layout,
        )

    def _save_settings(
        self,
        github_token: str,
        nexus_api_key: str,
        auto_backup_saves: bool,
        max_auto_backups: int,
        launch_via_steam: bool,
        launch_args: str,
    ) -> None:
        self.config_manager.github_token = github_token
        self.config_manager.nexus_api_key = nexus_api_key
        self.config_manager.auto_backup_saves = auto_backup_saves
        self.config_manager.max_auto_backups = max_auto_backups
        self.config_manager.launch_via_steam = launch_via_steam
        self.config_manager.launch_args = launch_args
        self.set_status("Saved settings.", level="success", auto_clear_ms=3000)

    def _rebuild_ui_preserving_state(self, status_msg: str) -> None:
        self._cancel_layout_timers()
        for attr in ("sidebar", "top_bar", "mod_list", "launch_bar"):
            widget = getattr(self, attr, None)
            if widget is not None and widget.winfo_exists():
                widget.destroy()

        self.configure(fg_color=COLORS["bg_app"])
        self._build_layout()
        self._setup_drag_and_drop()
        self.validate_game_path(self.config_manager.game_path)
        self.profiles.refresh_profiles()
        active = self.config_manager.active_profile
        enabled = self.config_manager.get_enabled_mods(active)
        self.mod_list.set_mods(self.mods.current_mods, enabled, active)
        self.mods.refresh_dependency_warnings(set(enabled))
        self.updates.reapply_badges_to_mod_list()
        self.updates.reapply_banners()
        self.set_status(status_msg, level="success", auto_clear_ms=3000)

    def switch_ui_layout(self, layout: str) -> None:
        """Live-switch between Nintendo Switch Console UI and Classic Desktop UI."""
        clean = "switch" if layout == "switch" else "classic"
        if clean == self.config_manager.ui_layout:
            return
        self.config_manager.ui_layout = clean
        if clean == "switch":
            self._switch_view = "home"
        label = "Switch Console" if clean == "switch" else "Classic Desktop"
        self._rebuild_ui_preserving_state(f"Switched layout to {label} UI.")

    def _apply_and_refresh_theme(self, theme_name: str, custom_theme: dict[str, str]) -> None:
        resolved = apply_theme(theme_name, custom_theme)
        self.config_manager.theme = resolved
        self.config_manager.custom_theme = custom_theme
        self._rebuild_ui_preserving_state(f"Theme applied: {resolved}")
