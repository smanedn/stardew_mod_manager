"""Nintendo Switch-inspired Home Screen: horizontal modpack carousel and circular tool dock."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Mapping
from pathlib import Path

import customtkinter as ctk

from src.core.config import ProfileData
from src.ui.switch.covers import generate_modpack_cover
from src.ui.theme import COLORS, SPACING, font_action, font_bold, font_small, font_title


class SwitchHomeView(ctk.CTkFrame):
    """Console Home screen showcasing modpacks as large tiles above a circular icon dock."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        modpacks_dir: Path,
        icon_cache_dir: Path,
        on_select: Callable[[str], None],
        on_open_mods: Callable[[], None],
        on_create: Callable[[str], None],
        on_delete: Callable[[], None],
        on_import: Callable[[], None],
        on_export: Callable[[], None],
        on_duplicate: Callable[[], None],
        on_share_modlist: Callable[[], None],
        on_launch_modded: Callable[[], None],
        on_launch_vanilla: Callable[[], None],
        on_open_nexus: Callable[[], None],
        on_open_saves: Callable[[], None],
        on_open_smapi_log: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_open_themes: Callable[[], None],
        on_export_bundle: Callable[[], None] | None = None,
        on_import_bundle: Callable[[], None] | None = None,
        on_rename: Callable[[], None] | None = None,
        on_coop_check: Callable[[], None] | None = None,
        on_open_modpack_folder: Callable[[], None] | None = None,
        on_create_shortcut: Callable[[], None] | None = None,
        on_save_config_preset: Callable[[], None] | None = None,
        on_restore_config_preset: Callable[[], None] | None = None,
        on_open_asset_conflicts: Callable[[], None] | None = None,
        on_open_trash: Callable[[], None] | None = None,
        on_open_onboarding: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self._modpacks_dir = modpacks_dir
        self._icon_cache_dir = icon_cache_dir

        self._on_select = on_select
        self._on_open_mods = on_open_mods
        self._on_create = on_create
        self._on_delete = on_delete
        self._on_import = on_import
        self._on_export = on_export
        self._on_duplicate = on_duplicate
        self._on_share_modlist = on_share_modlist
        self._on_export_bundle = on_export_bundle
        self._on_import_bundle = on_import_bundle
        self._on_rename = on_rename
        self._on_coop_check = on_coop_check
        self._on_open_modpack_folder = on_open_modpack_folder
        self._on_create_shortcut = on_create_shortcut
        self._on_save_config_preset = on_save_config_preset
        self._on_restore_config_preset = on_restore_config_preset
        self._on_open_asset_conflicts = on_open_asset_conflicts
        self._on_open_trash = on_open_trash
        self._on_open_onboarding = on_open_onboarding
        self._on_open_saves = on_open_saves
        self._on_open_smapi_log = on_open_smapi_log

        self._profile_order: list[str] = []
        self._profiles_map: dict[str, ProfileData] = {}
        self._active_profile: str = "Default"
        self._bound_farms: list[str] = []
        self._can_delete = False
        self._tile_images: list[ctk.CTkImage] = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        # --- Row 1: Highlighted Active Modpack Title (Switch cyan header style) ---
        hero_header = ctk.CTkFrame(self, fg_color="transparent")
        hero_header.grid(row=1, column=0, sticky="ew", padx=SPACING["lg"] * 2, pady=(4, 6))
        hero_header.grid_columnconfigure(0, weight=1)

        self.active_title_label = ctk.CTkLabel(
            hero_header,
            text="Default",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color=COLORS["accent"],
            anchor="w",
        )
        self.active_title_label.grid(row=0, column=0, sticky="w")

        self.active_subtitle_label = ctk.CTkLabel(
            hero_header,
            text="0 enabled mods  •  Click tile again or press Enter to manage mods",
            font=font_small(),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        self.active_subtitle_label.grid(row=1, column=0, sticky="w", pady=(2, 0))

        # --- Row 2: Horizontal Modpack Tile Carousel ---
        carousel_shell = ctk.CTkFrame(self, fg_color="transparent")
        carousel_shell.grid(row=2, column=0, sticky="ew", padx=SPACING["md"], pady=(6, 14))
        carousel_shell.grid_columnconfigure(1, weight=1)

        nav_btn_cfg = {
            "width": 34,
            "height": 84,
            "corner_radius": 17,
            "font": ctk.CTkFont(size=20, weight="bold"),
            "fg_color": COLORS["surface"],
            "hover_color": COLORS["surface_hover"],
            "text_color": COLORS["text_primary"],
            "border_width": 1,
            "border_color": COLORS["border"],
        }
        ctk.CTkButton(
            carousel_shell,
            text="‹",
            command=self.select_prev_profile,
            **nav_btn_cfg,
        ).grid(row=0, column=0, padx=(0, 8))

        self.carousel = ctk.CTkScrollableFrame(
            carousel_shell,
            orientation="horizontal",
            height=236,
            fg_color="transparent",
            corner_radius=12,
        )
        self.carousel.grid(row=0, column=1, sticky="ew")

        ctk.CTkButton(
            carousel_shell,
            text="›",
            command=self.select_next_profile,
            **nav_btn_cfg,
        ).grid(row=0, column=2, padx=(8, 0))

        # --- Row 3: Centered Primary Action Pills ---
        action_bar = ctk.CTkFrame(self, fg_color="transparent")
        action_bar.grid(row=3, column=0, pady=(2, 18))

        self.modded_btn = ctk.CTkButton(
            action_bar,
            text="▶  Launch Modded (SMAPI)",
            height=44,
            width=226,
            corner_radius=22,
            font=font_action(),
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
            command=on_launch_modded,
        )
        self.modded_btn.pack(side="left", padx=6)

        self.manage_mods_btn = ctk.CTkButton(
            action_bar,
            text="▦  Manage Mods",
            height=44,
            width=168,
            corner_radius=22,
            font=font_action(),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=("#FFFFFF", "#FFFFFF"),
            command=on_open_mods,
        )
        self.manage_mods_btn.pack(side="left", padx=6)

        self.vanilla_btn = ctk.CTkButton(
            action_bar,
            text="Launch Vanilla",
            height=44,
            width=136,
            corner_radius=22,
            font=font_bold(),
            fg_color=COLORS["neutral_btn"],
            hover_color=COLORS["neutral_btn_hover"],
            text_color=COLORS["neutral_btn_text"],
            command=on_launch_vanilla,
        )
        self.vanilla_btn.pack(side="left", padx=6)

        self.more_btn = ctk.CTkButton(
            action_bar,
            text="⋯",
            height=44,
            width=44,
            corner_radius=22,
            font=font_title(),
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_primary"],
            border_width=1,
            border_color=COLORS["border"],
            command=self._show_modpack_menu,
        )
        self.more_btn.pack(side="left", padx=6)

        # --- Row 5: Iconic Nintendo Switch Circular Icon Dock ---
        dock_wrap = ctk.CTkFrame(self, fg_color="transparent")
        dock_wrap.grid(row=5, column=0, pady=(4, 16))

        dock_items: list[tuple[str, str, str, Callable[[], None]]] = [
            ("▦", "Mods", COLORS["accent"][0], on_open_mods),
            ("★", "Nexus", "#F59E0B", on_open_nexus),
            ("◈", "Saves", "#10B981", on_open_saves),
            ("⇄", "Co-op", "#EC4899", on_coop_check or (lambda: None)),
            ("⚒", "Tools", "#38BDF8", self._show_tools_menu),
            ("◐", "Themes", "#A855F7", on_open_themes),
            ("⚙", "Settings", COLORS["text_muted"][0], on_open_settings),
        ]

        self._tools_dock_btn: ctk.CTkButton | None = None
        for glyph, label, ring_color, handler in dock_items:
            cell = ctk.CTkFrame(dock_wrap, fg_color="transparent")
            cell.pack(side="left", padx=12)

            btn = ctk.CTkButton(
                cell,
                text=glyph,
                width=54,
                height=54,
                corner_radius=27,
                font=ctk.CTkFont(size=20, weight="bold"),
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_hover"],
                text_color=ring_color,
                border_width=2,
                border_color=COLORS["border"],
                command=handler,
            )
            btn.pack()
            if label == "Tools":
                self._tools_dock_btn = btn

            ctk.CTkLabel(
                cell,
                text=label,
                font=font_small(),
                text_color=COLORS["text_muted"],
            ).pack(pady=(4, 0))

    def _themed_menu(self) -> tk.Menu:
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg = COLORS["surface"][1] if is_dark else COLORS["surface"][0]
        fg = COLORS["text_primary"][1] if is_dark else COLORS["text_primary"][0]
        return tk.Menu(
            self,
            tearoff=0,
            bg=bg,
            fg=fg,
            activebackground=COLORS["accent"][0],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=1,
        )

    def _show_modpack_menu(self) -> None:
        menu = self._themed_menu()
        if self._on_rename is not None:
            menu.add_command(label="Rename Modpack", command=self._on_rename)
        menu.add_command(label="Duplicate Modpack", command=self._on_duplicate)
        menu.add_command(
            label="Delete Modpack",
            command=self._on_delete,
            state="normal" if self._can_delete else "disabled",
        )
        menu.add_separator()
        menu.add_command(label="Import Modlist (.json)", command=self._on_import)
        menu.add_command(label="Export Modlist (.json)", command=self._on_export)
        menu.add_command(label="Share Modlist (Markdown / JSON)", command=self._on_share_modlist)
        if self._on_import_bundle is not None and self._on_export_bundle is not None:
            menu.add_separator()
            menu.add_command(label="Import Modpack Bundle (.zip)", command=self._on_import_bundle)
            menu.add_command(label="Export Modpack Bundle (.zip)", command=self._on_export_bundle)
        if self._on_save_config_preset is not None and self._on_restore_config_preset is not None:
            menu.add_separator()
            menu.add_command(label="Save Mod Configs Snapshot", command=self._on_save_config_preset)
            menu.add_command(
                label="Restore Mod Configs Snapshot", command=self._on_restore_config_preset
            )
        if self._on_create_shortcut is not None:
            menu.add_separator()
            menu.add_command(label="Create Desktop Shortcut", command=self._on_create_shortcut)
        if self._on_open_modpack_folder is not None:
            menu.add_separator()
            menu.add_command(label="Open Modpack Folder", command=self._on_open_modpack_folder)

        x = self.more_btn.winfo_rootx()
        y = self.more_btn.winfo_rooty() + self.more_btn.winfo_height() + 4
        menu.tk_popup(x, y)

    def _show_tools_menu(self) -> None:
        menu = self._themed_menu()
        menu.add_command(label="SMAPI Log Analyzer", command=self._on_open_smapi_log)
        if self._on_open_asset_conflicts is not None:
            menu.add_command(label="Asset Conflict Scanner", command=self._on_open_asset_conflicts)
        if self._on_open_trash is not None:
            menu.add_command(label="Mod Trash Bin (Restore)", command=self._on_open_trash)
        menu.add_separator()
        menu.add_command(label="Save Backups & Farm Bindings", command=self._on_open_saves)
        if self._on_coop_check is not None:
            menu.add_command(label="Co-op Parity Check", command=self._on_coop_check)
        if self._on_open_onboarding is not None:
            menu.add_separator()
            menu.add_command(label="Quick Setup Wizard", command=self._on_open_onboarding)
        if self._on_open_modpack_folder is not None:
            menu.add_separator()
            menu.add_command(label="Open Modpack Folder", command=self._on_open_modpack_folder)

        anchor = self._tools_dock_btn or self
        x = anchor.winfo_rootx()
        y = anchor.winfo_rooty() - 10
        menu.tk_popup(x, y)

    def _prompt_create_profile(self) -> None:
        dialog = ctk.CTkInputDialog(
            text="Enter a name for the new modpack:",
            title="Create New Modpack",
        )
        name = dialog.get_input()
        if name and name.strip():
            self._on_create(name.strip())

    def _on_tile_clicked(self, profile_id: str) -> None:
        if profile_id == self._active_profile:
            self._on_open_mods()
        else:
            self._on_select(profile_id)

    def select_prev_profile(self) -> None:
        if len(self._profile_order) <= 1 or self._active_profile not in self._profile_order:
            return
        idx = self._profile_order.index(self._active_profile)
        target = self._profile_order[(idx - 1) % len(self._profile_order)]
        self._on_select(target)

    def select_next_profile(self) -> None:
        if len(self._profile_order) <= 1 or self._active_profile not in self._profile_order:
            return
        idx = self._profile_order.index(self._active_profile)
        target = self._profile_order[(idx + 1) % len(self._profile_order)]
        self._on_select(target)

    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.modded_btn.configure(state=state)
        self.vanilla_btn.configure(state=state)

    def set_bound_farms(self, farm_labels: list[str]) -> None:
        self._bound_farms = list(farm_labels)
        self._update_hero_subtitle()

    def _update_hero_subtitle(self) -> None:
        pdata = self._profiles_map.get(self._active_profile)
        count = len(pdata.get("enabled_mods", [])) if pdata else 0
        parts = [f"{count} enabled mod(s)"]
        if self._bound_farms:
            parts.append(f"Bound Farms: {', '.join(self._bound_farms)}")
        parts.append("Click focused tile or press Enter to open Mod Library")
        self.active_subtitle_label.configure(text="  •  ".join(parts))
        self.manage_mods_btn.configure(text=f"▦  Manage Mods ({count})")

    # --- ProfileSidebar-compatible methods ---
    def clear_new_profile_entry(self) -> None:
        return None

    def render_profiles(self, profiles: Mapping[str, ProfileData], active_profile: str) -> None:
        self._profiles_map = dict(profiles)
        self._profile_order = list(profiles.keys())
        self._active_profile = active_profile
        self._can_delete = len(profiles) > 1

        for widget in self.carousel.winfo_children():
            widget.destroy()
        self._tile_images.clear()

        active_data = profiles.get(active_profile)
        active_name = active_data.get("name", active_profile) if active_data else active_profile
        self.active_title_label.configure(text=active_name)
        self._update_hero_subtitle()

        for col_idx, (pid, pdata) in enumerate(profiles.items()):
            is_active = pid == active_profile
            display_name = str(pdata.get("name", pid))
            mod_count = len(pdata.get("enabled_mods", []))

            tile = ctk.CTkFrame(
                self.carousel,
                width=196,
                height=214,
                corner_radius=14,
                fg_color=COLORS["surface"] if is_active else COLORS["surface_alt"],
                border_width=3 if is_active else 1,
                border_color=COLORS["accent"] if is_active else COLORS["border"],
            )
            tile.grid(row=0, column=col_idx, padx=8, pady=8)
            tile.grid_propagate(False)
            tile.grid_columnconfigure(0, weight=1)

            cover_pil = generate_modpack_cover(
                pid,
                display_name,
                modpack_dir=self._modpacks_dir / pid,
                icon_cache_dir=self._icon_cache_dir,
                size=(176, 132),
            )
            ctk_cover = ctk.CTkImage(light_image=cover_pil, dark_image=cover_pil, size=(176, 132))
            self._tile_images.append(ctk_cover)

            cover_lbl = ctk.CTkLabel(tile, text="", image=ctk_cover)
            cover_lbl.grid(row=0, column=0, padx=10, pady=(10, 6))

            short_name = display_name if len(display_name) <= 20 else f"{display_name[:17]}..."
            title_lbl = ctk.CTkLabel(
                tile,
                text=short_name,
                font=font_bold(),
                text_color=COLORS["accent"] if is_active else COLORS["text_primary"],
                anchor="w",
            )
            title_lbl.grid(row=1, column=0, sticky="ew", padx=12)

            badge_text = f"● {mod_count} enabled" if is_active else f"{mod_count} enabled"
            badge_lbl = ctk.CTkLabel(
                tile,
                text=badge_text,
                font=font_small(),
                text_color=COLORS["success_text"] if is_active else COLORS["text_muted"],
                anchor="w",
            )
            badge_lbl.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 8))

            for clickable in (tile, cover_lbl, title_lbl, badge_lbl):
                clickable.bind("<Button-1>", lambda _e, p=pid: self._on_tile_clicked(p))
                clickable.bind("<Double-Button-1>", lambda _e, p=pid: self._open_profile_mods(p))

        # Final "+ New Modpack" tile
        add_tile = ctk.CTkFrame(
            self.carousel,
            width=168,
            height=214,
            corner_radius=14,
            fg_color=COLORS["surface_alt"],
            border_width=1,
            border_color=COLORS["border"],
        )
        add_tile.grid(row=0, column=len(profiles), padx=8, pady=8)
        add_tile.grid_propagate(False)
        add_tile.grid_columnconfigure(0, weight=1)
        add_tile.grid_rowconfigure(0, weight=1)

        add_inner = ctk.CTkFrame(add_tile, fg_color="transparent")
        add_inner.grid(row=0, column=0)

        plus_lbl = ctk.CTkLabel(
            add_inner,
            text="+",
            font=ctk.CTkFont(size=36, weight="bold"),
            text_color=COLORS["accent"],
        )
        plus_lbl.pack()

        new_lbl = ctk.CTkLabel(
            add_inner,
            text="New Modpack",
            font=font_bold(),
            text_color=COLORS["text_muted"],
        )
        new_lbl.pack(pady=(4, 0))

        for clickable in (add_tile, add_inner, plus_lbl, new_lbl):
            clickable.bind("<Button-1>", lambda _e: self._prompt_create_profile())

    def _open_profile_mods(self, profile_id: str) -> None:
        if profile_id != self._active_profile:
            self._on_select(profile_id)
        self._on_open_mods()
