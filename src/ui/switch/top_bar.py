"""Nintendo Switch-style top status bar: brand avatar, breadcrumb, layout toggle, SMAPI & clock."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from src.ui.theme import COLORS, SPACING, font_bold, font_header, font_small


class SwitchTopBar(ctk.CTkFrame):
    """Minimalist Nintendo Switch-inspired top status bar with live clock and SMAPI status."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        version: str,
        logo_path: Path | None,
        initial_path: str,
        on_browse: Callable[[], None],
        on_go_home: Callable[[], None],
        on_switch_to_classic: Callable[[], None],
        on_install_smapi: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self._game_path = initial_path
        self._on_browse = on_browse
        self._on_go_home = on_go_home
        self._on_install_smapi = on_install_smapi
        self._clock_after_id: str | None = None
        self._logo_img: ctk.CTkImage | None = None
        self._in_mods_view = False
        self._active_modpack = "Default"
        self._bound_farms: list[str] = []

        self.grid_columnconfigure(2, weight=1)

        # --- Left: Circular Brand Avatar (click = Home) ---
        left_group = ctk.CTkFrame(self, fg_color="transparent")
        left_group.grid(row=0, column=0, sticky="w", padx=(SPACING["lg"], 8), pady=(14, 8))

        avatar_btn = ctk.CTkButton(
            left_group,
            text="" if (logo_path and logo_path.is_file()) else "SV",
            width=42,
            height=42,
            corner_radius=21,
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_hover"],
            border_width=2,
            border_color=COLORS["accent"],
            text_color=COLORS["text_primary"],
            font=font_bold(),
            command=on_go_home,
        )
        if logo_path and logo_path.is_file():
            try:
                pil_logo = Image.open(logo_path).convert("RGBA")
                self._logo_img = ctk.CTkImage(
                    light_image=pil_logo, dark_image=pil_logo, size=(28, 28)
                )
                avatar_btn.configure(image=self._logo_img)
            except OSError:
                pass
        avatar_btn.pack(side="left", padx=(0, 10))

        self.brand_label = ctk.CTkLabel(
            left_group,
            text=f"SVMM  v{version}",
            font=font_header(),
            text_color=COLORS["text_primary"],
        )
        self.brand_label.pack(side="left", padx=(0, 10))

        self.back_home_btn = ctk.CTkButton(
            left_group,
            text="◀ Home",
            height=30,
            width=86,
            corner_radius=15,
            font=font_small(),
            fg_color=COLORS["accent_soft"],
            hover_color=COLORS["accent"],
            text_color=COLORS["text_primary"],
            command=on_go_home,
        )

        self.view_pill = ctk.CTkLabel(
            left_group,
            text="",
            font=font_bold(),
            text_color=COLORS["accent"],
        )

        # --- Center-Left: 1-Click Switch ↔ Classic UI Toggle ---
        self.layout_btn = ctk.CTkButton(
            self,
            text="Classic UI",
            height=28,
            width=86,
            corner_radius=14,
            font=font_small(),
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_muted"],
            border_width=1,
            border_color=COLORS["border"],
            command=on_switch_to_classic,
        )
        self.layout_btn.grid(row=0, column=1, sticky="w", padx=4, pady=(14, 8))

        # --- Right: SMAPI Update + Game Status Pill (click to set path) + Console Clock ---
        right_group = ctk.CTkFrame(self, fg_color="transparent")
        right_group.grid(row=0, column=3, sticky="e", padx=(8, SPACING["lg"]), pady=(14, 8))

        self.smapi_update_btn = ctk.CTkButton(
            right_group,
            text="",
            height=28,
            width=120,
            corner_radius=14,
            font=font_small(),
            fg_color=COLORS["warning_bg"],
            hover_color=COLORS["warning_text"],
            text_color=COLORS["warning_text"],
        )

        self.validation_btn = ctk.CTkButton(
            right_group,
            text="● Checking...",
            height=30,
            corner_radius=15,
            font=font_small(),
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_muted"],
            border_width=1,
            border_color=COLORS["border"],
            command=on_browse,
        )
        self.validation_btn.pack(side="left", padx=(6, 12))

        self.clock_label = ctk.CTkLabel(
            right_group,
            text=datetime.now().strftime("%H:%M"),
            font=font_header(),
            text_color=COLORS["text_primary"],
        )
        self.clock_label.pack(side="left")

        self._tick_clock()

    def _tick_clock(self) -> None:
        if not self.winfo_exists():
            return
        self.clock_label.configure(text=datetime.now().strftime("%H:%M"))
        self._clock_after_id = self.after(30_000, self._tick_clock)

    def cancel_pending_tasks(self) -> None:
        if self._clock_after_id is not None:
            try:
                self.after_cancel(self._clock_after_id)
            except tk.TclError:
                pass
            self._clock_after_id = None

    def set_view_mode(self, in_mods_view: bool) -> None:
        self._in_mods_view = in_mods_view
        if in_mods_view:
            self.brand_label.pack_forget()
            self.back_home_btn.pack(side="left", padx=(0, 8))
            self.view_pill.configure(text=f"Modpack: {self._active_modpack}")
            self.view_pill.pack(side="left")
        else:
            self.back_home_btn.pack_forget()
            self.view_pill.pack_forget()
            self.brand_label.pack(side="left", padx=(0, 10))

    # --- TopBar-compatible interface used by controllers ---
    def set_active_modpack(self, name: str) -> None:
        self._active_modpack = name
        if self._in_mods_view:
            self.view_pill.configure(text=f"Modpack: {name}")

    def set_bound_farms(self, farm_labels: list[str]) -> None:
        self._bound_farms = list(farm_labels)

    def set_path(self, path: str) -> None:
        self._game_path = path

    def get_path(self) -> str:
        return self._game_path.strip()

    def set_validation_status(self, has_vanilla: bool, has_smapi: bool, message: str) -> None:
        if has_vanilla and has_smapi:
            color = COLORS["success_text"]
        elif has_vanilla or has_smapi:
            color = COLORS["warning_text"]
        else:
            color = COLORS["error_text"]
        self.validation_btn.configure(text=f"● {message}  ▾", text_color=color)
        if not has_smapi and has_vanilla and self._on_install_smapi is not None:
            self.smapi_update_btn.configure(
                text="↓ Install SMAPI",
                command=self._on_install_smapi,
            )
            self.smapi_update_btn.pack(side="left", padx=(0, 6), before=self.validation_btn)

    def set_smapi_update(self, latest_version: str | None, url: str = "") -> None:
        if latest_version:
            cmd = (
                self._on_install_smapi
                if self._on_install_smapi is not None
                else (lambda u=url or "https://smapi.io/": webbrowser.open(u))
            )
            self.smapi_update_btn.configure(
                text=f"↑ SMAPI v{latest_version}",
                command=cmd,
            )
            self.smapi_update_btn.pack(side="left", padx=(0, 6), before=self.validation_btn)
        else:
            self.smapi_update_btn.pack_forget()
