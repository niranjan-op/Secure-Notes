"""Interactive image viewer and editor dialog (zoom, pan, rotate, crop, copy, export, save)."""

from __future__ import annotations

import io
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageOps, ImageSequence, ImageTk, UnidentifiedImageError

from app.core.vault import AttachmentRevision
from .brand import icon_image
from .components import Tooltip, icon_button, primary_button, secondary_button, set_window_icon
from .markdown_editor import _validate_image_bytes, copy_image_to_clipboard
from .styles import Colors, Fonts, Metrics, resolve

VIEWER_ZOOM_MIN = 0.15
VIEWER_ZOOM_MAX = 8.0
VIEWER_ZOOM_STEP = 1.15
MIN_CROP_PX = 4
_HANDLE_RADIUS = 6
_HANDLE_HIT = 10


class ImageEditSession:
    """In-memory Pillow editing session supporting static images and animated GIFs."""

    def __init__(self, raw_bytes: bytes, name_hint: str = "image.png"):
        ext = _validate_image_bytes(raw_bytes)
        if ext is None:
            raise ValueError("Unsupported or corrupted image.")
        self.original_bytes = raw_bytes
        self.name_hint = name_hint or f"image{ext}"
        self.ext = ext
        self.is_animated = False
        self.durations: list[int] = [0]
        self.loop = 0
        self.frames: list[Image.Image] = []
        self._history: list[list[Image.Image]] = []
        self.modified = False
        self._load_original()

    def _load_original(self) -> None:
        with Image.open(io.BytesIO(self.original_bytes)) as img:
            is_anim = bool(getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1)
            self.is_animated = is_anim
            if is_anim:
                frames: list[Image.Image] = []
                durations: list[int] = []
                for frame in ImageSequence.Iterator(img):
                    frames.append(frame.convert("RGBA"))
                    durations.append(max(25, int(frame.info.get("duration", 80) or 80)))
                self.frames = frames
                self.durations = durations
                self.loop = int(img.info.get("loop", 0) or 0)
            else:
                transposed = ImageOps.exif_transpose(img)
                self.frames = [transposed.convert("RGBA")]
                self.durations = [0]
                self.loop = 0
        self._history.clear()
        self.modified = False

    @property
    def size(self) -> tuple[int, int]:
        return self.frames[0].size

    @property
    def width(self) -> int:
        return self.frames[0].size[0]

    @property
    def height(self) -> int:
        return self.frames[0].size[1]

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    def _push_history(self) -> None:
        if len(self._history) >= 24:
            self._history.pop(0)
        self._history.append([f.copy() for f in self.frames])

    def rotate_left(self) -> None:
        """Rotate 90 degrees counter-clockwise."""
        self._push_history()
        self.frames = [f.transpose(Image.Transpose.ROTATE_90) for f in self.frames]
        self.modified = True

    def rotate_right(self) -> None:
        """Rotate 90 degrees clockwise."""
        self._push_history()
        self.frames = [f.transpose(Image.Transpose.ROTATE_270) for f in self.frames]
        self.modified = True

    def crop(self, box: tuple[int, int, int, int]) -> bool:
        """Crop all frames to ``(x0, y0, x1, y1)`` in image pixel coordinates."""
        w, h = self.size
        x0, y0, x1, y1 = box
        left = max(0, min(w, int(round(min(x0, x1)))))
        right = max(0, min(w, int(round(max(x0, x1)))))
        top = max(0, min(h, int(round(min(y0, y1)))))
        bottom = max(0, min(h, int(round(max(y0, y1)))))
        if (right - left) < MIN_CROP_PX or (bottom - top) < MIN_CROP_PX:
            return False
        if left == 0 and top == 0 and right == w and bottom == h:
            return False
        self._push_history()
        self.frames = [f.crop((left, top, right, bottom)) for f in self.frames]
        self.modified = True
        return True

    def undo(self) -> bool:
        if not self._history:
            return False
        self.frames = self._history.pop()
        self.modified = bool(self._history)
        return True

    def reset(self) -> bool:
        if not self.modified and not self._history:
            return False
        self._load_original()
        return True

    def load_revision(self, raw_bytes: bytes) -> bool:
        """Load a saved historical revision into the session (pushing current state onto undo stack)."""
        ext = _validate_image_bytes(raw_bytes)
        if ext is None:
            return False
        self._push_history()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            is_anim = bool(getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1)
            self.is_animated = is_anim
            if is_anim:
                frames: list[Image.Image] = []
                durations: list[int] = []
                for frame in ImageSequence.Iterator(img):
                    frames.append(frame.convert("RGBA"))
                    durations.append(max(25, int(frame.info.get("duration", 80) or 80)))
                self.frames = frames
                self.durations = durations
                self.loop = int(img.info.get("loop", 0) or 0)
            else:
                transposed = ImageOps.exif_transpose(img)
                self.frames = [transposed.convert("RGBA")]
                self.durations = [0]
                self.loop = 0
        self.ext = ext
        self.modified = True
        return True

    def export_bytes(self) -> tuple[bytes, str]:
        """Encode the current image/GIF state back to bytes and normalized extension."""
        if not self.modified:
            return self.original_bytes, self.ext
        buf = io.BytesIO()
        if self.is_animated or self.ext == ".gif":
            if len(self.frames) > 1:
                self.frames[0].save(
                    buf,
                    format="GIF",
                    save_all=True,
                    append_images=self.frames[1:],
                    duration=self.durations,
                    loop=self.loop,
                    disposal=2,
                )
            else:
                self.frames[0].save(buf, format="GIF")
            return buf.getvalue(), ".gif"

        frame = self.frames[0]
        if self.ext in {".jpg", ".jpeg"}:
            bg = Image.new("RGB", frame.size, (255, 255, 255))
            bg.paste(frame, mask=frame.split()[3])
            bg.save(buf, format="JPEG", quality=92)
            return buf.getvalue(), ".jpg"
        if self.ext == ".webp":
            frame.save(buf, format="WEBP", quality=92)
            return buf.getvalue(), ".webp"
        if self.ext == ".bmp":
            bg = Image.new("RGB", frame.size, (255, 255, 255))
            bg.paste(frame, mask=frame.split()[3])
            bg.save(buf, format="BMP")
            return buf.getvalue(), ".bmp"
        frame.save(buf, format="PNG")
        return buf.getvalue(), ".png"


class ImageViewerDialog(ctk.CTkToplevel):
    """Resizable in-app image viewer with zoom, pan, rotate, interactive crop, copy, and save."""

    def __init__(
        self,
        owner: tk.Misc,
        raw_bytes: bytes,
        target: str = "",
        *,
        readonly: bool = False,
        on_save: Callable[[bytes, str], None] | None = None,
        on_copy: Callable[[], None] | None = None,
        list_history: Callable[[], list[AttachmentRevision]] | None = None,
        load_revision: Callable[[str], bytes | None] | None = None,
    ):
        super().__init__(owner, fg_color=Colors.card)
        self.withdraw()
        self._owner = owner.winfo_toplevel()
        self.target = target
        self.readonly = readonly
        self.on_save = on_save
        self.on_copy = on_copy
        self.list_history = list_history
        self.load_revision = load_revision
        self.session = ImageEditSession(raw_bytes, name_hint=Path(target).name if target else "image")

        self.display_name = Path(target).name if target and not target.startswith("data:") else f"Image{self.session.ext}"
        self.title(f"{self.display_name} — Image Viewer")
        self.transient(self._owner)
        self.resizable(True, True)
        self.minsize(600, 440)

        self.zoom: float = 1.0
        self.fit_mode: bool = True
        self.pan_x: float = 0.0
        self.pan_y: float = 0.0
        self._frame_index: int = 0
        self._gif_job: str | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._canvas_img_id: int | None = None
        self._img_rect: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

        # Pan drag state
        self._pan_start: tuple[int, int, float, float] | None = None

        # Interactive crop state (coordinates stored in image pixel space)
        self.crop_mode: bool = False
        self.crop_rect_img: list[float] | None = None  # [x0, y0, x1, y1]
        self._crop_drag_kind: str | None = None
        self._crop_drag_start: tuple[float, float, list[float]] | None = None

        self._build_ui()
        self._bind_events()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(260, lambda: set_window_icon(self) if self.winfo_exists() else None)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Top toolbar
        toolbar = ctk.CTkFrame(self, fg_color=Colors.sidebar, corner_radius=0, height=48)
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.grid_columnconfigure(1, weight=1)

        info_box = ctk.CTkFrame(toolbar, fg_color="transparent")
        info_box.grid(row=0, column=0, sticky="w", padx=(14, 8), pady=8)
        self.name_label = ctk.CTkLabel(
            info_box, text=self.display_name, font=Fonts.body_bold, text_color=Colors.text, anchor="w"
        )
        self.name_label.pack(side="left")
        self.dims_label = ctk.CTkLabel(
            info_box, text="", font=Fonts.small, text_color=Colors.text_sub, anchor="w"
        )
        self.dims_label.pack(side="left", padx=(8, 0))

        # Center controls: zoom + transform
        controls = ctk.CTkFrame(toolbar, fg_color="transparent")
        controls.grid(row=0, column=1, pady=8)

        self.zoom_out_btn = icon_button(controls, "zoom_out", self.zoom_out, "Zoom out  (-)", size=30, icon_size=16)
        self.zoom_out_btn.pack(side="left", padx=1)

        self.zoom_btn = ctk.CTkButton(
            controls,
            text="100%",
            width=54,
            height=28,
            corner_radius=Metrics.radius,
            fg_color=Colors.input_bg,
            hover_color=Colors.hover,
            border_width=1,
            border_color=Colors.border,
            text_color=Colors.text,
            font=Fonts.small_bold,
            command=self.toggle_fit_or_actual,
        )
        Tooltip(self.zoom_btn, "Toggle Fit / 100%  (0 / 1)")
        self.zoom_btn.pack(side="left", padx=3)

        self.zoom_in_btn = icon_button(controls, "zoom_in", self.zoom_in, "Zoom in  (+)", size=30, icon_size=16)
        self.zoom_in_btn.pack(side="left", padx=1)

        self.fit_btn = icon_button(controls, "maximize", self.fit_to_window, "Fit to window  (0)", size=30, icon_size=15)
        self.fit_btn.pack(side="left", padx=(1, 6))

        ctk.CTkFrame(controls, width=1, height=20, fg_color=Colors.border).pack(side="left", padx=6)

        self.rotate_left_btn = icon_button(
            controls, "rotate_ccw", self.rotate_left, "Rotate left 90°  (Shift+R)", size=30, icon_size=16
        )
        self.rotate_left_btn.pack(side="left", padx=1)
        self.rotate_right_btn = icon_button(
            controls, "rotate_cw", self.rotate_right, "Rotate right 90°  (R)", size=30, icon_size=16
        )
        self.rotate_right_btn.pack(side="left", padx=1)
        self.crop_btn = icon_button(
            controls, "crop", self.toggle_crop_mode, "Crop image  (C)", size=30, icon_size=16
        )
        self.crop_btn.pack(side="left", padx=1)
        self.undo_btn = icon_button(
            controls, "undo", self.undo_edit, "Undo edit  (Ctrl+Z)", size=30, icon_size=16
        )
        self.undo_btn.pack(side="left", padx=1)
        self.history_btn = icon_button(
            controls, "history", self.show_history_menu, "Rewind to a previous saved edit  (H)", size=30, icon_size=16
        )
        self.history_btn.pack(side="left", padx=1)
        self.reset_btn = icon_button(
            controls, "reset", self.reset_edits, "Reset all edits to original", size=30, icon_size=16
        )
        self.reset_btn.pack(side="left", padx=1)

        # Right actions: copy, export, save
        actions = ctk.CTkFrame(toolbar, fg_color="transparent")
        actions.grid(row=0, column=2, sticky="e", padx=(8, 14), pady=8)

        self.copy_btn = icon_button(
            actions, "copy", self.copy_current_image, "Copy image to clipboard  (Ctrl+C)", size=30, icon_size=16
        )
        self.copy_btn.pack(side="left", padx=(0, 2))
        self.export_btn = icon_button(
            actions, "export", self.export_image_dialog, "Save a copy to disk…", size=30, icon_size=16
        )
        self.export_btn.pack(side="left", padx=(0, 8))

        self.save_btn = primary_button(actions, "Save", self.save_to_note, width=76, height=30)
        self.save_btn.pack(side="left")
        if self.readonly:
            Tooltip(self.save_btn, "Disabled in Reading mode")

        # Main canvas container
        stage = ctk.CTkFrame(self, fg_color=Colors.bg, corner_radius=0)
        stage.grid(row=1, column=0, sticky="nsew")
        stage.grid_rowconfigure(0, weight=1)
        stage.grid_columnconfigure(0, weight=1)
        ctk.CTkFrame(stage, height=1, fg_color=Colors.border, corner_radius=0).grid(
            row=0, column=0, sticky="new"
        )
        self.canvas = tk.Canvas(
            stage,
            bg=resolve(Colors.bg),
            highlightthickness=0,
            bd=0,
            cursor="arrow",
        )
        self.canvas.grid(row=0, column=0, sticky="nsew", pady=(1, 0))

        # Crop confirmation bar (hidden until crop mode is active)
        self.crop_bar = ctk.CTkFrame(self, fg_color=Colors.sidebar, corner_radius=0, height=44)
        self.crop_bar.grid(row=2, column=0, sticky="ew")
        ctk.CTkFrame(self.crop_bar, height=1, fg_color=Colors.border, corner_radius=0).pack(fill="x", side="top")
        crop_inner = ctk.CTkFrame(self.crop_bar, fg_color="transparent")
        crop_inner.pack(fill="x", padx=16, pady=7)
        self.crop_info_label = ctk.CTkLabel(
            crop_inner, text="Drag handles to adjust crop", font=Fonts.small, text_color=Colors.text_sub
        )
        self.crop_info_label.pack(side="left")
        self.apply_crop_btn = primary_button(crop_inner, "Apply crop", self.apply_crop, width=96, height=28)
        self.apply_crop_btn.pack(side="right")
        self.cancel_crop_btn = secondary_button(crop_inner, "Cancel", self.cancel_crop, width=78, height=28)
        self.cancel_crop_btn.pack(side="right", padx=(0, 8))
        self.crop_bar.grid_remove()

        # Footer status bar
        footer = ctk.CTkFrame(self, fg_color=Colors.sidebar, corner_radius=0, height=28)
        footer.grid(row=3, column=0, sticky="ew")
        ctk.CTkFrame(footer, height=1, fg_color=Colors.border, corner_radius=0).pack(fill="x", side="top")
        self.status_label = ctk.CTkLabel(
            footer,
            text="Scroll or pinch to zoom · Drag to pan · R to rotate · C to crop · H for edit history",
            font=Fonts.small,
            text_color=Colors.text_faint,
            anchor="w",
        )
        self.status_label.pack(fill="x", padx=14, pady=4)

        self._sync_toolbar_state()

    def _bind_events(self) -> None:
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Control-MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", self._on_wheel)
        self.canvas.bind("<Button-5>", self._on_wheel)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_motion)

        self.bind("<Escape>", self._on_escape)
        self.bind("<Return>", self._on_enter)
        self.bind("<plus>", lambda _e: self.zoom_in())
        self.bind("<equal>", lambda _e: self.zoom_in())
        self.bind("<KP_Add>", lambda _e: self.zoom_in())
        self.bind("<minus>", lambda _e: self.zoom_out())
        self.bind("<KP_Subtract>", lambda _e: self.zoom_out())
        self.bind("<Key-0>", lambda _e: self.fit_to_window())
        self.bind("<Key-1>", lambda _e: self.set_zoom(1.0))
        self.bind("<Control-plus>", lambda _e: self.zoom_in())
        self.bind("<Control-equal>", lambda _e: self.zoom_in())
        self.bind("<Control-minus>", lambda _e: self.zoom_out())
        self.bind("<Control-0>", lambda _e: self.fit_to_window())
        self.bind("<Key-r>", lambda _e: self.rotate_right())
        self.bind("<Key-R>", lambda _e: self.rotate_left())
        self.bind("<Key-c>", lambda _e: self.toggle_crop_mode())
        self.bind("<Key-h>", lambda _e: self.show_history_menu())
        self.bind("<Control-c>", lambda _e: (self.copy_current_image(), "break")[1])
        self.bind("<Control-z>", lambda _e: (self.undo_edit(), "break")[1])
        self.bind("<Control-s>", lambda _e: (self.save_to_note(), "break")[1])

    def present(self) -> None:
        """Size responsively, center over the owner window, and display."""
        self.update_idletasks()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        screen_w = int(self.winfo_screenwidth() / max(scaling, 0.5))
        screen_h = int(self.winfo_screenheight() / max(scaling, 0.5))
        win_w = max(640, min(960, int(screen_w * 0.80)))
        win_h = max(480, min(700, int(screen_h * 0.80)))
        owner = self._owner
        x = owner.winfo_rootx() + (owner.winfo_width() - win_w) // 2
        y = owner.winfo_rooty() + (owner.winfo_height() - win_h) // 2
        x = max(0, min(x, self.winfo_screenwidth() - win_w))
        y = max(0, min(y, self.winfo_screenheight() - win_h))
        self.geometry(f"{win_w}x{win_h}+{x}+{y}")
        self.deiconify()
        self.lift()
        self.focus_force()
        self.after(20, self._initial_fit)

    def _initial_fit(self) -> None:
        if not self.winfo_exists():
            return
        self.fit_to_window()
        self._start_gif_playback()

    def _set_appearance_mode(self, mode_string):  # CustomTkinter hook
        skip_restore = bool(getattr(self, "_deactivate_windows_window_header_manipulation", False))
        super()._set_appearance_mode(mode_string)
        try:
            self.canvas.configure(bg=resolve(Colors.bg))
        except tk.TclError:
            pass
        if not skip_restore:
            self.after(40, lambda: (self.deiconify(), self.lift()) if self.winfo_exists() else None)

    def close(self) -> None:
        self._stop_gif_playback()
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    # --------------------------------------------------------- toolbar state
    def _saved_revisions(self) -> list[AttachmentRevision]:
        if self.list_history is None:
            return []
        try:
            return list(self.list_history())
        except OSError:
            return []

    def _sync_toolbar_state(self) -> None:
        w, h = self.session.size
        anim_tag = f" · {len(self.session.frames)} frames" if self.session.is_animated else ""
        mod_tag = " · Modified" if self.session.modified else ""
        revs = self._saved_revisions()
        hist_tag = f" · {len(revs)} saved {'edit' if len(revs) == 1 else 'edits'}" if revs else ""
        self.dims_label.configure(text=f"{w} × {h} px{anim_tag}{hist_tag}{mod_tag}")
        self.zoom_btn.configure(text=f"{round(self.zoom * 100)}%")

        can_save = self.session.modified and (not self.readonly) and (self.on_save is not None)
        self.save_btn.configure(state="normal" if can_save else "disabled")
        self.undo_btn.configure(state="normal" if self.session.can_undo else "disabled")
        self.history_btn.configure(state="normal" if revs else "disabled")
        self.reset_btn.configure(state="normal" if (self.session.modified or bool(revs)) else "disabled")
        self.crop_btn.configure(fg_color=Colors.selected if self.crop_mode else "transparent")

    def _set_status(self, message: str) -> None:
        self.status_label.configure(text=message)

    # --------------------------------------------------------------- zoom/pan
    def _compute_fit_zoom(self) -> float:
        cw = max(self.canvas.winfo_width(), 200)
        ch = max(self.canvas.winfo_height(), 160)
        iw, ih = self.session.size
        if iw <= 0 or ih <= 0:
            return 1.0
        pad = 32
        avail_w = max(40, cw - pad * 2)
        avail_h = max(40, ch - pad * 2)
        fit = min(avail_w / iw, avail_h / ih, 1.0)
        return max(VIEWER_ZOOM_MIN, min(VIEWER_ZOOM_MAX, fit))

    def fit_to_window(self) -> float:
        self.fit_mode = True
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.zoom = self._compute_fit_zoom()
        self._render_canvas()
        return self.zoom

    def toggle_fit_or_actual(self) -> float:
        if abs(self.zoom - 1.0) < 0.02:
            return self.fit_to_window()
        return self.set_zoom(1.0)

    def set_zoom(self, level: float, *, anchor: tuple[float, float] | None = None) -> float:
        new_zoom = max(VIEWER_ZOOM_MIN, min(VIEWER_ZOOM_MAX, float(level)))
        if anchor is not None and self.zoom > 0:
            cw = max(self.canvas.winfo_width(), 1)
            ch = max(self.canvas.winfo_height(), 1)
            ax, ay = anchor
            # Keep image point under cursor stationary while zooming
            dx = ax - (cw / 2.0 + self.pan_x)
            dy = ay - (ch / 2.0 + self.pan_y)
            ratio = new_zoom / self.zoom
            self.pan_x -= dx * (ratio - 1.0)
            self.pan_y -= dy * (ratio - 1.0)
        self.fit_mode = False
        self.zoom = new_zoom
        self._render_canvas()
        return self.zoom

    def zoom_in(self) -> float:
        return self.set_zoom(self.zoom * VIEWER_ZOOM_STEP)

    def zoom_out(self) -> float:
        return self.set_zoom(self.zoom / VIEWER_ZOOM_STEP)

    def _on_wheel(self, event) -> str:
        num = getattr(event, "num", None)
        if num == 4:
            factor = VIEWER_ZOOM_STEP
        elif num == 5:
            factor = 1.0 / VIEWER_ZOOM_STEP
        else:
            raw_delta = float(getattr(event, "delta", 0) or 0)
            if raw_delta == 0:
                return "break"
            # Smooth proportional zoom for both precision touchpad pinch and mouse wheel
            steps = max(-2.0, min(2.0, raw_delta / 120.0))
            factor = VIEWER_ZOOM_STEP ** steps
        anchor = (float(getattr(event, "x", 0)), float(getattr(event, "y", 0)))
        self.set_zoom(self.zoom * factor, anchor=anchor)
        return "break"

    def _on_canvas_configure(self, _event=None) -> None:
        if self.fit_mode:
            self.zoom = self._compute_fit_zoom()
        self._render_canvas()

    # ------------------------------------------------------------ transforms
    def rotate_left(self) -> None:
        if self.crop_mode:
            self.cancel_crop()
        self.session.rotate_left()
        self._frame_index = 0
        self.fit_to_window()
        self._set_status("Rotated 90° counter-clockwise")

    def rotate_right(self) -> None:
        if self.crop_mode:
            self.cancel_crop()
        self.session.rotate_right()
        self._frame_index = 0
        self.fit_to_window()
        self._set_status("Rotated 90° clockwise")

    def undo_edit(self) -> bool:
        if self.crop_mode:
            self.cancel_crop()
        if not self.session.undo():
            return False
        self._frame_index = 0
        self.fit_to_window()
        self._set_status("Undid last edit")
        return True

    def reset_edits(self) -> bool:
        if self.crop_mode:
            self.cancel_crop()
        if self.session.modified:
            if not self.session.reset():
                return False
            self._frame_index = 0
            self.fit_to_window()
            self._set_status("Reverted unsaved edits")
            return True
        # No unsaved edits: if saved history exists, rewind all the way back to the Original image
        revs = self._saved_revisions()
        if revs:
            return self.rewind_to_revision(revs[0].revision_id, label="Original image")
        return False

    def rewind_to_revision(self, revision_id: str, *, label: str = "", save_now: bool = False) -> bool:
        """Load a previously saved edit onto the canvas (and optionally persist it immediately)."""
        if self.load_revision is None:
            return False
        if self.crop_mode:
            self.cancel_crop()
        raw = self.load_revision(revision_id)
        if not raw or not self.session.load_revision(raw):
            self._set_status("Could not load that saved edit")
            return False
        self._frame_index = 0
        self.fit_to_window()
        name = label or "previous edit"
        if save_now:
            return self.save_to_note()
        self._set_status(f"Rewound to {name} — click Save to apply, or continue editing")
        return True

    def rewind_previous(self, *, save_now: bool = False) -> bool:
        """Rewind to the most recent saved edit before the current version."""
        revs = self._saved_revisions()
        if not revs:
            return False
        latest = revs[-1]
        label = "Original image" if latest.index == 1 else f"Edit #{latest.index}"
        return self.rewind_to_revision(latest.revision_id, label=label, save_now=save_now)

    @staticmethod
    def _format_size(num_bytes: int) -> str:
        if num_bytes >= 1024 * 1024:
            return f"{num_bytes / (1024 * 1024):.1f} MB"
        if num_bytes >= 1024:
            return f"{num_bytes / 1024:.0f} KB"
        return f"{num_bytes} B"

    def show_history_menu(self) -> None:
        revs = self._saved_revisions()
        if not revs:
            self._set_status("No previous saved edits yet")
            return
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=resolve(Colors.card),
            fg=resolve(Colors.text),
            activebackground=resolve(Colors.selected),
            activeforeground=resolve(Colors.text),
            bd=0,
            relief="flat",
            font=Fonts.body,
        )
        menu.add_command(
            label="Rewind to previous edit",
            command=lambda: self.rewind_previous(save_now=False),
        )
        if not self.readonly and self.on_save is not None:
            menu.add_command(
                label="Rewind & save previous edit",
                command=lambda: self.rewind_previous(save_now=True),
            )
        menu.add_separator()
        for rev in reversed(revs):
            tag = "Original" if rev.index == 1 else f"Saved edit #{rev.index}"
            ts = f" · {rev.timestamp}" if rev.timestamp else ""
            sz = f" · {self._format_size(rev.size_bytes)}" if rev.size_bytes else ""
            menu.add_command(
                label=f"{tag}{ts}{sz}",
                command=lambda rid=rev.revision_id, lbl=tag: self.rewind_to_revision(rid, label=lbl),
            )
        try:
            x = self.history_btn.winfo_rootx()
            y = self.history_btn.winfo_rooty() + self.history_btn.winfo_height() + 4
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    # ------------------------------------------------------------------ crop
    def toggle_crop_mode(self) -> None:
        if self.crop_mode:
            self.cancel_crop()
        else:
            self.enter_crop_mode()

    def enter_crop_mode(self) -> None:
        self.crop_mode = True
        self._stop_gif_playback()
        w, h = self.session.size
        margin_x = max(1, int(round(w * 0.1)))
        margin_y = max(1, int(round(h * 0.1)))
        if w - 2 * margin_x >= MIN_CROP_PX and h - 2 * margin_y >= MIN_CROP_PX:
            self.crop_rect_img = [float(margin_x), float(margin_y), float(w - margin_x), float(h - margin_y)]
        else:
            self.crop_rect_img = [0.0, 0.0, float(w), float(h)]
        self.crop_bar.grid()
        self._update_crop_info()
        self._sync_toolbar_state()
        self._render_canvas()

    def cancel_crop(self) -> None:
        if not self.crop_mode:
            return
        self.crop_mode = False
        self.crop_rect_img = None
        self._crop_drag_kind = None
        self._crop_drag_start = None
        self.crop_bar.grid_remove()
        self.canvas.configure(cursor="arrow")
        self._sync_toolbar_state()
        self._render_canvas()
        self._start_gif_playback()

    def apply_crop(self) -> bool:
        if not self.crop_mode or not self.crop_rect_img:
            return False
        x0, y0, x1, y1 = self.crop_rect_img
        applied = self.session.crop((int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))))
        self.cancel_crop()
        if applied:
            self._frame_index = 0
            self.fit_to_window()
            w, h = self.session.size
            self._set_status(f"Cropped to {w} × {h} px")
        return applied

    def _update_crop_info(self) -> None:
        if not self.crop_rect_img:
            return
        x0, y0, x1, y1 = self.crop_rect_img
        cw = max(0, int(round(abs(x1 - x0))))
        ch = max(0, int(round(abs(y1 - y0))))
        self.crop_info_label.configure(text=f"Crop selection: {cw} × {ch} px  (Enter to apply, Esc to cancel)")

    # ------------------------------------------------------ canvas rendering
    def _img_to_canvas(self, ix: float, iy: float) -> tuple[float, float]:
        x0, y0, _x1, _y1 = self._img_rect
        return x0 + ix * self.zoom, y0 + iy * self.zoom

    def _canvas_to_img(self, cx: float, cy: float) -> tuple[float, float]:
        x0, y0, _x1, _y1 = self._img_rect
        if self.zoom <= 0:
            return 0.0, 0.0
        return (cx - x0) / self.zoom, (cy - y0) / self.zoom

    def _render_canvas(self) -> None:
        if not self.winfo_exists():
            return
        c = self.canvas
        c.delete("all")
        cw = max(c.winfo_width(), 200)
        ch = max(c.winfo_height(), 160)

        frame = self.session.frames[self._frame_index % len(self.session.frames)]
        iw, ih = frame.size
        disp_w = max(1, int(round(iw * self.zoom)))
        disp_h = max(1, int(round(ih * self.zoom)))

        # Clamp panning so the image never drifts completely off-screen
        max_pan_x = max(0.0, (disp_w - cw) / 2.0 + 40.0) if disp_w > cw else 0.0
        max_pan_y = max(0.0, (disp_h - ch) / 2.0 + 40.0) if disp_h > ch else 0.0
        self.pan_x = max(-max_pan_x, min(max_pan_x, self.pan_x))
        self.pan_y = max(-max_pan_y, min(max_pan_y, self.pan_y))

        cx = cw / 2.0 + self.pan_x
        cy = ch / 2.0 + self.pan_y
        x0 = cx - disp_w / 2.0
        y0 = cy - disp_h / 2.0
        x1 = x0 + disp_w
        y1 = y0 + disp_h
        self._img_rect = (x0, y0, x1, y1)

        resample = Image.Resampling.LANCZOS if self.zoom <= 1.0 else Image.Resampling.BILINEAR
        rendered = frame if (disp_w, disp_h) == (iw, ih) else frame.resize((disp_w, disp_h), resample)
        self._photo = ImageTk.PhotoImage(rendered, master=c)

        border_col = resolve(Colors.border)
        c.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1, outline=border_col, width=1)
        self._canvas_img_id = c.create_image(cx, cy, image=self._photo, anchor="center")

        if self.crop_mode and self.crop_rect_img:
            self._draw_crop_overlay()

        self._sync_toolbar_state()

    def _draw_crop_overlay(self) -> None:
        if not self.crop_rect_img:
            return
        c = self.canvas
        ix0, iy0, ix1, iy1 = self._img_rect
        rx0, ry0 = self._img_to_canvas(self.crop_rect_img[0], self.crop_rect_img[1])
        rx1, ry1 = self._img_to_canvas(self.crop_rect_img[2], self.crop_rect_img[3])
        left, right = min(rx0, rx1), max(rx0, rx1)
        top, bottom = min(ry0, ry1), max(ry0, ry1)

        # Darkened vignette masks outside crop region
        mask_kwargs = {"fill": "#000000", "stipple": "gray50", "outline": ""}
        if top > iy0:
            c.create_rectangle(ix0, iy0, ix1, top, **mask_kwargs)
        if bottom < iy1:
            c.create_rectangle(ix0, bottom, ix1, iy1, **mask_kwargs)
        if left > ix0:
            c.create_rectangle(ix0, top, left, bottom, **mask_kwargs)
        if right < ix1:
            c.create_rectangle(right, top, ix1, bottom, **mask_kwargs)

        accent = resolve(Colors.primary)
        # Rule-of-thirds guides
        w_box = right - left
        h_box = bottom - top
        if w_box > 36 and h_box > 36:
            for frac in (1 / 3, 2 / 3):
                c.create_line(left + w_box * frac, top, left + w_box * frac, bottom, fill="#FFFFFF", stipple="gray50")
                c.create_line(left, top + h_box * frac, right, top + h_box * frac, fill="#FFFFFF", stipple="gray50")

        # Main crop border
        c.create_rectangle(left, top, right, bottom, outline=accent, width=2)

        # 8 resize handles (4 corners + 4 midpoints)
        mx = (left + right) / 2.0
        my = (top + bottom) / 2.0
        handles = (
            (left, top), (mx, top), (right, top),
            (right, my), (right, bottom), (mx, bottom),
            (left, bottom), (left, my),
        )
        r = _HANDLE_RADIUS
        for hx, hy in handles:
            c.create_rectangle(hx - r, hy - r, hx + r, hy + r, fill="#FFFFFF", outline=accent, width=2)

    # ------------------------------------------------------- mouse handling
    def _crop_hit_test(self, cx: float, cy: float) -> str | None:
        if not self.crop_rect_img:
            return None
        rx0, ry0 = self._img_to_canvas(self.crop_rect_img[0], self.crop_rect_img[1])
        rx1, ry1 = self._img_to_canvas(self.crop_rect_img[2], self.crop_rect_img[3])
        left, right = min(rx0, rx1), max(rx0, rx1)
        top, bottom = min(ry0, ry1), max(ry0, ry1)
        mx = (left + right) / 2.0
        my = (top + bottom) / 2.0

        handle_points = (
            ("nw", left, top), ("ne", right, top), ("sw", left, bottom), ("se", right, bottom),
            ("n", mx, top), ("s", mx, bottom), ("w", left, my), ("e", right, my),
        )
        for name, hx, hy in handle_points:
            if abs(cx - hx) <= _HANDLE_HIT and abs(cy - hy) <= _HANDLE_HIT:
                return name
        if left < cx < right and top < cy < bottom:
            return "move"
        return "new"

    def _on_motion(self, event) -> None:
        if not self.crop_mode:
            cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
            ix0, iy0, ix1, iy1 = self._img_rect
            can_pan = (ix1 - ix0) > cw or (iy1 - iy0) > ch
            try:
                self.canvas.configure(cursor="fleur" if can_pan else "arrow")
            except tk.TclError:
                pass
            return
        hit = self._crop_hit_test(event.x, event.y)
        cursor_map = {
            "nw": "top_left_corner",
            "se": "bottom_right_corner",
            "ne": "top_right_corner",
            "sw": "bottom_left_corner",
            "n": "sb_v_double_arrow",
            "s": "sb_v_double_arrow",
            "e": "sb_h_double_arrow",
            "w": "sb_h_double_arrow",
            "move": "fleur",
            "new": "crosshair",
        }
        try:
            self.canvas.configure(cursor=cursor_map.get(hit or "new", "crosshair"))
        except tk.TclError:
            pass

    def _on_press(self, event) -> None:
        if self.crop_mode:
            hit = self._crop_hit_test(event.x, event.y) or "new"
            ix, iy = self._canvas_to_img(event.x, event.y)
            w, h = self.session.size
            ix = max(0.0, min(float(w), ix))
            iy = max(0.0, min(float(h), iy))
            if hit == "new":
                self.crop_rect_img = [ix, iy, ix, iy]
                self._crop_drag_kind = "se"
                self._crop_drag_start = (ix, iy, list(self.crop_rect_img))
            else:
                self._crop_drag_kind = hit
                self._crop_drag_start = (ix, iy, list(self.crop_rect_img or [0.0, 0.0, float(w), float(h)]))
            self._render_canvas()
            return
        self._pan_start = (event.x, event.y, self.pan_x, self.pan_y)

    def _on_drag(self, event) -> None:
        if self.crop_mode and self._crop_drag_kind and self._crop_drag_start and self.crop_rect_img:
            start_ix, start_iy, orig = self._crop_drag_start
            ix, iy = self._canvas_to_img(event.x, event.y)
            w, h = float(self.session.width), float(self.session.height)
            ix = max(0.0, min(w, ix))
            iy = max(0.0, min(h, iy))
            x0, y0, x1, y1 = orig
            kind = self._crop_drag_kind

            if kind == "move":
                dx = ix - start_ix
                dy = iy - start_iy
                bw = x1 - x0
                bh = y1 - y0
                nx0 = max(0.0, min(w - bw, x0 + dx))
                ny0 = max(0.0, min(h - bh, y0 + dy))
                self.crop_rect_img = [nx0, ny0, nx0 + bw, ny0 + bh]
            else:
                if "w" in kind:
                    x0 = min(ix, x1 - MIN_CROP_PX)
                if "e" in kind:
                    x1 = max(ix, x0 + MIN_CROP_PX)
                if "n" in kind:
                    y0 = min(iy, y1 - MIN_CROP_PX)
                if "s" in kind:
                    y1 = max(iy, y0 + MIN_CROP_PX)
                self.crop_rect_img = [
                    max(0.0, min(w, x0)),
                    max(0.0, min(h, y0)),
                    max(0.0, min(w, x1)),
                    max(0.0, min(h, y1)),
                ]
            self._update_crop_info()
            self._render_canvas()
            return

        if self._pan_start is not None:
            sx, sy, spx, spy = self._pan_start
            self.pan_x = spx + (event.x - sx)
            self.pan_y = spy + (event.y - sy)
            self.fit_mode = False
            self._render_canvas()

    def _on_release(self, _event) -> None:
        if self.crop_mode and self.crop_rect_img:
            x0, y0, x1, y1 = self.crop_rect_img
            self.crop_rect_img = [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]
            self._crop_drag_kind = None
            self._crop_drag_start = None
            self._update_crop_info()
            self._render_canvas()
            return
        self._pan_start = None

    def _on_escape(self, _event=None) -> str:
        if self.crop_mode:
            self.cancel_crop()
            return "break"
        self.close()
        return "break"

    def _on_enter(self, _event=None) -> str | None:
        if self.crop_mode:
            self.apply_crop()
            return "break"
        return None

    # --------------------------------------------------------- GIF playback
    def _start_gif_playback(self) -> None:
        self._stop_gif_playback()
        if not self.session.is_animated or len(self.session.frames) <= 1 or self.crop_mode:
            return
        delay = self.session.durations[self._frame_index % len(self.session.durations)]

        def _tick() -> None:
            self._gif_job = None
            if not self.winfo_exists() or self.crop_mode:
                return
            self._frame_index = (self._frame_index + 1) % len(self.session.frames)
            self._render_canvas()
            next_delay = self.session.durations[self._frame_index % len(self.session.durations)]
            self._gif_job = self.after(next_delay, _tick)

        self._gif_job = self.after(delay, _tick)

    def _stop_gif_playback(self) -> None:
        if self._gif_job is not None:
            try:
                self.after_cancel(self._gif_job)
            except tk.TclError:
                pass
            self._gif_job = None

    # ----------------------------------------------------- copy/export/save
    def copy_current_image(self) -> bool:
        raw, _ext = self.session.export_bytes()
        ok = copy_image_to_clipboard(raw, Path(self.display_name).stem or "copied-image")
        if ok:
            self._set_status("Copied image to clipboard")
            if self.on_copy is not None:
                self.on_copy()
        return ok

    def export_image_dialog(self) -> bool:
        raw, ext = self.session.export_bytes()
        stem = Path(self.display_name).stem or "image"
        dest = filedialog.asksaveasfilename(
            parent=self,
            title="Save image copy",
            initialfile=f"{stem}{ext}",
            defaultextension=ext,
            filetypes=[
                ("Image", f"*{ext}"),
                ("PNG image", "*.png"),
                ("JPEG image", "*.jpg"),
                ("GIF image", "*.gif"),
                ("All files", "*.*"),
            ],
        )
        if not dest:
            return False
        try:
            Path(dest).write_bytes(raw)
        except OSError as exc:
            self._set_status(f"Could not save file: {exc}")
            return False
        self._set_status(f"Saved copy to {Path(dest).name}")
        return True

    def save_to_note(self) -> bool:
        if self.readonly or self.on_save is None or not self.session.modified:
            return False
        raw, ext = self.session.export_bytes()
        try:
            self.on_save(raw, ext)
        except (OSError, ValueError) as exc:
            self._set_status(f"Could not save changes: {exc}")
            return False
        # Re-baseline the session to the saved bytes so Modified resets cleanly
        self.session = ImageEditSession(raw, name_hint=self.display_name)
        self._sync_toolbar_state()
        self._set_status("Saved image changes to vault")
        return True
