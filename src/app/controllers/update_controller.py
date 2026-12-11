"""Controller for mod/SMAPI/SVMM update checks, compatibility checks, and SMAPI installer."""

from __future__ import annotations

import functools
import threading
import webbrowser
from tkinter import messagebox
from typing import TYPE_CHECKING

from src import __version__
from src.core.app_updater import check_svmm_update
from src.core.nexus_installer import NexusForbiddenError
from src.core.smapi_compat import SmapiCompatInfo, check_smapi_compatibility
from src.core.smapi_installer import (
    download_and_extract_smapi,
    fetch_latest_smapi_release,
    launch_smapi_installer,
)
from src.core.updater import (
    GitHubUpdateProvider,
    NexusUpdateProvider,
    UpdateChecker,
    UpdateResult,
    can_direct_update,
    check_smapi_update,
    install_mod_update,
)

if TYPE_CHECKING:
    from src.app.window import SVModManagerApp


class UpdateController:
    """Coordinates update checks, smapi.io compatibility, and 1-click mod/SMAPI updates."""

    def __init__(self, app: SVModManagerApp) -> None:
        self.app = app
        self.last_update_results: list[UpdateResult] = []
        self.last_compat_map: dict[str, SmapiCompatInfo] = {}
        self.last_smapi_update: tuple[str, str] | None = None
        self.last_app_update: tuple[str, str] | None = None

    def reapply_badges_to_mod_list(self) -> None:
        """Re-apply cached update and compatibility badges after refresh or theme switch."""
        if self.last_update_results:
            self.app.mod_list.set_updates(self.last_update_results)
            has_nexus = bool(self.app.config_manager.nexus_api_key.strip())
            updatable = [
                r for r in self.last_update_results if can_direct_update(r, has_nexus_key=has_nexus)
            ]
            self.app.mod_list.set_updatable_count(len(updatable))
        if self.last_compat_map:
            self.app.mod_list.set_compat(self.last_compat_map)

    def reapply_banners(self) -> None:
        """Re-apply SMAPI and SVMM self-update banners after a live theme rebuild."""
        if self.last_smapi_update is not None:
            self.app.top_bar.set_smapi_update(self.last_smapi_update[0], self.last_smapi_update[1])
        if self.last_app_update is not None:
            self.app.launch_bar.set_app_update(self.last_app_update[0], self.last_app_update[1])

    def check_svmm_update_async(self) -> None:
        token = self.app.config_manager.github_token

        def worker() -> None:
            res = check_svmm_update(__version__, github_token=token)
            if res is not None:
                self.app.safe_ui(lambda: self._on_svmm_update_found(res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_svmm_update_found(self, res: tuple[str, str]) -> None:
        self.last_app_update = res
        self.app.launch_bar.set_app_update(res[0], res[1])

    def check_smapi_update_async(self, installed_ver: str) -> None:
        token = self.app.config_manager.github_token
        cache_path = self.app.paths.update_cache_file

        def worker() -> None:
            res = check_smapi_update(installed_ver, github_token=token, cache_path=cache_path)
            self.app.safe_ui(lambda: self._on_smapi_update_checked(res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_smapi_update_checked(self, result: tuple[str, str] | None) -> None:
        self.last_smapi_update = result
        if result is not None:
            self.app.top_bar.set_smapi_update(result[0], result[1])
        else:
            self.app.top_bar.set_smapi_update(None)

    def install_or_update_smapi(self) -> None:
        token = self.app.config_manager.github_token
        installer_root = self.app.paths.smapi_installer_dir
        self.app.set_status("Fetching latest SMAPI release...", level="info")

        def worker() -> None:
            rel = fetch_latest_smapi_release(github_token=token)
            if rel is None:
                self.app.safe_ui(self._open_smapi_fallback)
                return
            try:
                installer_dir = download_and_extract_smapi(rel.download_url, installer_root)
                ok, msg = launch_smapi_installer(installer_dir)
                err = None if ok else msg
            except (OSError, ValueError) as exc:
                err = str(exc)
            self.app.safe_ui(lambda: self._on_smapi_installer_launched(rel.version, err))

        threading.Thread(target=worker, daemon=True).start()

    def _open_smapi_fallback(self) -> None:
        self.app.set_status("Could not reach GitHub; opening smapi.io...", level="warning")
        webbrowser.open("https://smapi.io/")

    def _on_smapi_installer_launched(self, version: str, err: str | None) -> None:
        if err is None:
            self.app.set_status(
                f"Launched SMAPI v{version} installer — complete it, then click Refresh.",
                level="success",
                auto_clear_ms=7000,
            )
            self.app.after(
                4000,
                lambda: self.app.safe_ui(
                    lambda: self.app.validate_game_path(self.app.config_manager.game_path)
                ),
            )
        else:
            self.app.set_status(f"SMAPI installer failed: {err}", level="error")

    def check_mod_updates(self) -> None:
        mods_snapshot = list(self.app.mods.current_mods)
        if not mods_snapshot:
            self.app.set_status("No mods to check for updates.", level="info")
            return

        token = self.app.config_manager.github_token
        nexus_key = self.app.config_manager.nexus_api_key
        cache_path = self.app.paths.update_cache_file
        self.app.set_status("Checking for mod updates...", level="info")

        def worker() -> None:
            checker = UpdateChecker(
                providers=[
                    GitHubUpdateProvider(token=token),
                    NexusUpdateProvider(api_key=nexus_key),
                ],
                cache_path=cache_path,
            )
            results = checker.check_mods(mods_snapshot)
            self.app.safe_ui(lambda: self._on_updates_checked(results))

        threading.Thread(target=worker, daemon=True).start()

    def _on_updates_checked(self, results: list[UpdateResult]) -> None:
        self.last_update_results = results
        self.app.mod_list.set_updates(results)
        has_nexus = bool(self.app.config_manager.nexus_api_key.strip())
        updatable = [r for r in results if can_direct_update(r, has_nexus_key=has_nexus)]
        self.app.mod_list.set_updatable_count(len(updatable))

        updates = [r for r in results if r.has_update]
        errors = [r for r in results if r.error]
        if updates:
            self.app.set_status(
                f"{len(updates)} update(s) available (hover ↑ badge for details).",
                level="warning",
            )
        elif errors and len(errors) == len(results):
            self.app.set_status("Update check failed (offline or rate-limited).", level="error")
        elif errors:
            checked_ok = len(results) - len(errors)
            self.app.set_status(
                f"Checked {checked_ok} mod(s); {len(errors)} failed (offline/rate-limit).",
                level="warning",
            )
        else:
            self.app.set_status(
                f"Checked {len(results)} mod(s) with UpdateKeys: all up to date.",
                level="success",
                auto_clear_ms=5000,
            )

    def check_smapi_compat(self) -> None:
        mods_snapshot = list(self.app.mods.current_mods)
        if not mods_snapshot:
            self.app.set_status("No mods to check compatibility for.", level="info")
            return

        cache_path = self.app.paths.smapi_compat_cache_file
        self.app.set_status("Checking smapi.io compatibility database...", level="info")

        def worker() -> None:
            compat_map = check_smapi_compatibility(mods_snapshot, cache_path=cache_path)
            self.app.safe_ui(lambda: self._on_compat_checked(compat_map))

        threading.Thread(target=worker, daemon=True).start()

    def _on_compat_checked(self, compat_map: dict[str, SmapiCompatInfo]) -> None:
        self.last_compat_map = compat_map
        self.app.mod_list.set_compat(compat_map)
        if not compat_map:
            self.app.set_status(
                "No compatibility data returned (offline or no UniqueIDs).", level="warning"
            )
            return
        broken = sum(1 for c in compat_map.values() if c.is_broken)
        warnings = sum(1 for c in compat_map.values() if c.is_warning)
        if broken or warnings:
            self.app.set_status(
                f"SMAPI Compat: {broken} broken/obsolete, {warnings} unofficial/workaround.",
                level="warning",
            )
        else:
            self.app.set_status(
                f"SMAPI Compat: all {len(compat_map)} checked mod(s) compatible!",
                level="success",
                auto_clear_ms=5000,
            )

    def update_single_mod(self, result: UpdateResult) -> None:
        active = self.app.config_manager.active_profile
        modpack_dir = self.app.profiles.active_modpack_dir()
        nexus_key = self.app.config_manager.nexus_api_key
        gh_token = self.app.config_manager.github_token
        self.app.mod_list.set_loading(
            True, f"Updating {result.mod_name} to v{result.latest_version}..."
        )
        self.app.set_status(f"Downloading update for '{result.mod_name}'...", level="info")

        def worker() -> None:
            try:
                installed = install_mod_update(
                    result,
                    modpack_dir,
                    nexus_api_key=nexus_key,
                    github_token=gh_token,
                )
                err: Exception | None = None
            except Exception as exc:  # noqa: BLE001
                installed = []
                err = exc
            self.app.safe_ui(lambda: self._on_single_update_done(active, result, installed, err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_single_update_done(
        self,
        profile_id: str,
        result: UpdateResult,
        installed: list[str],
        err: Exception | None,
    ) -> None:
        self.app.mod_list.set_loading(False)
        if err is None:
            current = self.app.config_manager.get_enabled_mods(profile_id)
            self.app.config_manager.set_enabled_mods(current + installed, profile_id)
            self.last_update_results = [
                r for r in self.last_update_results if r.folder_name != result.folder_name
            ]
            self.app.mods.refresh_mods()
            self.app.set_status(
                f"Updated '{result.mod_name}' to v{result.latest_version}!",
                level="success",
                auto_clear_ms=5000,
            )
            return

        self.app.mods.refresh_mods()
        self.app.set_status(f"Update failed: {err}", level="error")
        if (isinstance(err, NexusForbiddenError) or result.url) and messagebox.askyesno(
            "Open Release Page?",
            f"{err}\n\nOpen '{result.mod_name}' release page in your browser?",
        ):
            webbrowser.open(result.url)

    def update_all_mods(self) -> None:
        has_nexus = bool(self.app.config_manager.nexus_api_key.strip())
        targets = [
            r for r in self.last_update_results if can_direct_update(r, has_nexus_key=has_nexus)
        ]
        if not targets:
            return

        active = self.app.config_manager.active_profile
        modpack_dir = self.app.profiles.active_modpack_dir()
        nexus_key = self.app.config_manager.nexus_api_key
        gh_token = self.app.config_manager.github_token
        self.app.mod_list.set_loading(True, f"Updating {len(targets)} mod(s)...")

        def worker() -> None:
            updated_folders: list[str] = []
            failed: list[str] = []
            total = len(targets)
            for idx, res in enumerate(targets, start=1):
                self.app.safe_ui(
                    functools.partial(
                        self.app.set_status,
                        f"Updating {idx}/{total}: {res.mod_name}...",
                        level="info",
                    )
                )
                try:
                    updated_folders.extend(
                        install_mod_update(
                            res,
                            modpack_dir,
                            nexus_api_key=nexus_key,
                            github_token=gh_token,
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    failed.append(f"{res.mod_name} ({exc})")
            self.app.safe_ui(lambda: self._on_update_all_done(active, updated_folders, failed))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_all_done(
        self, profile_id: str, updated_folders: list[str], failed: list[str]
    ) -> None:
        self.app.mod_list.set_loading(False)
        self.app.mod_list.set_updatable_count(0)
        self.last_update_results = []
        if updated_folders:
            current = self.app.config_manager.get_enabled_mods(profile_id)
            self.app.config_manager.set_enabled_mods(current + updated_folders, profile_id)
        self.app.mods.refresh_mods()

        if failed:
            self.app.set_status(
                f"Updated {len(updated_folders)} folder(s); {len(failed)} failed.",
                level="warning",
            )
        else:
            self.app.set_status(
                f"Successfully updated {len(updated_folders)} mod folder(s)!",
                level="success",
                auto_clear_ms=5000,
            )
