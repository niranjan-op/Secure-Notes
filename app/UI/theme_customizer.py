"""Interactive theme color palette customizer with starter presets and live preview."""

from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser
from typing import Callable

import customtkinter as ctk

import app.core.config as cf
from .components import Dialog, primary_button, secondary_button, text_entry
from .styles import (
    CURATED_COLOR_PALETTES,
    CUSTOM_PALETTE_ROLES,
    DEFAULT_CUSTOM_DARK_SEED,
    DEFAULT_CUSTOM_LIGHT_SEED,
    MONO_FAMILY,
    Colors,
    Fonts,
    Metrics,
    apply_color_theme,
    current_color_theme,
    derive_mode_palette,
    derive_opposite_mode_seed,
    get_custom_palette_seeds,
    normalize_hex,
    resolve,
    set_custom_palette_seeds,
)


def _load_saved_palettes() -> list[dict[str, object]]:
    raw = cf.get_json_preference("saved_color_palettes", [])
    if not isinstance(raw, list):
        return []
    cleaned: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        light = item.get("light")
        dark = item.get("dark")
        if name and isinstance(light, dict) and isinstance(dark, dict):
            cleaned.append({"name": name, "light": dict(light), "dark": dict(dark)})
    return cleaned


class ThemeCustomizerDialog(Dialog):
    """Modal dialog for creating, previewing, and saving custom color palettes."""

    def __init__(
        self,
        owner: tk.Misc,
        on_apply: Callable[[], None],
        on_revert: Callable[[], None] | None = None,
    ):
        super().__init__(owner, "Customize Theme Palette", width=480)
        self._on_apply = on_apply
        self._on_revert = on_revert

        self._prev_theme = current_color_theme()
        self._prev_light, self._prev_dark = get_custom_palette_seeds()
        self._light_seed, self._dark_seed = get_custom_palette_seeds()
        self._applied = False

        self._editing_mode = "dark" if ctk.get_appearance_mode() == "Dark" else "light"
        self._selected_preset: str | None = None
        self._saved_palettes: list[dict[str, object]] = _load_saved_palettes()
        self._role_controls: dict[str, tuple[tk.Canvas, ctk.CTkEntry]] = {}
        self._updating_entries = False

        self._build_ui()
        self._refresh_all_controls()

    # ------------------------------------------------------------------ UI setup
    def _build_ui(self) -> None:
        self.heading(
            "Customize Theme Palette",
            "Pick a starter palette or tune colors for Light and Dark modes.",
        )

        # Keep dialog usable on compact laptop screens (e.g. 1366x768)
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        screen_h = self.winfo_screenheight() / max(scaling, 0.5)
        if screen_h < 800:
            content = ctk.CTkScrollableFrame(
                self.body,
                fg_color="transparent",
                corner_radius=0,
                height=min(430, int(screen_h * 0.56)),
                scrollbar_button_color=Colors.border,
                scrollbar_button_hover_color=Colors.text_faint,
            )
            content.pack(fill="both", expand=True, pady=(8, 0))
        else:
            content = ctk.CTkFrame(self.body, fg_color="transparent")
            content.pack(fill="both", expand=True, pady=(8, 0))

        # 1. Starter & Saved Palettes
        ctk.CTkLabel(
            content,
            text="PALETTES",
            font=Fonts.section,
            text_color=Colors.text_faint,
            anchor="w",
        ).pack(fill="x", pady=(4, 4))

        self._presets_container = ctk.CTkFrame(content, fg_color="transparent")
        self._presets_container.pack(fill="x")
        self._rebuild_preset_chips()

        # 2. Mode toggle + Auto-match
        mode_row = ctk.CTkFrame(content, fg_color="transparent")
        mode_row.pack(fill="x", pady=(12, 6))
        mode_row.grid_columnconfigure(0, weight=1)

        self._mode_seg = ctk.CTkSegmentedButton(
            mode_row,
            values=["Dark palette", "Light palette"],
            command=self._on_mode_switch,
            height=30,
            corner_radius=Metrics.radius,
            font=Fonts.small_bold,
            fg_color=Colors.sidebar,
            selected_color=Colors.selected,
            selected_hover_color=Colors.active,
            unselected_color=Colors.sidebar,
            unselected_hover_color=Colors.hover,
            text_color=Colors.text,
        )
        self._mode_seg.set("Dark palette" if self._editing_mode == "dark" else "Light palette")
        self._mode_seg.grid(row=0, column=0, sticky="w")

        secondary_button(
            mode_row,
            "Auto-match other mode",
            self._auto_match_other_mode,
            height=28,
            width=162,
        ).grid(row=0, column=1, sticky="e", padx=(8, 0))

        # 3. 6-Color Editor Grid (2 columns x 3 rows)
        grid = ctk.CTkFrame(content, fg_color="transparent")
        grid.pack(fill="x", pady=(4, 6))
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)

        for idx, (role, label) in enumerate(CUSTOM_PALETTE_ROLES):
            r, c = divmod(idx, 2)
            cell = ctk.CTkFrame(
                grid,
                fg_color=Colors.sidebar,
                border_width=1,
                border_color=Colors.border,
                corner_radius=Metrics.radius,
            )
            cell.grid(
                row=r,
                column=c,
                sticky="ew",
                padx=(0 if c == 0 else 5, 5 if c == 0 else 0),
                pady=3,
            )
            cell.grid_columnconfigure(1, weight=1)

            swatch = tk.Canvas(
                cell,
                width=24,
                height=24,
                highlightthickness=1,
                highlightbackground=resolve(Colors.border),
                bd=0,
                cursor="hand2",
            )
            swatch.grid(row=0, column=0, padx=(8, 8), pady=6)
            swatch.bind("<Button-1>", lambda _e, role_key=role, lbl=label: self._pick_color(role_key, lbl))

            ctk.CTkLabel(
                cell,
                text=label,
                font=Fonts.small_bold,
                text_color=Colors.text,
                anchor="w",
            ).grid(row=0, column=1, sticky="w")

            entry = ctk.CTkEntry(
                cell,
                width=86,
                height=26,
                corner_radius=Metrics.radius - 2,
                border_width=1,
                border_color=Colors.border,
                fg_color=Colors.input_bg,
                text_color=Colors.text,
                font=(MONO_FAMILY, 11),
            )
            entry.grid(row=0, column=2, padx=(4, 6), pady=6)
            entry.bind("<KeyRelease>", lambda _e, role_key=role: self._on_hex_typed(role_key))
            entry.bind("<FocusOut>", lambda _e, role_key=role: self._on_hex_focus_out(role_key))

            self._role_controls[role] = (swatch, entry)

        # 4. Mini Live Preview Card
        ctk.CTkLabel(
            content,
            text="PREVIEW",
            font=Fonts.section,
            text_color=Colors.text_faint,
            anchor="w",
        ).pack(fill="x", pady=(8, 4))

        self._preview_outer = tk.Frame(content, bd=0, highlightthickness=1)
        self._preview_outer.pack(fill="x")
        self._preview_outer.grid_columnconfigure(1, weight=1)

        self._prev_sidebar = tk.Frame(self._preview_outer, width=118, padx=8, pady=8)
        self._prev_sidebar.grid(row=0, column=0, sticky="ns")
        self._prev_sidebar.grid_propagate(False)
        self._prev_side_title = tk.Label(self._prev_sidebar, text="Vault", font=Fonts.small_bold, anchor="w")
        self._prev_side_title.pack(fill="x", pady=(0, 4))
        self._prev_side_sel = tk.Label(
            self._prev_sidebar, text="  Active Note", font=Fonts.small, anchor="w", padx=4, pady=2
        )
        self._prev_side_sel.pack(fill="x", pady=1)
        self._prev_side_item = tk.Label(
            self._prev_sidebar, text="  Ideas.md", font=Fonts.small, anchor="w", padx=4, pady=2
        )
        self._prev_side_item.pack(fill="x", pady=1)

        self._prev_divider = tk.Frame(self._preview_outer, width=1)
        self._prev_divider.grid(row=0, column=0, sticky="nse")

        self._prev_main = tk.Frame(self._preview_outer, padx=12, pady=8)
        self._prev_main.grid(row=0, column=1, sticky="nsew")
        self._prev_main_heading = tk.Label(self._prev_main, text="Project Plan", font=Fonts.body_bold, anchor="w")
        self._prev_main_heading.pack(fill="x")
        body_row = tk.Frame(self._prev_main)
        body_row.pack(fill="x", pady=(2, 6))
        self._prev_body_row = body_row
        self._prev_body_text = tk.Label(body_row, text="Encrypted notes with", font=Fonts.small, anchor="w")
        self._prev_body_text.pack(side="left")
        self._prev_code_pill = tk.Label(body_row, text=" `markdown` ", font=(MONO_FAMILY, 10), padx=3)
        self._prev_code_pill.pack(side="left", padx=(4, 0))
        self._prev_btn = tk.Label(
            self._prev_main, text="Primary Action", font=Fonts.small_bold, padx=10, pady=3
        )
        self._prev_btn.pack(anchor="w")

        # 5. Save Named Palette Row
        save_row = ctk.CTkFrame(content, fg_color="transparent")
        save_row.pack(fill="x", pady=(10, 0))
        save_row.grid_columnconfigure(0, weight=1)

        self.save_name_entry = text_entry(save_row, "Save palette as…", height=30)
        self.save_name_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.save_name_entry.bind("<Return>", lambda _e: self._on_save_named_click())

        self.save_palette_btn = secondary_button(
            save_row,
            "Save",
            self._on_save_named_click,
            width=72,
            height=30,
        )
        self.save_palette_btn.grid(row=0, column=1)

        self._save_status = ctk.CTkLabel(
            content,
            text="",
            font=Fonts.small,
            text_color=Colors.text_faint,
            anchor="w",
            height=16,
        )
        self._save_status.pack(fill="x", pady=(3, 0))

        # 6. Action Footer
        row = self.actions()
        secondary_button(row, "Reset", self._on_reset_click, width=76).pack(side="left")
        primary_button(row, "Apply Theme", self.apply_and_close, width=116).pack(side="right")
        secondary_button(row, "Cancel", self.cancel_and_close, width=82).pack(side="right", padx=(0, 8))

    def _rebuild_preset_chips(self) -> None:
        for child in self._presets_container.winfo_children():
            child.destroy()

        all_items: list[tuple[str, bool]] = [(str(p["name"]), False) for p in CURATED_COLOR_PALETTES]
        for saved in self._saved_palettes:
            all_items.append((str(saved["name"]), True))

        cols = 2
        for col in range(cols):
            self._presets_container.grid_columnconfigure(col, weight=1)

        is_dark = self._editing_mode == "dark"
        mode_key = "dark" if is_dark else "light"

        for idx, (name, is_saved) in enumerate(all_items):
            r, c = divmod(idx, cols)
            seed = self._find_preset_seed(name, mode_key)
            selected = self._selected_preset == name
            chip = ctk.CTkFrame(
                self._presets_container,
                height=28,
                corner_radius=Metrics.radius,
                fg_color=Colors.selected if selected else Colors.sidebar,
                border_width=1,
                border_color=Colors.primary if selected else Colors.border,
                cursor="hand2",
            )
            chip.grid(
                row=r,
                column=c,
                sticky="ew",
                padx=(0 if c == 0 else 4, 4 if c == 0 else 0),
                pady=2,
            )
            chip.grid_propagate(False)

            dots = tk.Canvas(
                chip,
                width=42,
                height=14,
                bg=resolve(Colors.selected if selected else Colors.sidebar),
                highlightthickness=0,
                bd=0,
                cursor="hand2",
            )
            dots.pack(side="left", padx=(8, 6), pady=6)
            for d_idx, role_key in enumerate(("bg", "sidebar", "primary", "code")):
                cx = 6 + d_idx * 10
                dots.create_oval(
                    cx - 4,
                    3,
                    cx + 4,
                    11,
                    fill=seed.get(role_key, "#888888"),
                    outline=resolve(Colors.border),
                    width=1,
                )

            lbl = ctk.CTkLabel(
                chip,
                text=name,
                font=Fonts.small_bold if selected else Fonts.small,
                text_color=Colors.text,
                anchor="w",
            )
            lbl.pack(side="left", fill="x", expand=True, padx=(0, 4))

            for widget in (chip, dots, lbl):
                widget.bind("<Button-1>", lambda _e, n=name: self.apply_preset(n))

            if is_saved:
                del_btn = ctk.CTkButton(
                    chip,
                    text="×",
                    width=20,
                    height=20,
                    corner_radius=Metrics.radius - 2,
                    fg_color="transparent",
                    hover_color=Colors.hover,
                    text_color=Colors.text_faint,
                    font=Fonts.small_bold,
                    command=lambda n=name: self.delete_saved_palette(n),
                )
                del_btn.pack(side="right", padx=(0, 4))

    # ------------------------------------------------------------------ state & preview
    def _find_preset_seed(self, name: str, mode_key: str) -> dict[str, str]:
        for preset in CURATED_COLOR_PALETTES:
            if preset["name"] == name:
                return dict(preset[mode_key])  # type: ignore[arg-type]
        for saved in self._saved_palettes:
            if saved["name"] == name:
                return dict(saved[mode_key])  # type: ignore[arg-type]
        return dict(DEFAULT_CUSTOM_DARK_SEED if mode_key == "dark" else DEFAULT_CUSTOM_LIGHT_SEED)

    def _active_seed(self) -> dict[str, str]:
        return self._dark_seed if self._editing_mode == "dark" else self._light_seed

    def _apply_live_preview(self) -> None:
        set_custom_palette_seeds(self._light_seed, self._dark_seed, apply=True)
        self._on_apply()
        self._refresh_mini_preview()

    def _refresh_mini_preview(self) -> None:
        is_dark = self._editing_mode == "dark"
        tokens = derive_mode_palette(self._active_seed(), is_dark=is_dark)
        self._preview_outer.configure(bg=tokens["bg"], highlightbackground=tokens["border"])
        self._prev_sidebar.configure(bg=tokens["sidebar"])
        self._prev_side_title.configure(bg=tokens["sidebar"], fg=tokens["text"])
        self._prev_side_sel.configure(bg=tokens["selected"], fg=tokens["text"])
        self._prev_side_item.configure(bg=tokens["sidebar"], fg=tokens["text_sub"])
        self._prev_divider.configure(bg=tokens["border"])
        self._prev_main.configure(bg=tokens["bg"])
        self._prev_main_heading.configure(bg=tokens["bg"], fg=tokens["text"])
        self._prev_body_row.configure(bg=tokens["bg"])
        self._prev_body_text.configure(bg=tokens["bg"], fg=tokens["text_sub"])
        self._prev_code_pill.configure(bg=tokens["code_bg"], fg=tokens["code"])
        self._prev_btn.configure(bg=tokens["primary"], fg=tokens["on_primary"])

    def _refresh_all_controls(self) -> None:
        seed = self._active_seed()
        self._updating_entries = True
        try:
            for role, (swatch, entry) in self._role_controls.items():
                hex_val = seed[role]
                swatch.configure(bg=hex_val, highlightbackground=resolve(Colors.border))
                entry.delete(0, "end")
                entry.insert(0, hex_val)
                entry.configure(border_color=Colors.border)
        finally:
            self._updating_entries = False
        self._rebuild_preset_chips()
        self._refresh_mini_preview()

    # ------------------------------------------------------------------ actions
    def _on_mode_switch(self, label: str) -> None:
        self._editing_mode = "dark" if label.startswith("Dark") else "light"
        self._refresh_all_controls()

    def _auto_match_other_mode(self) -> None:
        if self._editing_mode == "dark":
            self._light_seed = derive_opposite_mode_seed(self._dark_seed, target_is_dark=False)
        else:
            self._dark_seed = derive_opposite_mode_seed(self._light_seed, target_is_dark=True)
        self._selected_preset = None
        self._apply_live_preview()
        self._refresh_all_controls()
        other = "Light" if self._editing_mode == "dark" else "Dark"
        self._save_status.configure(text=f"Matched {other} palette automatically.", text_color=Colors.text_sub)

    def _pick_color(self, role: str, label: str) -> None:
        seed = self._active_seed()
        initial = seed[role]
        _rgb, chosen = colorchooser.askcolor(
            color=initial,
            parent=self,
            title=f"Choose {label} color",
        )
        if chosen:
            self.set_role_color(role, chosen)

    def _on_hex_typed(self, role: str) -> None:
        if self._updating_entries:
            return
        _swatch, entry = self._role_controls[role]
        norm = normalize_hex(entry.get())
        if norm is None:
            entry.configure(border_color=Colors.error)
            return
        entry.configure(border_color=Colors.border)
        self._active_seed()[role] = norm
        _swatch.configure(bg=norm)
        self._selected_preset = None
        self._apply_live_preview()

    def _on_hex_focus_out(self, role: str) -> None:
        swatch, entry = self._role_controls[role]
        current = self._active_seed()[role]
        norm = normalize_hex(entry.get())
        self._updating_entries = True
        try:
            entry.delete(0, "end")
            entry.insert(0, norm or current)
            entry.configure(border_color=Colors.border)
            swatch.configure(bg=norm or current)
        finally:
            self._updating_entries = False

    def set_role_color(self, role: str, hex_value: str, mode: str | None = None) -> bool:
        """Programmatically set a palette role colour and refresh live preview."""
        norm = normalize_hex(hex_value)
        if norm is None:
            return False
        target_mode = (mode or self._editing_mode).lower()
        seed = self._dark_seed if target_mode == "dark" else self._light_seed
        if role not in seed:
            return False
        seed[role] = norm
        self._selected_preset = None
        self._apply_live_preview()
        if target_mode == self._editing_mode:
            self._refresh_all_controls()
        return True

    def apply_preset(self, name: str) -> bool:
        """Load a curated or saved palette by name and preview it live."""
        for preset in CURATED_COLOR_PALETTES:
            if str(preset["name"]).casefold() == name.casefold():
                self._light_seed = dict(preset["light"])  # type: ignore[arg-type]
                self._dark_seed = dict(preset["dark"])  # type: ignore[arg-type]
                self._selected_preset = str(preset["name"])
                self._apply_live_preview()
                self._refresh_all_controls()
                return True
        for saved in self._saved_palettes:
            if str(saved["name"]).casefold() == name.casefold():
                self._light_seed = dict(saved["light"])  # type: ignore[arg-type]
                self._dark_seed = dict(saved["dark"])  # type: ignore[arg-type]
                self._selected_preset = str(saved["name"])
                self._apply_live_preview()
                self._refresh_all_controls()
                return True
        return False

    def _on_save_named_click(self) -> None:
        name = self.save_name_entry.get().strip()
        if not name:
            self._save_status.configure(text="Enter a palette name first.", text_color=Colors.error)
            return
        if self.save_named_palette(name):
            self.save_name_entry.delete(0, "end")
            self._save_status.configure(text=f"Saved palette “{name}”.", text_color=Colors.success)

    def save_named_palette(self, name: str) -> bool:
        """Persist the current Light/Dark seeds as a reusable named palette."""
        clean_name = (name or "").strip()
        if not clean_name:
            return False
        entry = {
            "name": clean_name,
            "light": dict(self._light_seed),
            "dark": dict(self._dark_seed),
        }
        updated = [p for p in self._saved_palettes if str(p["name"]).casefold() != clean_name.casefold()]
        updated.append(entry)
        self._saved_palettes = updated
        cf.set_json_preference("saved_color_palettes", self._saved_palettes)
        self._selected_preset = clean_name
        self._rebuild_preset_chips()
        return True

    def delete_saved_palette(self, name: str) -> bool:
        """Delete a user-saved named palette from config."""
        before = len(self._saved_palettes)
        self._saved_palettes = [p for p in self._saved_palettes if str(p["name"]).casefold() != name.casefold()]
        if len(self._saved_palettes) == before:
            return False
        cf.set_json_preference("saved_color_palettes", self._saved_palettes)
        if self._selected_preset == name:
            self._selected_preset = None
        self._rebuild_preset_chips()
        return True

    def _on_reset_click(self) -> None:
        self._light_seed = dict(DEFAULT_CUSTOM_LIGHT_SEED)
        self._dark_seed = dict(DEFAULT_CUSTOM_DARK_SEED)
        self._selected_preset = None
        self._apply_live_preview()
        self._refresh_all_controls()
        self._save_status.configure(text="Reset to default custom palette.", text_color=Colors.text_sub)

    def apply_and_close(self) -> None:
        """Persist the custom palette and apply the ``custom`` theme."""
        self._applied = True
        set_custom_palette_seeds(self._light_seed, self._dark_seed, apply=True)
        cf.set_json_preference(
            "custom_theme_palette",
            {"light": dict(self._light_seed), "dark": dict(self._dark_seed)},
        )
        cf.set_preference("color_theme", "custom")
        self._on_apply()
        self.close()

    def cancel_and_close(self) -> None:
        self._applied = False
        self.close()

    def close(self) -> None:
        if not self._applied:
            set_custom_palette_seeds(self._prev_light, self._prev_dark, apply=False)
            apply_color_theme(self._prev_theme)
            if self._on_revert is not None:
                self._on_revert()
        super().close()
