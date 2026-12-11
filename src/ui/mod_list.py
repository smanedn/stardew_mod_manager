"""Revamped mod list panel with compact 2-row toolbar, sorting, and batched mod cards."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from src.core.dependencies import ModIssue
from src.core.mod_icons import load_mod_icon
from src.core.mod_scanner import ModInfo
from src.core.smapi_compat import SmapiCompatInfo
from src.core.updater import UpdateResult
from src.ui.theme import COLORS, SPACING, font_bold, font_small
from src.ui.tooltip import ToolTip

_SORT_OPTIONS = ("Name (A–Z)", "Enabled First", "Author (A–Z)", "Issues First", "Updates First")


@dataclass
class ModRowWidgets:
    """Strongly typed widget references for a single mod card."""

    card: ctk.CTkFrame
    img_lbl: ctk.CTkLabel
    ctk_img: ctk.CTkImage | None
    switch: ctk.CTkSwitch
    var: ctk.BooleanVar
    compat_lbl: ctk.CTkLabel
    compat_tip: ToolTip
    warn_lbl: ctk.CTkLabel
    warn_tip: ToolTip
    upd_btn: ctk.CTkButton
    upd_tip: ToolTip


class ModListPanel(ctk.CTkFrame):
    """Scrollable mod card list with toolbar, filter chips, sorting, and mod thumbnails."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_toggle: Callable[[list[str]], None],
        on_refresh: Callable[[], None],
        on_install_zip: Callable[[], None],
        on_install_nexus: Callable[[], None],
        on_check_updates: Callable[[], None],
        on_show_details: Callable[[ModInfo], None] | None = None,
        on_update_mod: Callable[[UpdateResult], None] | None = None,
        on_update_all: Callable[[], None] | None = None,
        on_fix_deps: Callable[[], None] | None = None,
        on_check_compat: Callable[[], None] | None = None,
        on_bulk_uninstall: Callable[[list[ModInfo]], None] | None = None,
        icon_cache_dir: Path | None = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=COLORS["surface"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._on_toggle = on_toggle
        self._on_refresh = on_refresh
        self._on_check_updates = on_check_updates
        self._on_check_compat = on_check_compat
        self._on_show_details = on_show_details
        self._on_update_mod = on_update_mod
        self._on_bulk_uninstall = on_bulk_uninstall
        self._icon_cache_dir = icon_cache_dir or Path("SVMM_Data") / "mod_icons"

        self._mods: list[ModInfo] = []
        self._enabled_set: set[str] = set()
        self._status_filter = "all"
        self._sort_mode = _SORT_OPTIONS[0]
        self._issues_by_folder: dict[str, list[ModIssue]] = {}
        self._updates_by_folder: dict[str, UpdateResult] = {}
        self._compat_by_folder: dict[str, SmapiCompatInfo] = {}
        self._issue_folders: set[str] = set()
        self._update_folders: set[str] = set()
        self._selected_folders: set[str] = set()
        self._last_clicked_folder: str | None = None
        self._visible_order: list[str] = []

        self._render_gen = 0
        self._card_batch_after_id: str | None = None
        self._icon_batch_after_id: str | None = None
        self._search_after_id: str | None = None
        self._mod_rows: dict[str, ModRowWidgets] = {}
        self._active_profile_name = "Default"

        # --- Row 0: Search + Primary Actions ---
        top_toolbar = ctk.CTkFrame(self, fg_color="transparent")
        top_toolbar.grid(row=0, column=0, sticky="ew", padx=SPACING["md"], pady=(SPACING["md"], 6))
        top_toolbar.grid_columnconfigure(0, weight=1)

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", self._schedule_filter)
        self.search_entry = ctk.CTkEntry(
            top_toolbar,
            height=32,
            textvariable=self.search_var,
            placeholder_text="Search mods by name, author, UniqueID, or folder (Ctrl+F)...",
            fg_color=COLORS["surface_alt"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
        )
        self.search_entry.grid(row=0, column=0, sticky="ew", padx=(0, SPACING["sm"]))

        subtle_btn = {
            "height": 32,
            "font": font_small(),
            "fg_color": COLORS["neutral_btn"],
            "hover_color": COLORS["neutral_btn_hover"],
            "text_color": COLORS["neutral_btn_text"],
        }

        self.install_btn = ctk.CTkButton(
            top_toolbar,
            text="+ Install",
            height=32,
            width=96,
            font=font_small(),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            command=on_install_zip,
        )
        self.install_btn.grid(row=0, column=1, padx=(0, 6))

        self.nexus_btn = ctk.CTkButton(
            top_toolbar,
            text="Nexus Mods",
            width=102,
            command=on_install_nexus,
            **subtle_btn,
        )
        self.nexus_btn.grid(row=0, column=2, padx=(0, 6))

        self.actions_btn = ctk.CTkButton(
            top_toolbar,
            text="Actions ▾",
            width=92,
            command=self._show_actions_menu,
            **subtle_btn,
        )
        self.actions_btn.grid(row=0, column=3)

        self.update_all_btn = ctk.CTkButton(
            top_toolbar,
            text="Update All",
            height=32,
            width=106,
            font=font_small(),
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
            command=on_update_all,
        )

        self.fix_deps_btn = ctk.CTkButton(
            top_toolbar,
            text="Fix Deps",
            height=32,
            width=94,
            font=font_small(),
            fg_color=COLORS["warning_bg"],
            hover_color=COLORS["warning_text"],
            text_color=COLORS["warning_text"],
            command=on_fix_deps,
        )

        self.selected_btn = ctk.CTkButton(
            top_toolbar,
            text="Selected (0) ▾",
            height=32,
            width=112,
            font=font_small(),
            fg_color=COLORS["accent_soft"],
            hover_color=COLORS["accent"],
            text_color=COLORS["text_primary"],
            command=self._show_selected_menu,
        )

        # --- Row 1: Filter Chips + Sort Selector + Mod Count Pill ---
        chip_bar = ctk.CTkFrame(self, fg_color="transparent")
        chip_bar.grid(row=1, column=0, sticky="ew", padx=SPACING["md"], pady=(0, 6))
        chip_bar.grid_columnconfigure(1, weight=1)

        self.filter_chips = ctk.CTkSegmentedButton(
            chip_bar,
            values=["All", "Enabled", "Disabled", "Issues ⚠", "Updates ↑"],
            height=28,
            font=font_small(),
            fg_color=COLORS["surface_alt"],
            selected_color=COLORS["accent"],
            selected_hover_color=COLORS["accent_hover"],
            unselected_color=COLORS["surface_alt"],
            unselected_hover_color=COLORS["surface_hover"],
            text_color=COLORS["text_primary"],
            command=self._on_filter_chip_changed,
        )
        self.filter_chips.set("All")
        self.filter_chips.grid(row=0, column=0, sticky="w")

        self.sort_menu = ctk.CTkOptionMenu(
            chip_bar,
            values=list(_SORT_OPTIONS),
            height=28,
            width=132,
            font=font_small(),
            fg_color=COLORS["surface_alt"],
            button_color=COLORS["neutral_btn"],
            button_hover_color=COLORS["neutral_btn_hover"],
            dropdown_fg_color=COLORS["surface"],
            text_color=COLORS["text_primary"],
            command=self._on_sort_changed,
        )
        self.sort_menu.set(self._sort_mode)
        self.sort_menu.grid(row=0, column=2, sticky="e", padx=(0, 8))

        self.count_label = ctk.CTkLabel(
            chip_bar,
            text="0 / 0 enabled",
            font=font_small(),
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text_muted"],
            corner_radius=6,
            padx=10,
            pady=3,
        )
        self.count_label.grid(row=0, column=3, sticky="e")

        # --- Row 2: Scrollable Mod Cards ---
        self.scroll_frame = ctk.CTkScrollableFrame(self, fg_color=COLORS["bg_app"], corner_radius=8)
        self.scroll_frame.grid(
            row=2, column=0, sticky="nsew", padx=SPACING["md"], pady=(0, SPACING["md"])
        )
        self.scroll_frame.grid_columnconfigure(0, weight=1)

        self.empty_label = ctk.CTkLabel(self.scroll_frame, text="", text_color=COLORS["text_muted"])

    def cancel_pending_tasks(self) -> None:
        """Cancel all scheduled Tk timers (safe to call before destroying the widget)."""
        self._render_gen += 1
        for attr in ("_search_after_id", "_card_batch_after_id", "_icon_batch_after_id"):
            after_id = getattr(self, attr, None)
            if after_id is not None:
                try:
                    self.after_cancel(after_id)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _show_actions_menu(self) -> None:
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg = COLORS["surface"][1] if is_dark else COLORS["surface"][0]
        fg = COLORS["text_primary"][1] if is_dark else COLORS["text_primary"][0]
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=bg,
            fg=fg,
            activebackground=COLORS["accent"][0],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=1,
        )
        menu.add_command(label="Check Mod Updates", command=self._on_check_updates)
        if self._on_check_compat is not None:
            menu.add_command(label="Check SMAPI Compatibility", command=self._on_check_compat)
        menu.add_separator()
        menu.add_command(label="Select All Visible", command=self.select_all)
        menu.add_command(label="Deselect All Visible", command=self.deselect_all)
        menu.add_separator()
        menu.add_command(label="Refresh Mod List", command=self._on_refresh)

        x = self.actions_btn.winfo_rootx()
        y = self.actions_btn.winfo_rooty() + self.actions_btn.winfo_height() + 2
        menu.tk_popup(x, y)

    def focus_search(self) -> None:
        self.search_entry.focus_set()

    def clear_search(self) -> None:
        if self.search_var.get():
            self.search_var.set("")

    def set_loading(self, loading: bool, message: str = "Scanning modpack...") -> None:
        state = "disabled" if loading else "normal"
        self.actions_btn.configure(state=state)
        self.install_btn.configure(state=state)
        self.nexus_btn.configure(state=state)
        if loading:
            for row in self._mod_rows.values():
                row.card.grid_remove()
            self.empty_label.configure(text=message)
            self.empty_label.grid(row=0, column=0, padx=SPACING["md"], pady=32)

    def _build_mod_card(self, mod: ModInfo) -> ModRowWidgets:
        card = ctk.CTkFrame(
            self.scroll_frame,
            fg_color=COLORS["surface"],
            corner_radius=8,
            border_width=1,
            border_color=COLORS["border"],
        )
        card.grid_columnconfigure(2, weight=1)
        card.bind("<Button-1>", lambda e, f=mod.folder_name: self._on_card_click(f, e))

        # Column 0: 42x42 Mod Thumbnail Image (lazy-loaded in batches)
        img_lbl = ctk.CTkLabel(card, text="", width=42, height=42)
        img_lbl.grid(row=0, column=0, rowspan=2, padx=(10, 6), pady=8)
        img_lbl.bind("<Button-1>", lambda e, f=mod.folder_name: self._on_card_click(f, e))

        # Column 1: Enable/Disable Switch
        var = ctk.BooleanVar(value=mod.folder_name in self._enabled_set)
        switch = ctk.CTkSwitch(
            card,
            text="",
            width=42,
            variable=var,
            progress_color=COLORS["accent"],
            command=lambda f=mod.folder_name, v=var: self._on_switch_toggled(f, v),
        )
        switch.grid(row=0, column=1, rowspan=2, padx=(4, 6), pady=10)

        # Column 2: Title + Version + Author / Folder
        title_row = ctk.CTkFrame(card, fg_color="transparent")
        title_row.grid(row=0, column=2, sticky="ew", padx=(0, 8), pady=(8, 0))
        title_row.bind("<Button-1>", lambda e, f=mod.folder_name: self._on_card_click(f, e))

        name_lbl = ctk.CTkLabel(
            title_row,
            text=mod.name,
            font=font_bold(),
            text_color=COLORS["warning_text"] if mod.error else COLORS["text_primary"],
            anchor="w",
        )
        name_lbl.pack(side="left")
        name_lbl.bind("<Button-1>", lambda e, f=mod.folder_name: self._on_card_click(f, e))

        ctk.CTkLabel(
            title_row,
            text=f"v{mod.version}",
            font=font_small(),
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text_muted"],
            corner_radius=4,
            padx=6,
            pady=1,
        ).pack(side="left", padx=(8, 0))

        if mod.author:
            ctk.CTkLabel(
                title_row,
                text=f"by {mod.author}",
                font=font_small(),
                text_color=COLORS["text_muted"],
            ).pack(side="left", padx=(8, 0))

        sub_text = mod.folder_name if not mod.error else f"{mod.folder_name}  •  {mod.error}"
        sub_lbl = ctk.CTkLabel(
            card,
            text=sub_text,
            font=font_small(),
            text_color=COLORS["warning_text"] if mod.error else COLORS["text_muted"],
            anchor="w",
        )
        sub_lbl.grid(row=1, column=2, sticky="ew", padx=(0, 8), pady=(0, 8))
        sub_lbl.bind("<Button-1>", lambda e, f=mod.folder_name: self._on_card_click(f, e))

        # Right badges + Details button
        compat_lbl = ctk.CTkLabel(
            card,
            text="",
            font=font_small(),
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text_muted"],
            corner_radius=6,
            padx=8,
            pady=2,
        )
        compat_tip = ToolTip(compat_lbl, "")

        warn_lbl = ctk.CTkLabel(
            card,
            text="",
            font=font_small(),
            fg_color=COLORS["warning_bg"],
            text_color=COLORS["warning_text"],
            corner_radius=6,
            padx=8,
            pady=2,
        )
        warn_tip = ToolTip(warn_lbl, "")

        upd_btn = ctk.CTkButton(
            card,
            text="",
            width=74,
            height=26,
            font=font_small(),
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
        )
        upd_tip = ToolTip(upd_btn, "")

        if self._on_show_details is not None:
            ctk.CTkButton(
                card,
                text="Details",
                width=64,
                height=26,
                font=font_small(),
                fg_color=COLORS["neutral_btn"],
                hover_color=COLORS["neutral_btn_hover"],
                text_color=COLORS["neutral_btn_text"],
                command=lambda m=mod: self._show_details(m),
            ).grid(row=0, column=6, rowspan=2, padx=(4, 10), pady=8)

        row = ModRowWidgets(
            card=card,
            img_lbl=img_lbl,
            ctk_img=None,
            switch=switch,
            var=var,
            compat_lbl=compat_lbl,
            compat_tip=compat_tip,
            warn_lbl=warn_lbl,
            warn_tip=warn_tip,
            upd_btn=upd_btn,
            upd_tip=upd_tip,
        )
        self._apply_row_badges(mod.folder_name, row)
        return row

    def _apply_row_badges(self, folder: str, row: ModRowWidgets) -> None:
        """Apply any cached compat, issue, and update badges to a single ModRowWidgets."""
        compat = self._compat_by_folder.get(folder)
        if compat:
            if compat.is_broken:
                fg, tc = COLORS["danger"], ("#FFFFFF", "#FFFFFF")
            elif compat.is_warning:
                fg, tc = COLORS["warning_bg"], COLORS["warning_text"]
            else:
                fg, tc = COLORS["surface_alt"], COLORS["success_text"]
            row.compat_lbl.configure(text=compat.status, fg_color=fg, text_color=tc)
            row.compat_lbl.grid(row=0, column=3, rowspan=2, padx=(4, 4))
            tip_lines = [f"SMAPI Status: {compat.status}"]
            if compat.summary:
                tip_lines.append(compat.summary)
            if compat.unofficial_version:
                tip_lines.append(f"Unofficial 1.6 Update: v{compat.unofficial_version}")
            row.compat_tip.update_text("\n".join(tip_lines))
        else:
            row.compat_lbl.grid_remove()
            row.compat_tip.update_text("")

        mod_issues = self._issues_by_folder.get(folder)
        if mod_issues:
            row.warn_lbl.configure(text=f"⚠ {len(mod_issues)}")
            row.warn_lbl.grid(row=0, column=4, rowspan=2, padx=(4, 4))
            row.warn_tip.update_text("\n".join(i.message for i in mod_issues))
        else:
            row.warn_lbl.grid_remove()
            row.warn_tip.update_text("")

        res = self._updates_by_folder.get(folder)
        if res and res.has_update:
            row.upd_btn.configure(
                text=f"↑ v{res.latest_version}",
                state="normal",
                command=lambda r=res: self._trigger_update(r),
            )
            row.upd_btn.grid(row=0, column=5, rowspan=2, padx=(4, 4))
            row.upd_tip.update_text(f"Click to update to v{res.latest_version}\n{res.url}")
        else:
            row.upd_btn.grid_remove()
            row.upd_tip.update_text("")

    def set_mods(self, mods: list[ModInfo], enabled_mods: list[str], active_profile: str) -> None:
        self.cancel_pending_tasks()
        gen = self._render_gen

        self._mods = list(mods)
        self._active_profile_name = active_profile
        self._enabled_set = set(enabled_mods)
        self._selected_folders.clear()
        self._last_clicked_folder = None
        self._update_selected_button()

        for row in self._mod_rows.values():
            row.card.destroy()
        self._mod_rows.clear()
        self.empty_label.grid_remove()

        if not self._mods:
            self._apply_filter()
            return

        # For small-to-medium modpacks build synchronously; batch for large packs (> 60 mods)
        if len(self._mods) <= 60:
            for mod in self._mods:
                self._mod_rows[mod.folder_name] = self._build_mod_card(mod)
            self._apply_filter()
            self._load_icon_batch(self._mods, 0, gen)
        else:
            self._build_card_batch(self._mods, 0, gen, batch_size=25)

    def _build_card_batch(
        self, mods: list[ModInfo], start_idx: int, generation: int, batch_size: int = 25
    ) -> None:
        if generation != self._render_gen or not self.winfo_exists():
            return
        end_idx = min(start_idx + batch_size, len(mods))
        for mod in mods[start_idx:end_idx]:
            self._mod_rows[mod.folder_name] = self._build_mod_card(mod)

        self._apply_filter()
        if end_idx < len(mods):
            self._card_batch_after_id = self.after(
                10, lambda: self._build_card_batch(mods, end_idx, generation, batch_size)
            )
        else:
            self._card_batch_after_id = None
            self._load_icon_batch(mods, 0, generation)

    def _load_icon_batch(
        self, mods: list[ModInfo], start_idx: int, generation: int, batch_size: int = 12
    ) -> None:
        if generation != self._render_gen or not self.winfo_exists():
            return
        end_idx = min(start_idx + batch_size, len(mods))
        for mod in mods[start_idx:end_idx]:
            pil_icon = load_mod_icon(mod, self._icon_cache_dir, size=84)
            self.update_mod_icon(mod.folder_name, pil_icon)
        if end_idx < len(mods):
            self._icon_batch_after_id = self.after(
                10, lambda: self._load_icon_batch(mods, end_idx, generation, batch_size)
            )
        else:
            self._icon_batch_after_id = None

    def _on_card_click(self, folder_name: str, event: tk.Event[tk.Misc]) -> None:
        state = int(getattr(event, "state", 0))
        ctrl = bool(state & 0x0004)
        shift = bool(state & 0x0001)

        if (
            shift
            and self._last_clicked_folder
            and self._last_clicked_folder in self._visible_order
            and folder_name in self._visible_order
        ):
            a = self._visible_order.index(self._last_clicked_folder)
            b = self._visible_order.index(folder_name)
            lo, hi = (a, b) if a <= b else (b, a)
            range_set = set(self._visible_order[lo : hi + 1])
            if ctrl:
                self._selected_folders.update(range_set)
            else:
                self._selected_folders = range_set
        elif ctrl:
            if folder_name in self._selected_folders:
                self._selected_folders.discard(folder_name)
            else:
                self._selected_folders.add(folder_name)
            self._last_clicked_folder = folder_name
        else:
            if self._selected_folders == {folder_name}:
                self._selected_folders.clear()
                self._last_clicked_folder = None
            else:
                self._selected_folders = {folder_name}
                self._last_clicked_folder = folder_name

        self._refresh_card_selection_styles()
        self._update_selected_button()

    def _refresh_card_selection_styles(self) -> None:
        for folder, row in self._mod_rows.items():
            if not row.card.winfo_exists():
                continue
            is_sel = folder in self._selected_folders
            row.card.configure(
                border_color=COLORS["accent"] if is_sel else COLORS["border"],
                border_width=2 if is_sel else 1,
            )

    def _update_selected_button(self) -> None:
        count = len(self._selected_folders)
        if count > 0:
            self.selected_btn.configure(text=f"Selected ({count}) ▾")
            self.selected_btn.grid(row=0, column=6, padx=(6, 0))
        else:
            self.selected_btn.grid_remove()

    def _show_selected_menu(self) -> None:
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg = COLORS["surface"][1] if is_dark else COLORS["surface"][0]
        fg = COLORS["text_primary"][1] if is_dark else COLORS["text_primary"][0]
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=bg,
            fg=fg,
            activebackground=COLORS["accent"][0],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=1,
        )
        menu.add_command(label="Enable Selected", command=lambda: self._bulk_set_enabled(True))
        menu.add_command(label="Disable Selected", command=lambda: self._bulk_set_enabled(False))
        if self._on_bulk_uninstall is not None:
            menu.add_separator()
            menu.add_command(label="Uninstall Selected", command=self._bulk_uninstall)
        menu.add_separator()
        menu.add_command(label="Clear Selection", command=self._clear_selection)

        x = self.selected_btn.winfo_rootx()
        y = self.selected_btn.winfo_rooty() + self.selected_btn.winfo_height() + 2
        menu.tk_popup(x, y)

    def _bulk_set_enabled(self, enabled: bool) -> None:
        for folder in self._selected_folders:
            if enabled:
                self._enabled_set.add(folder)
            else:
                self._enabled_set.discard(folder)
            if folder in self._mod_rows:
                self._mod_rows[folder].var.set(enabled)
        self._emit_toggle()

    def _bulk_uninstall(self) -> None:
        if self._on_bulk_uninstall is None:
            return
        targets = [m for m in self._mods if m.folder_name in self._selected_folders]
        if targets:
            self._on_bulk_uninstall(targets)

    def _clear_selection(self) -> None:
        self._selected_folders.clear()
        self._last_clicked_folder = None
        self._refresh_card_selection_styles()
        self._update_selected_button()

    def update_mod_icon(self, folder_name: str, pil_image: Image.Image) -> None:
        """Update a mod card's thumbnail image after an async fetch."""
        if not self.winfo_exists():
            return
        row = self._mod_rows.get(folder_name)
        if row is None or not row.img_lbl.winfo_exists():
            return
        new_img = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=(42, 42))
        try:
            row.img_lbl.configure(image=new_img)
        except tk.TclError:
            return
        row.ctk_img = new_img

    def _show_details(self, mod: ModInfo) -> None:
        if self._on_show_details is not None:
            self._on_show_details(mod)

    def set_fixable_deps_count(self, count: int) -> None:
        if count > 0:
            self.fix_deps_btn.configure(text=f"Fix Deps ({count})")
            self.fix_deps_btn.grid(row=0, column=5, padx=(6, 0))
        else:
            self.fix_deps_btn.grid_remove()

    def set_updatable_count(self, count: int) -> None:
        if count > 0:
            self.update_all_btn.configure(text=f"Update All ({count})", state="normal")
            self.update_all_btn.grid(row=0, column=4, padx=(6, 0))
        else:
            self.update_all_btn.grid_remove()

    def sync_enabled(self, enabled_mods: list[str]) -> None:
        self._enabled_set = set(enabled_mods)
        for folder, row in self._mod_rows.items():
            row.var.set(folder in self._enabled_set)
        self._update_count()

    def set_compat(self, compat_map: dict[str, SmapiCompatInfo]) -> None:
        self._compat_by_folder = dict(compat_map)
        for folder, row in self._mod_rows.items():
            self._apply_row_badges(folder, row)

    def set_issues(self, issues: dict[str, list[ModIssue]]) -> None:
        self._issues_by_folder = dict(issues)
        self._issue_folders = set(issues.keys())
        for folder, row in self._mod_rows.items():
            self._apply_row_badges(folder, row)
        if self._status_filter == "issues" or self._sort_mode == "Issues First":
            self._apply_filter()

    def set_updates(self, results: list[UpdateResult]) -> None:
        self._updates_by_folder = {r.folder_name: r for r in results}
        self._update_folders = {r.folder_name for r in results if r.has_update}
        for folder, row in self._mod_rows.items():
            self._apply_row_badges(folder, row)
        if self._status_filter == "updates" or self._sort_mode == "Updates First":
            self._apply_filter()

    def _on_filter_chip_changed(self, label: str) -> None:
        mapping = {
            "All": "all",
            "Enabled": "enabled",
            "Disabled": "disabled",
            "Issues ⚠": "issues",
            "Updates ↑": "updates",
        }
        self._status_filter = mapping.get(label, "all")
        self._apply_filter()

    def _on_sort_changed(self, mode: str) -> None:
        self._sort_mode = mode
        self._apply_filter()

    def _trigger_update(self, result: UpdateResult) -> None:
        if self._on_update_mod is not None:
            self._on_update_mod(result)

    def _schedule_filter(self, *_args: object) -> None:
        if self._search_after_id is not None:
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(150, self._apply_filter)

    def _sorted_mods(self) -> list[ModInfo]:
        if self._sort_mode == "Enabled First":
            return sorted(
                self._mods,
                key=lambda m: (0 if m.folder_name in self._enabled_set else 1, m.name.lower()),
            )
        if self._sort_mode == "Author (A–Z)":
            return sorted(
                self._mods,
                key=lambda m: (m.author.lower() if m.author else "zzzz", m.name.lower()),
            )
        if self._sort_mode == "Issues First":
            return sorted(
                self._mods,
                key=lambda m: (
                    0 if (m.folder_name in self._issue_folders or m.error) else 1,
                    m.name.lower(),
                ),
            )
        if self._sort_mode == "Updates First":
            return sorted(
                self._mods,
                key=lambda m: (0 if m.folder_name in self._update_folders else 1, m.name.lower()),
            )
        return sorted(self._mods, key=lambda m: m.name.lower())

    def _matches_query(self, mod: ModInfo, query: str) -> bool:
        is_enabled = mod.folder_name in self._enabled_set
        if self._status_filter == "enabled" and not is_enabled:
            return False
        if self._status_filter == "disabled" and is_enabled:
            return False
        if self._status_filter == "issues":
            if mod.folder_name not in self._issue_folders and not mod.error:
                return False
        elif self._status_filter == "updates":
            if mod.folder_name not in self._update_folders:
                return False

        if not query:
            return True
        return (
            query in mod.name.lower()
            or query in mod.folder_name.lower()
            or query in mod.author.lower()
            or query in mod.unique_id.lower()
        )

    def _apply_filter(self) -> None:
        self._search_after_id = None
        query = self.search_var.get().strip().lower()
        visible_idx = 0
        visible_order: list[str] = []

        for mod in self._sorted_mods():
            row = self._mod_rows.get(mod.folder_name)
            if row is None:
                continue
            if self._matches_query(mod, query):
                row.card.grid(row=visible_idx, column=0, sticky="ew", padx=6, pady=3)
                visible_order.append(mod.folder_name)
                visible_idx += 1
            else:
                row.card.grid_remove()

        self._visible_order = visible_order

        if visible_idx == 0:
            msg = (
                "No mods match your filter."
                if self._mods
                else (
                    f"No mods found in SVMM_Data/modpacks/{self._active_profile_name}.\n"
                    "Drag & drop .zip / .7z / .rar files here, or use + Install above."
                )
            )
            self.empty_label.configure(text=msg)
            self.empty_label.grid(row=0, column=0, padx=SPACING["md"], pady=36)
        else:
            self.empty_label.grid_remove()

        self._update_count()

    def _update_count(self) -> None:
        total = len(self._mods)
        known_folders = {m.folder_name for m in self._mods}
        enabled = sum(1 for folder in self._enabled_set if folder in known_folders)
        self.count_label.configure(text=f"{enabled} / {total} enabled")

    def _on_switch_toggled(self, folder_name: str, var: ctk.BooleanVar) -> None:
        if var.get():
            self._enabled_set.add(folder_name)
        else:
            self._enabled_set.discard(folder_name)
        self._emit_toggle()

    def _emit_toggle(self) -> None:
        self._update_count()
        ordered_enabled = [m.folder_name for m in self._mods if m.folder_name in self._enabled_set]
        self._on_toggle(ordered_enabled)
        if self._status_filter in ("enabled", "disabled") or self._sort_mode == "Enabled First":
            self._apply_filter()

    def select_all(self) -> None:
        query = self.search_var.get().strip().lower()
        for mod in self._mods:
            if self._matches_query(mod, query):
                self._enabled_set.add(mod.folder_name)
                if mod.folder_name in self._mod_rows:
                    self._mod_rows[mod.folder_name].var.set(True)
        self._emit_toggle()

    def deselect_all(self) -> None:
        query = self.search_var.get().strip().lower()
        for mod in self._mods:
            if self._matches_query(mod, query):
                self._enabled_set.discard(mod.folder_name)
                if mod.folder_name in self._mod_rows:
                    self._mod_rows[mod.folder_name].var.set(False)
        self._emit_toggle()
