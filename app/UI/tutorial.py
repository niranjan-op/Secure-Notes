"""Speech-bubble callout onboarding tutorial for MainView."""

from __future__ import annotations

from dataclasses import dataclass
import tkinter as tk
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from .styles import Colors, Fonts, resolve


@dataclass(frozen=True)
class TutorialStep:
    """One stop on the workspace guided tour."""

    key: str
    title: str
    description: str
    widget_getter: Callable[[], tk.Misc | None]


def render_comic_cloud_image(
    width: int,
    height: int,
    box: tuple[int, int, int, int],
    tip: tuple[int, int],
    bg_fill: str,
    cloud_fill: str,
    border_color: str,
    shadow_rgba: tuple[int, int, int, int] = (0, 0, 0, 52),
    sidebar_split_x: int | None = None,
    sidebar_fill: str | None = None,
    context_split_x: int | None = None,
    divider_fill: str | None = None,
) -> Image.Image:
    """Render a clean rounded-rectangle callout with an extended triangular vertex pointing at ``tip``."""
    scale = 4
    w_hi = max(1, width * scale)
    h_hi = max(1, height * scale)

    base = Image.new("RGBA", (width, height), bg_fill)
    base_draw = ImageDraw.Draw(base)
    if sidebar_split_x is not None and sidebar_fill:
        sx = max(0, min(width, sidebar_split_x))
        if sx > 0:
            base_draw.rectangle((0, 0, sx - 1, height - 1), fill=sidebar_fill)
        if divider_fill and 0 <= sx < width:
            base_draw.line([(sx, 0), (sx, height - 1)], fill=divider_fill, width=1)
    if context_split_x is not None and sidebar_fill:
        cx = max(0, min(width, context_split_x))
        if cx < width:
            base_draw.rectangle((cx, 0, width - 1, height - 1), fill=sidebar_fill)
        if divider_fill and 0 <= cx < width:
            base_draw.line([(cx, 0), (cx, height - 1)], fill=divider_fill, width=1)

    bx0, by0, bx1, by1 = box
    tx, ty = tip
    bw = 2.0
    corner_r = 8.0
    half_base = 11.0

    base_cx = max(bx0 + corner_r + half_base + 2, min(bx1 - corner_r - half_base - 2, float(tx)))

    overlay_hi = Image.new("RGBA", (w_hi, h_hi), (0, 0, 0, 0))
    draw_hi = ImageDraw.Draw(overlay_hi)

    def draw_callout_shape(
        color: tuple[int, int, int, int] | str,
        expand: float = 0.0,
    ) -> None:
        rx0 = (bx0 - expand) * scale
        ry0 = (by0 - expand) * scale
        rx1 = (bx1 + expand) * scale
        ry1 = (by1 + expand) * scale
        rad = max(2, int((corner_r + expand) * scale))
        draw_hi.rounded_rectangle((rx0, ry0, rx1, ry1), radius=rad, fill=color)

        if ty < by0:
            edge_y = by0 + (3.0 if expand == 0.0 else 0.0)
            tip_x = tx * scale
            tip_y = max(0.0, (ty - expand) * scale)
            left_pt = ((base_cx - half_base - expand) * scale, edge_y * scale)
            right_pt = ((base_cx + half_base + expand) * scale, edge_y * scale)
            draw_hi.polygon([(tip_x, tip_y), left_pt, right_pt], fill=color)
        elif ty > by1:
            edge_y = by1 - (3.0 if expand == 0.0 else 0.0)
            tip_x = tx * scale
            tip_y = min(float(h_hi - 1), (ty + expand) * scale)
            left_pt = ((base_cx - half_base - expand) * scale, edge_y * scale)
            right_pt = ((base_cx + half_base + expand) * scale, edge_y * scale)
            draw_hi.polygon([(tip_x, tip_y), left_pt, right_pt], fill=color)

    draw_callout_shape(border_color, expand=bw)
    draw_callout_shape(cloud_fill, expand=0.0)

    overlay_lo = overlay_hi.resize((width, height), Image.Resampling.LANCZOS)
    return Image.alpha_composite(base, overlay_lo)


class TutorialOverlay(tk.Canvas):
    """Interactive callout walkthrough pointing an extended vertex at each workspace button."""

    POINTER_HEIGHT = 14
    SIDE_PAD = 3

    def __init__(
        self,
        owner_view: ctk.CTkFrame,
        steps: list[TutorialStep],
        on_finish: Callable[[], None] | None = None,
    ):
        super().__init__(
            owner_view,
            bd=0,
            highlightthickness=0,
            relief="flat",
            bg=resolve(Colors.bg),
        )
        self.owner_view = owner_view
        self.steps = steps
        self.on_finish = on_finish
        self.current_index = 0
        self.active = False
        self._photo: ImageTk.PhotoImage | None = None
        self._highlighted_widget: tk.Misc | None = None
        self._highlighted_prev_fg: str | tuple[str, str] | None = None

        card_bg = resolve(Colors.card)
        self.content_frame = tk.Frame(self, bg=card_bg, bd=0, highlightthickness=0)

        self.step_badge = tk.Label(
            self.content_frame,
            text="",
            font=Fonts.small,
            fg=resolve(Colors.primary),
            bg=card_bg,
            anchor="w",
            justify="left",
        )
        self.step_badge.pack(fill="x", padx=12, pady=(8, 2))

        self.title_label = tk.Label(
            self.content_frame,
            text="",
            font=Fonts.body_bold,
            fg=resolve(Colors.text),
            bg=card_bg,
            anchor="w",
            justify="left",
        )
        self.title_label.pack(fill="x", padx=12, pady=(0, 4))

        self.desc_label = tk.Label(
            self.content_frame,
            text="",
            font=Fonts.small,
            fg=resolve(Colors.text_sub),
            bg=card_bg,
            anchor="w",
            justify="left",
            wraplength=280,
        )
        self.desc_label.pack(fill="x", padx=12, pady=(0, 12))

        self.btn_row = tk.Frame(self.content_frame, bg=card_bg, bd=0, highlightthickness=0)
        self.btn_row.pack(fill="x", padx=12, pady=(0, 10))

        self.skip_button = tk.Button(
            self.btn_row,
            text="Skip",
            command=self.finish,
            font=Fonts.small,
            bg=resolve(Colors.sidebar),
            fg=resolve(Colors.text_sub),
            activebackground=resolve(Colors.hover),
            activeforeground=resolve(Colors.text),
            bd=1,
            relief="solid",
            padx=10,
            pady=3,
            cursor="hand2",
        )
        self.skip_button.pack(side="left")

        self.next_button = tk.Button(
            self.btn_row,
            text="Next →",
            command=self.next_step,
            font=Fonts.body_bold,
            bg=resolve(Colors.primary),
            fg=resolve(Colors.on_primary),
            activebackground=resolve(Colors.primary_hover),
            activeforeground=resolve(Colors.on_primary),
            bd=0,
            relief="flat",
            padx=14,
            pady=4,
            cursor="hand2",
        )
        self.next_button.pack(side="right")

        self.back_button = tk.Button(
            self.btn_row,
            text="← Back",
            command=self.prev_step,
            font=Fonts.small,
            bg=resolve(Colors.sidebar),
            fg=resolve(Colors.text),
            activebackground=resolve(Colors.hover),
            activeforeground=resolve(Colors.text),
            disabledforeground=resolve(Colors.text_faint),
            bd=1,
            relief="solid",
            padx=10,
            pady=3,
            cursor="hand2",
        )
        self.back_button.pack(side="right", padx=(0, 6))

    # --------------------------------------------------------------- lifecycle
    def start(self, index: int = 0) -> None:
        if not self.steps:
            return
        self.active = True
        self.current_index = max(0, min(index, len(self.steps) - 1))
        self._render_current_step()
        self.after(40, lambda: self._render_current_step() if self.active else None)

    def stop(self) -> None:
        self._restore_highlighted_widget()
        self.active = False
        self.place_forget()

    def finish(self) -> None:
        self.stop()
        if self.on_finish is not None:
            self.on_finish()

    def next_step(self) -> None:
        if not self.active:
            return
        if self.current_index + 1 < len(self.steps):
            self.current_index += 1
            self._render_current_step()
        else:
            self.finish()

    def prev_step(self) -> None:
        if not self.active or self.current_index <= 0:
            return
        self.current_index -= 1
        self._render_current_step()

    def _sync_widget_colors(self) -> None:
        card_bg = resolve(Colors.card)
        self.content_frame.configure(bg=card_bg)
        self.btn_row.configure(bg=card_bg)
        self.step_badge.configure(bg=card_bg, fg=resolve(Colors.primary))
        self.title_label.configure(bg=card_bg, fg=resolve(Colors.text))
        self.desc_label.configure(bg=card_bg, fg=resolve(Colors.text_sub))
        self.skip_button.configure(
            bg=resolve(Colors.sidebar),
            fg=resolve(Colors.text_sub),
            activebackground=resolve(Colors.hover),
            activeforeground=resolve(Colors.text),
        )
        self.back_button.configure(
            bg=resolve(Colors.sidebar),
            fg=resolve(Colors.text),
            activebackground=resolve(Colors.hover),
            activeforeground=resolve(Colors.text),
            disabledforeground=resolve(Colors.text_faint),
        )
        self.next_button.configure(
            bg=resolve(Colors.primary),
            fg=resolve(Colors.on_primary),
            activebackground=resolve(Colors.primary_hover),
            activeforeground=resolve(Colors.on_primary),
        )

    def apply_theme(self) -> None:
        if not self.active:
            return
        self._sync_widget_colors()
        self._render_current_step()

    def reposition(self) -> None:
        if self.active:
            self._render_current_step()

    # --------------------------------------------------------------- rendering
    def _restore_highlighted_widget(self) -> None:
        w = self._highlighted_widget
        prev = self._highlighted_prev_fg
        self._highlighted_widget = None
        self._highlighted_prev_fg = None
        if w is not None and prev is not None:
            try:
                if w.winfo_exists() and hasattr(w, "configure"):
                    w.configure(fg_color=prev)
            except (tk.TclError, ValueError):
                pass

    def _highlight_widget(self, target: tk.Misc | None) -> None:
        self._restore_highlighted_widget()
        if target is None or not isinstance(target, ctk.CTkButton):
            return
        try:
            self._highlighted_prev_fg = target.cget("fg_color")
            self._highlighted_widget = target
            target.configure(fg_color=Colors.selected)
        except (tk.TclError, ValueError):
            self._highlighted_widget = None
            self._highlighted_prev_fg = None

    def _target_coords_in_owner(self, widget: tk.Misc | None) -> tuple[int, int, int, int]:
        owner = self.owner_view
        owner.update_idletasks()
        ow = max(owner.winfo_width(), 940)
        oh = max(owner.winfo_height(), 580)
        if widget is None or not widget.winfo_exists() or not widget.winfo_ismapped():
            return ow // 2 - 14, 24, 28, 28
        try:
            wx = widget.winfo_rootx() - owner.winfo_rootx()
            wy = widget.winfo_rooty() - owner.winfo_rooty()
            ww = max(widget.winfo_width(), 24)
            wh = max(widget.winfo_height(), 24)
            return wx, wy, ww, wh
        except tk.TclError:
            return ow // 2 - 14, 24, 28, 28

    def _render_current_step(self) -> None:
        if not self.active or not self.steps:
            return
        self._sync_widget_colors()
        step = self.steps[self.current_index]
        target = step.widget_getter()
        self._highlight_widget(target)

        scaling = ctk.ScalingTracker.get_widget_scaling(self.owner_view)
        self.desc_label.configure(wraplength=max(240, int(round(260 * scaling))))

        total = len(self.steps)
        self.step_badge.configure(text=f"QUICK TOUR  •  {self.current_index + 1} / {total}")
        self.title_label.configure(text=step.title)
        self.desc_label.configure(text=step.description)
        if self.current_index == 0:
            self.back_button.configure(state="disabled")
        else:
            self.back_button.configure(state="normal")
        self.next_button.configure(text="Done" if self.current_index == total - 1 else "Next →")

        self.content_frame.update_idletasks()
        req_w = max(int(round(280 * scaling)), self.content_frame.winfo_reqwidth())
        req_h = self.content_frame.winfo_reqheight()
        inset = max(4, int(round(4 * scaling)))
        box_w = req_w + inset * 2
        box_h = req_h + inset * 2
        ptr_h = max(12, int(round(self.POINTER_HEIGHT * scaling)))
        side_pad = max(3, int(round(self.SIDE_PAD * scaling)))

        owner = self.owner_view
        ow = max(owner.winfo_width(), 940)
        oh = max(owner.winfo_height(), 580)
        wx, wy, ww, wh = self._target_coords_in_owner(target)
        target_cx = wx + ww // 2

        pointing_up = (wy + wh + ptr_h + box_h + side_pad) < oh
        if pointing_up:
            tip_y = wy + wh + 2
            box_top = tip_y + ptr_h
            box_bottom = box_top + box_h
            can_y0 = tip_y
            can_y1 = min(oh, box_bottom + side_pad)
        else:
            tip_y = max(2, wy - 2)
            box_bottom = tip_y - ptr_h
            box_top = max(side_pad, box_bottom - box_h)
            can_y0 = max(0, box_top - side_pad)
            can_y1 = tip_y

        desired_left = target_cx - box_w // 2
        box_left = max(10, min(ow - box_w - 10, desired_left))
        box_right = box_left + box_w
        tip_x = max(box_left + 18, min(box_right - 18, target_cx))

        can_x0 = max(0, box_left - side_pad)
        can_x1 = min(ow, box_right + side_pad)
        can_w = max(box_w + side_pad * 2, can_x1 - can_x0)
        can_h = max(box_h + ptr_h + side_pad, can_y1 - can_y0)

        rel_box = (
            box_left - can_x0,
            box_top - can_y0,
            box_right - can_x0,
            box_bottom - can_y0,
        )
        rel_tip = (tip_x - can_x0, tip_y - can_y0)

        sidebar_split: int | None = None
        context_split: int | None = None
        sidebar_frame = getattr(owner, "sidebar_frame", None)
        if sidebar_frame is not None and sidebar_frame.winfo_ismapped():
            sidebar_split = sidebar_frame.winfo_width() - can_x0
        context_panel = getattr(owner, "context_panel", None)
        if context_panel is not None and context_panel.winfo_ismapped():
            try:
                cx_root = context_panel.winfo_rootx() - owner.winfo_rootx()
                context_split = cx_root - can_x0
            except tk.TclError:
                pass

        img = render_comic_cloud_image(
            width=can_w,
            height=can_h,
            box=rel_box,
            tip=rel_tip,
            bg_fill=resolve(Colors.bg),
            cloud_fill=resolve(Colors.card),
            border_color=resolve(Colors.primary),
            sidebar_split_x=sidebar_split,
            sidebar_fill=resolve(Colors.sidebar),
            context_split_x=context_split,
            divider_fill=resolve(Colors.border),
        )
        self._photo = ImageTk.PhotoImage(img, master=self)

        self.configure(width=can_w, height=can_h, bg=resolve(Colors.bg))
        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")
        self.place(x=can_x0, y=can_y0, width=can_w, height=can_h)
        self.content_frame.place(
            x=rel_box[0] + inset,
            y=rel_box[1] + inset,
            width=req_w,
            height=req_h,
        )
        tk.Misc.lift(self)
        self.update_idletasks()
