"""Nintendo Switch-style bottom status footer with keycap hints and quick launch."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from collections.abc import Callable

import customtkinter as ctk

from src.ui.theme import COLORS, SPACING, font_bold, font_small


class SwitchFooterBar(ctk.CTkFrame):
    """Console-style bottom strip separated by a hairline divider with live status and hints."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_launch_modded: Callable[[], None],
        on_launch_vanilla: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self.grid_columnconfigure(0, weight=1)
        self._toast_after_id: str | None = None
        self._on_launch_modded = on_launch_modded
        self._on_launch_vanilla = on_launch_vanilla

        # Switch signature full-width thin divider line
        ctk.CTkFrame(self, height=1, fg_color=COLORS["border"]).grid(
            row=0, column=0, sticky="ew", padx=SPACING["lg"]
        )

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=SPACING["lg"], pady=(8, 12))
        bar.grid_columnconfigure(0, weight=1)

        # Left: Live status indicator
        self.status_label = ctk.CTkLabel(
            bar,
            text="● Ready.",
            anchor="w",
            font=font_small(),
            text_color=COLORS["text_muted"],
        )
        self.status_label.grid(row=0, column=0, sticky="ew")

        # Right: App update badge + Console keycap hints + Quick launch when in Mods view
        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.grid(row=0, column=1, sticky="e")

        self.app_update_btn = ctk.CTkButton(
            right,
            text="",
            height=26,
            width=116,
            corner_radius=13,
            font=font_small(),
            fg_color=COLORS["accent_soft"],
            hover_color=COLORS["accent"],
            text_color=COLORS["text_primary"],
        )

        self.hints_label = ctk.CTkLabel(
            right,
            text="◀ ▶ Modpacks   •   ↵ Open Mods   •   F5 Refresh",
            font=font_small(),
            text_color=COLORS["text_muted"],
        )
        self.hints_label.pack(side="left", padx=(8, 10))

        self.quick_vanilla_btn = ctk.CTkButton(
            right,
            text="Vanilla",
            height=30,
            width=78,
            corner_radius=15,
            font=font_small(),
            fg_color=COLORS["neutral_btn"],
            hover_color=COLORS["neutral_btn_hover"],
            text_color=COLORS["neutral_btn_text"],
            command=on_launch_vanilla,
        )

        self.quick_play_btn = ctk.CTkButton(
            right,
            text="▶ Launch SMAPI",
            height=30,
            width=136,
            corner_radius=15,
            font=font_bold(),
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
            command=on_launch_modded,
        )

    def set_view_mode(self, in_mods_view: bool) -> None:
        if in_mods_view:
            self.hints_label.configure(text="Esc Home   •   Ctrl+F Search   •   F5 Refresh")
            self.quick_vanilla_btn.pack(side="left", padx=(0, 6))
            self.quick_play_btn.pack(side="left")
        else:
            self.hints_label.configure(text="◀ ▶ Modpacks   •   ↵ Open Mods   •   F5 Refresh")
            self.quick_vanilla_btn.pack_forget()
            self.quick_play_btn.pack_forget()

    def cancel_pending_tasks(self) -> None:
        if self._toast_after_id is not None:
            try:
                self.after_cancel(self._toast_after_id)
            except tk.TclError:
                pass
            self._toast_after_id = None

    # --- LaunchBar-compatible interface ---
    def set_app_update(self, latest_version: str | None, url: str = "") -> None:
        if latest_version:
            self.app_update_btn.configure(
                text=f"↑ SVMM v{latest_version}",
                command=lambda u=url: webbrowser.open(u),
            )
            self.app_update_btn.pack(side="left", padx=(0, 6), before=self.hints_label)
        else:
            self.app_update_btn.pack_forget()

    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.quick_play_btn.configure(state=state)
        self.quick_vanilla_btn.configure(state=state)

    def set_status(self, message: str, level: str = "info", auto_clear_ms: int = 0) -> None:
        self.cancel_pending_tasks()
        color_map = {
            "info": COLORS["text_muted"],
            "success": COLORS["success_text"],
            "warning": COLORS["warning_text"],
            "error": COLORS["error_text"],
        }
        self.status_label.configure(
            text=f"● {message}", text_color=color_map.get(level, COLORS["text_muted"])
        )
        if auto_clear_ms > 0:
            self._toast_after_id = self.after(
                auto_clear_ms,
                lambda: (
                    self.status_label.configure(text="● Ready.", text_color=COLORS["text_muted"])
                    if self.winfo_exists()
                    else None
                ),
            )
