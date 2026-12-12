"""UI dialogs and sealed-note overlay for Secure Notes Time Capsules."""

from __future__ import annotations

from datetime import datetime
import tkinter as tk
from typing import Callable

import customtkinter as ctk

from app.core.time_capsule import (
    CAPSULE_PROMPTS,
    TimeCapsuleMetadata,
    capsule_progress,
    format_countdown,
    preset_unlock_dates,
)
from .brand import icon_image
from .components import Dialog, confirm, field_label, primary_button, secondary_button, text_entry
from .styles import Colors, Fonts, Metrics


class SealCapsuleDialog(Dialog):
    """Modal dialog for sealing the active note as a Time Capsule until a chosen date/time."""

    def __init__(
        self,
        owner: tk.Misc,
        note_title: str,
        on_seal: Callable[[datetime, str], None],
    ):
        super().__init__(owner, "Seal Time Capsule", width=440)
        self.on_seal = on_seal
        self._presets = preset_unlock_dates()

        display_title = (note_title or "Untitled").strip()
        self.heading(
            "Seal Time Capsule",
            f"Lock “{display_title}” until a future date. Its text is encrypted inside the note "
            "and hidden from search until the countdown ends.",
        )

        field_label(self.body, "Quick presets").pack(fill="x", pady=(14, 6))
        preset_row = ctk.CTkFrame(self.body, fg_color="transparent")
        preset_row.pack(fill="x")
        for idx, (label, dt) in enumerate(self._presets):
            btn = ctk.CTkButton(
                preset_row,
                text=label,
                height=28,
                width=74,
                corner_radius=Metrics.radius - 1,
                fg_color=Colors.sidebar,
                hover_color=Colors.hover,
                border_width=1,
                border_color=Colors.border,
                text_color=Colors.text,
                font=Fonts.small,
                command=lambda target=dt: self._apply_preset(target),
            )
            btn.pack(side="left", padx=(0 if idx == 0 else 5, 0))

        # Date & Time row
        dt_row = ctk.CTkFrame(self.body, fg_color="transparent")
        dt_row.pack(fill="x", pady=(14, 0))
        dt_row.grid_columnconfigure(0, weight=3)
        dt_row.grid_columnconfigure(1, weight=2)

        field_label(dt_row, "Unlock date (YYYY-MM-DD)").grid(row=0, column=0, sticky="w", pady=(0, 4))
        field_label(dt_row, "Time (HH:MM)").grid(row=0, column=1, sticky="w", padx=(10, 0), pady=(0, 4))

        self.date_entry = text_entry(dt_row, "YYYY-MM-DD")
        self.date_entry.grid(row=1, column=0, sticky="ew")
        self.time_entry = text_entry(dt_row, "09:00")
        self.time_entry.grid(row=1, column=1, sticky="ew", padx=(10, 0))

        self.preview_label = ctk.CTkLabel(
            self.body, text="", font=Fonts.small, text_color=Colors.text_sub, anchor="w"
        )
        self.preview_label.pack(fill="x", pady=(6, 0))

        field_label(self.body, "Teaser hint (optional, shown while sealed)").pack(fill="x", pady=(12, 4))
        self.hint_entry = text_entry(self.body, "e.g. Open after shipping v2.0!")
        self.hint_entry.pack(fill="x")

        self.error_label = ctk.CTkLabel(
            self.body, text="", font=Fonts.small, text_color=Colors.error, anchor="w"
        )
        self.error_label.pack(fill="x", pady=(8, 0))

        row = self.actions()
        self.seal_btn = primary_button(row, "Seal Time Capsule", self._submit, width=148)
        self.seal_btn.pack(side="right")
        secondary_button(row, "Cancel", self.close, width=86).pack(side="right", padx=(0, 8))

        for entry in (self.date_entry, self.time_entry, self.hint_entry):
            entry.bind("<KeyRelease>", lambda _e: self._refresh_preview())
            entry.bind("<Return>", lambda _e: self._submit())

        # Default to "1 Month" preset
        self._apply_preset(self._presets[1][1])

    def _apply_preset(self, target: datetime) -> None:
        self.date_entry.delete(0, "end")
        self.date_entry.insert(0, target.strftime("%Y-%m-%d"))
        self.time_entry.delete(0, "end")
        self.time_entry.insert(0, target.strftime("%H:%M"))
        self._refresh_preview()

    def parse_selected_datetime(self) -> tuple[datetime | None, str]:
        raw_date = self.date_entry.get().strip()
        raw_time = self.time_entry.get().strip() or "09:00"
        try:
            parsed = datetime.strptime(f"{raw_date} {raw_time}", "%Y-%m-%d %H:%M")
        except ValueError:
            return None, "Use YYYY-MM-DD for date and HH:MM (24-hour) for time."
        if parsed <= datetime.now():
            return None, "Choose a date and time in the future."
        return parsed, ""

    def _refresh_preview(self) -> None:
        parsed, err = self.parse_selected_datetime()
        if parsed is None:
            self.preview_label.configure(text="")
            self.error_label.configure(text=err)
            self.seal_btn.configure(state="disabled")
            return
        countdown, _ = format_countdown(parsed)
        friendly = parsed.strftime("%a, %b %d, %Y at %H:%M")
        self.preview_label.configure(text=f"Unlocks {friendly}  ({countdown} from now)")
        self.error_label.configure(text="")
        self.seal_btn.configure(state="normal")

    def _submit(self) -> None:
        parsed, err = self.parse_selected_datetime()
        if parsed is None:
            self.error_label.configure(text=err)
            return
        hint = self.hint_entry.get().strip()
        self.close()
        self.on_seal(parsed, hint)


class NewCapsuleDialog(Dialog):
    """Modal dialog for creating a new Time Capsule note from a starter prompt."""

    def __init__(
        self,
        owner: tk.Misc,
        on_create: Callable[[str, str], None],
    ):
        super().__init__(owner, "New Time Capsule", width=430)
        self.on_create = on_create
        self.selected_prompt = CAPSULE_PROMPTS[0][0]
        self._prompt_buttons: dict[str, ctk.CTkButton] = {}

        self.heading(
            "New Time Capsule",
            "Pick a starter prompt, write your message to your future self, then click the hourglass button to seal it.",
        )

        field_label(self.body, "Capsule title").pack(fill="x", pady=(14, 4))
        self.title_entry = text_entry(self.body, "e.g. Letter to 2027 Me")
        self.title_entry.pack(fill="x")
        self.title_entry.insert(0, "Letter to Future Me")

        field_label(self.body, "Starter prompt").pack(fill="x", pady=(14, 6))
        for name, subtitle, _body in CAPSULE_PROMPTS:
            btn = ctk.CTkButton(
                self.body,
                text=f"{name}\n{subtitle}",
                anchor="w",
                height=46,
                corner_radius=Metrics.radius,
                fg_color=Colors.sidebar,
                hover_color=Colors.hover,
                border_width=1,
                border_color=Colors.border,
                text_color=Colors.text,
                font=Fonts.small,
                command=lambda n=name: self._select_prompt(n),
            )
            btn.pack(fill="x", pady=3)
            self._prompt_buttons[name] = btn

        self._select_prompt(CAPSULE_PROMPTS[0][0], update_title=False)

        row = self.actions()
        self.create_btn = primary_button(row, "Start Writing", self._submit, width=124)
        self.create_btn.pack(side="right")
        secondary_button(row, "Cancel", self.close, width=86).pack(side="right", padx=(0, 8))

        self.title_entry.bind("<Return>", lambda _e: self._submit())

    def _select_prompt(self, name: str, update_title: bool = True) -> None:
        prev = self.selected_prompt
        self.selected_prompt = name
        for pname, btn in self._prompt_buttons.items():
            active = pname == name
            btn.configure(
                fg_color=Colors.selected if active else Colors.sidebar,
                border_color=Colors.primary if active else Colors.border,
            )
        if update_title:
            cur_title = self.title_entry.get().strip()
            if not cur_title or cur_title == prev or cur_title == "Untitled Time Capsule":
                self.title_entry.delete(0, "end")
                self.title_entry.insert(0, "Untitled Time Capsule" if name == "Blank Capsule" else name)

    def _submit(self) -> None:
        title = self.title_entry.get().strip() or "Time Capsule"
        body = next((b for n, _s, b in CAPSULE_PROMPTS if n == self.selected_prompt), "")
        self.close()
        self.on_create(title, body)


class TimeCapsuleOverlay(ctk.CTkFrame):
    """Centered sealed-capsule view shown over the editor while a Time Capsule is locked."""

    def __init__(
        self,
        parent: tk.Misc,
        on_open_capsule: Callable[[bool], None],
    ):
        super().__init__(parent, fg_color=Colors.bg, corner_radius=0)
        self.on_open_capsule = on_open_capsule
        self._meta: TimeCapsuleMetadata | None = None
        self._title: str = ""
        self._tick_job: str | None = None
        self._visible: bool = False

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.card = ctk.CTkFrame(
            self,
            fg_color=Colors.card,
            border_width=1,
            border_color=Colors.border,
            corner_radius=Metrics.radius_lg,
            width=460,
        )
        self.card.grid(row=0, column=0, padx=28, pady=28)

        inner = ctk.CTkFrame(self.card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=32, pady=28)

        self.icon_label = ctk.CTkLabel(inner, text="", image=icon_image("capsule", 38, "primary"))
        self.icon_label.pack(pady=(0, 12))

        self.badge_label = ctk.CTkLabel(
            inner,
            text="TIME CAPSULE · SEALED",
            font=Fonts.section,
            text_color=Colors.text_faint,
        )
        self.badge_label.pack()

        self.title_label = ctk.CTkLabel(
            inner,
            text="",
            font=Fonts.header,
            text_color=Colors.text,
            wraplength=390,
            justify="center",
        )
        self.title_label.pack(pady=(6, 4))

        self.hint_label = ctk.CTkLabel(
            inner,
            text="",
            font=Fonts.body,
            text_color=Colors.text_sub,
            wraplength=390,
            justify="center",
        )
        self.hint_label.pack(pady=(0, 14))

        self.countdown_label = ctk.CTkLabel(
            inner,
            text="",
            font=Fonts.display,
            text_color=Colors.primary,
        )
        self.countdown_label.pack(pady=(4, 12))

        self.progress = ctk.CTkProgressBar(
            inner,
            width=360,
            height=8,
            corner_radius=4,
            fg_color=Colors.sidebar,
            progress_color=Colors.primary,
        )
        self.progress.pack(pady=(0, 8))

        self.dates_label = ctk.CTkLabel(
            inner,
            text="",
            font=Fonts.small,
            text_color=Colors.text_faint,
        )
        self.dates_label.pack(pady=(0, 20))

        self.open_btn = primary_button(
            inner,
            "Open Time Capsule",
            lambda: self.on_open_capsule(False),
            width=184,
        )
        self.break_btn = secondary_button(
            inner,
            "Break seal early…",
            self._confirm_break_seal,
            width=148,
        )

    @property
    def is_visible(self) -> bool:
        return self._visible

    def show_capsule(self, title: str, meta: TimeCapsuleMetadata) -> None:
        self._title = title or "Untitled"
        self._meta = meta
        self._visible = True
        self.title_label.configure(text=self._title)
        if meta.hint:
            self.hint_label.configure(text=f"“{meta.hint}”")
            self.hint_label.pack(pady=(0, 14), before=self.countdown_label)
        else:
            self.hint_label.pack_forget()
        sealed_str = meta.sealed_at.strftime("%b %d, %Y")
        unlock_str = meta.unlock_at.strftime("%b %d, %Y · %H:%M")
        self.dates_label.configure(text=f"Sealed {sealed_str}   →   Unlocks {unlock_str}")
        self.grid(row=1, column=0, rowspan=2, sticky="nsew")
        self.lift()
        self._update_tick()

    def hide(self) -> None:
        self._visible = False
        self._meta = None
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except tk.TclError:
                pass
            self._tick_job = None
        self.grid_remove()

    def _update_tick(self) -> None:
        self._tick_job = None
        if not self._visible or self._meta is None or not self.winfo_exists():
            return
        meta = self._meta
        countdown, ready = format_countdown(meta.unlock_at)
        self.countdown_label.configure(text=countdown)
        self.progress.set(capsule_progress(meta.sealed_at, meta.unlock_at))
        if ready:
            self.icon_label.configure(image=icon_image("capsule", 38, "primary"))
            self.badge_label.configure(text="TIME CAPSULE · READY TO OPEN", text_color=Colors.primary)
            self.break_btn.pack_forget()
            if not self.open_btn.winfo_manager():
                self.open_btn.pack()
        else:
            self.icon_label.configure(image=icon_image("capsule", 38, "muted"))
            self.badge_label.configure(text="TIME CAPSULE · SEALED", text_color=Colors.text_faint)
            self.open_btn.pack_forget()
            if not self.break_btn.winfo_manager():
                self.break_btn.pack()
            self._tick_job = self.after(1000, self._update_tick)

    def _confirm_break_seal(self) -> None:
        if self._meta is None:
            return
        unlock_str = self._meta.unlock_at.strftime("%b %d, %Y at %H:%M")
        confirm(
            self,
            "Break Time Capsule seal early?",
            f"This capsule isn't scheduled to unlock until {unlock_str}. Breaking the seal will reveal and unseal it permanently.",
            "Break Seal",
            lambda: self.on_open_capsule(True),
            danger=True,
            require_text="BREAK SEAL",
        )
