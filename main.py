"""Entry point and .venv/CLI bootstrap for Stardew Valley Mod Manager."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

IS_FROZEN = getattr(sys, "frozen", False)
PROJECT_ROOT = (
    Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
)


def _ensure_venv() -> None:
    """Re-launch using .venv Python when double-clicked or run with system Python."""
    if IS_FROZEN:
        return
    venv_dir = PROJECT_ROOT / ".venv"
    if not venv_dir.is_dir():
        return

    try:
        in_venv = Path(sys.prefix).resolve() == venv_dir.resolve()
    except OSError:
        in_venv = False

    if in_venv:
        return

    candidates = (
        [venv_dir / "Scripts" / "pythonw.exe", venv_dir / "Scripts" / "python.exe"]
        if sys.platform == "win32"
        else [venv_dir / "bin" / "python"]
    )
    for python_bin in candidates:
        if python_bin.is_file():
            subprocess.Popen(
                [str(python_bin), str(Path(__file__).resolve()), *sys.argv[1:]],
                cwd=str(PROJECT_ROOT),
            )
            sys.exit(0)


_ensure_venv()
os.chdir(PROJECT_ROOT)

import customtkinter as ctk

from src.app.helpers import sync_and_launch_modded_profile
from src.app.paths import resolve_app_paths
from src.app.window import SVModManagerApp
from src.core.config import ConfigManager
from src.core.nexus_installer import install_from_nexus
from src.core.nxm_ipc import try_forward_nxm_link


def main() -> None:
    """Handle CLI flags (nxm://, --launch-profile) and launch the SVMM GUI."""
    paths = resolve_app_paths(Path(__file__))
    ctk.set_default_color_theme("blue")
    startup_status: tuple[str, str] | None = None

    if len(sys.argv) > 1 and sys.argv[1].lower().startswith("nxm://"):
        nxm_url = sys.argv[1]
        if try_forward_nxm_link(paths.ipc_session_file, nxm_url):
            return
        cfg = ConfigManager(paths.config_file)
        active = cfg.active_profile
        modpack_dir = paths.modpacks_dir / active
        try:
            installed = install_from_nexus(nxm_url, cfg.nexus_api_key, modpack_dir)
            current = cfg.get_enabled_mods(active)
            cfg.set_enabled_mods(current + installed, active)
            startup_status = (
                f"Installed {', '.join(installed)} via nxm:// into '{active}'.",
                "success",
            )
        except (OSError, ValueError) as exc:
            startup_status = (f"nxm:// install failed: {exc}", "error")

    if len(sys.argv) > 2 and sys.argv[1] == "--launch-profile":
        target_profile = sys.argv[2]
        cfg = ConfigManager(paths.config_file)
        if target_profile in cfg.profiles:
            cfg.active_profile = target_profile
            ok, msg = sync_and_launch_modded_profile(paths, cfg, target_profile)
            if ok:
                return
            startup_status = (f"Shortcut launch failed: {msg}", "error")
        else:
            startup_status = (f"Modpack '{target_profile}' not found.", "error")

    app = SVModManagerApp(paths)
    if startup_status is not None:
        msg, level = startup_status
        app.after(300, lambda: app.set_status(msg, level=level))
    app.mainloop()


if __name__ == "__main__":
    main()
