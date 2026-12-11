"""Entry point and .venv/CLI bootstrap for Stardew Valley Mod Manager."""

from __future__ import annotations

import os
import subprocess
import sys
import traceback
from pathlib import Path

IS_FROZEN = getattr(sys, "frozen", False)
PROJECT_ROOT = (
    Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
)


def _ensure_std_streams() -> None:
    """Ensure sys.stdout and sys.stderr are writable under pythonw.exe / --windowed builds."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115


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

    is_windowless = sys.platform == "win32" and (
        sys.stderr is None or Path(sys.executable).name.lower() == "pythonw.exe"
    )
    if sys.platform == "win32":
        candidates = (
            [venv_dir / "Scripts" / "pythonw.exe", venv_dir / "Scripts" / "python.exe"]
            if is_windowless
            else [venv_dir / "Scripts" / "python.exe", venv_dir / "Scripts" / "pythonw.exe"]
        )
    else:
        candidates = [venv_dir / "bin" / "python"]

    for python_bin in candidates:
        if python_bin.is_file():
            if is_windowless:
                subprocess.Popen(
                    [str(python_bin), str(Path(__file__).resolve()), *sys.argv[1:]],
                    cwd=str(PROJECT_ROOT),
                )
                sys.exit(0)
            result = subprocess.run(
                [str(python_bin), str(Path(__file__).resolve()), *sys.argv[1:]],
                cwd=str(PROJECT_ROOT),
                check=False,
            )
            sys.exit(result.returncode)


_ensure_venv()
_ensure_std_streams()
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


def _run_with_crash_report() -> None:
    try:
        main()
    except Exception:  # noqa: BLE001
        tb = traceback.format_exc()
        crash_log = PROJECT_ROOT / "SVMM_Data" / "crash.log"
        try:
            crash_log.parent.mkdir(parents=True, exist_ok=True)
            crash_log.write_text(tb, encoding="utf-8")
        except OSError:
            pass
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "SVMM Startup Error",
                f"Stardew Valley Mod Manager failed to start.\n\n"
                f"Details saved to: {crash_log}\n\n{tb[-800:]}",
            )
            root.destroy()
        except Exception:  # noqa: BLE001
            pass
        raise


if __name__ == "__main__":
    _run_with_crash_report()
