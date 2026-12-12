"""Brand assets and the shared line-icon set for Secure Notes.

Icons are drawn on a 24-unit grid (Lucide-like proportions) with Pillow at a
high resolution and downsampled, so they stay crisp at every Windows display
scaling level. Each icon is cached per (name, size, tone).
"""

from __future__ import annotations

import math
import sys
from functools import lru_cache
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw

APP_NAME = "Secure Notes"
APP_VERSION = "1.5.4"   # keep in sync with packaging/installer.iss and packaging/version_info.txt
APP_USER_MODEL_ID = "SecureNotes.Desktop.App"

_GRID = 24
_SUPERSAMPLE = 8          # draw at 192px, store at 64px
_STORE_SIZE = 64
_STROKE = 1.75

# (light-mode colour, dark-mode colour) per tone for each colour theme.
_DEFAULT_TONES = {
    "muted": ("#52525B", "#A1A1AA"),
    "faint": ("#A1A1AA", "#6B6B73"),
    "strong": ("#18181B", "#E8E8EB"),
    "primary": ("#4F46E5", "#818CF8"),
    "danger": ("#DC2626", "#F87171"),
    "on_primary": ("#FFFFFF", "#FFFFFF"),
}

_MONO_TONES = {
    "muted": ("#404040", "#B8B8B8"),
    "faint": ("#8A8A8A", "#6E6E6E"),
    "strong": ("#000000", "#FFFFFF"),
    "primary": ("#000000", "#FFFFFF"),
    "danger": ("#000000", "#FFFFFF"),
    "on_primary": ("#FFFFFF", "#000000"),
}

_TONES = dict(_DEFAULT_TONES)
_mono_active = False
_active_logo_colors: tuple[tuple[str, str], tuple[str, str]] | None = None
_icon_registry: list[tuple[ctk.CTkImage, str, str]] = []
_logo_registry: list[ctk.CTkImage] = []
_last_tk_root_id: int | None = None


def _ensure_tk_session() -> None:
    """Clear cached PhotoImages if the underlying Tk interpreter was destroyed and recreated."""
    global _last_tk_root_id
    import tkinter as tk
    root = getattr(tk, "_default_root", None)
    root_id = id(root.tk) if root is not None and hasattr(root, "tk") else None
    if root_id is not None and _last_tk_root_id is not None and root_id != _last_tk_root_id:
        for img, _, _ in _icon_registry:
            img._scaled_light_photo_images.clear()
            img._scaled_dark_photo_images.clear()
            img._configure_callback_list.clear()
        for logo in _logo_registry:
            logo._scaled_light_photo_images.clear()
            logo._scaled_dark_photo_images.clear()
            logo._configure_callback_list.clear()
    if root_id is not None:
        _last_tk_root_id = root_id


def asset_path(name: str) -> Path:
    """Return a bundled asset path in source and packaged builds."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return root / "assets" / name


def _draw_mark_image(badge: tuple[int, int, int, int], page: tuple[int, int, int, int],
                     fold_color: tuple[int, int, int, int], size: tuple[int, int]) -> Image.Image:
    canvas = 1024
    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((0, 0, canvas - 1, canvas - 1), radius=230, fill=badge)
    left, top, right, bottom, fold = 262, 176, 762, 848, 150
    draw.polygon(
        [(left, top), (right - fold, top), (right, top + fold), (right, bottom), (left, bottom)],
        fill=page,
    )
    draw.polygon([(right - fold, top), (right - fold, top + fold), (right, top + fold)], fill=fold_color)
    cx, cy = (left + right) // 2, 470
    draw.ellipse((cx - 78, cy - 78, cx + 78, cy + 78), fill=badge)
    draw.polygon([(cx - 44, cy + 30), (cx + 44, cy + 30), (cx + 70, cy + 230), (cx - 70, cy + 230)], fill=badge)
    draw.rounded_rectangle((left + 90, 752, right - 90, 784), radius=16, fill=fold_color)
    return img.resize(size, Image.Resampling.LANCZOS)


@lru_cache(maxsize=1)
def _brand_logos() -> tuple[Image.Image, Image.Image, Image.Image]:
    """Return (default_logo, mono_light_logo, mono_dark_logo) at identical dimensions."""
    default_img = Image.open(asset_path("notes.png")).convert("RGBA")
    mono_light = _draw_mark_image((0, 0, 0, 255), (255, 255, 255, 255), (180, 180, 180, 255), default_img.size)
    mono_dark = _draw_mark_image((255, 255, 255, 255), (0, 0, 0, 255), (110, 110, 110, 255), default_img.size)
    return default_img, mono_light, mono_dark


def _hex_to_rgba(hex_color: str) -> tuple[int, int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return (79, 70, 229, 255)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16), 255)


def _blend_rgba(c1: tuple[int, int, int, int], c2: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
        255,
    )


@lru_cache(maxsize=32)
def _tinted_brand_logos(
    light_primary: str,
    light_on_primary: str,
    dark_primary: str,
    dark_on_primary: str,
) -> tuple[Image.Image, Image.Image]:
    """Render tinted brand logo variants for light and dark appearance modes."""
    default_img = _brand_logos()[0]
    lp = _hex_to_rgba(light_primary)
    lon = _hex_to_rgba(light_on_primary)
    lfold = _blend_rgba(lon, lp, 0.28)
    dp = _hex_to_rgba(dark_primary)
    don = _hex_to_rgba(dark_on_primary)
    dfold = _blend_rgba(don, dp, 0.28)
    light_logo = _draw_mark_image(lp, lon, lfold, default_img.size)
    dark_logo = _draw_mark_image(dp, don, dfold, default_img.size)
    return light_logo, dark_logo


def logo_image(size: int) -> ctk.CTkImage:
    """Return the Secure Notes brand mark scaled for CustomTkinter."""
    _ensure_tk_session()
    return _cached_logo_image(size)


@lru_cache(maxsize=16)
def _cached_logo_image(size: int) -> ctk.CTkImage:
    default_img, mono_light, mono_dark = _brand_logos()
    if _mono_active:
        light_img, dark_img = mono_light, mono_dark
    elif _active_logo_colors is not None:
        (lp, lon), (dp, don) = _active_logo_colors
        light_img, dark_img = _tinted_brand_logos(lp, lon, dp, don)
    else:
        light_img, dark_img = default_img, default_img
    img = ctk.CTkImage(
        light_image=light_img,
        dark_image=dark_img,
        size=(size, size),
    )
    _logo_registry.append(img)
    return img


class _Pen:
    """Tiny helper that maps 24-grid coordinates to the supersampled canvas."""

    def __init__(self, color: str):
        self.scale = _STORE_SIZE * _SUPERSAMPLE / _GRID
        self.image = Image.new("RGBA", (_STORE_SIZE * _SUPERSAMPLE,) * 2, (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)
        self.color = color
        self.width = max(1, round(_STROKE * self.scale))

    def _p(self, points):
        return [(x * self.scale, y * self.scale) for x, y in points]

    def line(self, *points, closed: bool = False) -> None:
        pts = self._p(points)
        if closed:
            pts.append(pts[0])
        self.draw.line(pts, fill=self.color, width=self.width, joint="curve")
        radius = self.width / 2
        for x, y in pts:
            self.draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=self.color)

    def circle(self, cx: float, cy: float, r: float, fill: bool = False) -> None:
        box = self._p([(cx - r, cy - r), (cx + r, cy + r)])
        if fill:
            self.draw.ellipse(box, fill=self.color)
        else:
            self.draw.ellipse(box, outline=self.color, width=self.width)

    def rect(self, x0: float, y0: float, x1: float, y1: float, radius: float = 2) -> None:
        self.draw.rounded_rectangle(self._p([(x0, y0), (x1, y1)]), radius=radius * self.scale,
                                    outline=self.color, width=self.width)

    def arc(self, x0: float, y0: float, x1: float, y1: float, start: float, end: float) -> None:
        self.draw.arc(self._p([(x0, y0), (x1, y1)]), start, end, fill=self.color, width=self.width)

    def pie(self, x0: float, y0: float, x1: float, y1: float, start: float, end: float) -> None:
        self.draw.pieslice(self._p([(x0, y0), (x1, y1)]), start, end, fill=self.color)

    def result(self) -> Image.Image:
        return self.image.resize((_STORE_SIZE, _STORE_SIZE), Image.Resampling.LANCZOS)


def _folder(pen: _Pen) -> None:
    pen.line((3, 7), (3, 18), (4, 19), (20, 19), (21, 18), (21, 9), (20, 8),
             (11.5, 8), (9.5, 5.5), (4, 5.5), (3, 6.5), closed=True)


def _page(pen: _Pen) -> None:
    pen.line((14, 3), (6.5, 3), (5.5, 4), (5.5, 20), (6.5, 21), (17.5, 21), (18.5, 20), (18.5, 7.5),
             closed=True)
    pen.line((14, 3), (14, 7.5), (18.5, 7.5))


def _gear(pen: _Pen) -> None:
    points = []
    for tooth in range(8):
        base = math.radians(tooth * 45)
        for offset, radius in ((-15, 6.6), (-9, 9.2), (9, 9.2), (15, 6.6)):
            angle = base + math.radians(offset)
            points.append((12 + radius * math.cos(angle), 12 + radius * math.sin(angle)))
    pen.line(*points, closed=True)
    pen.circle(12, 12, 2.8)


@lru_cache(maxsize=256)
def _draw(name: str, color: str) -> Image.Image:
    pen = _Pen(color)
    if name == "chevron_right":
        pen.line((9.5, 6), (15.5, 12), (9.5, 18))
    elif name == "chevron_down":
        pen.line((6, 9.5), (12, 15.5), (18, 9.5))
    elif name == "folder":
        _folder(pen)
    elif name == "folder_plus":
        _folder(pen)
        pen.line((12, 11), (12, 16.5))
        pen.line((9.25, 13.75), (14.75, 13.75))
    elif name == "note":
        _page(pen)
        pen.line((9, 12.5), (15, 12.5))
        pen.line((9, 16.5), (13.5, 16.5))
    elif name == "note_plus":
        _page(pen)
        pen.line((12, 11), (12, 17.5))
        pen.line((8.75, 14.25), (15.25, 14.25))
    elif name == "plus":
        pen.line((12, 5), (12, 19))
        pen.line((5, 12), (19, 12))
    elif name == "search":
        pen.circle(10.5, 10.5, 6.5)
        pen.line((15.5, 15.5), (20, 20))
    elif name == "settings":
        _gear(pen)
    elif name == "trash":
        pen.line((4, 6.5), (20, 6.5))
        pen.line((9, 6.5), (9, 4.5), (10, 3.5), (14, 3.5), (15, 4.5), (15, 6.5))
        pen.line((6, 6.5), (7, 19.5), (8, 20.5), (16, 20.5), (17, 19.5), (18, 6.5))
        pen.line((10, 10.5), (10, 16.5))
        pen.line((14, 10.5), (14, 16.5))
    elif name == "lock":
        pen.rect(4.5, 10.5, 19.5, 21, radius=2.2)
        pen.line((8, 10.5), (8, 7.5))
        pen.line((16, 10.5), (16, 7.5))
        pen.arc(8, 3.5, 16, 11.5, 180, 360)
        pen.circle(12, 15.75, 1.1, fill=True)
    elif name == "eye":
        pen.arc(2, 5, 22, 25, 205, 335)
        pen.arc(2, -1, 22, 19, 25, 155)
        pen.circle(12, 12, 3)
    elif name == "eye_off":
        pen.arc(2, 5, 22, 25, 205, 335)
        pen.arc(2, -1, 22, 19, 25, 155)
        pen.circle(12, 12, 3)
        pen.line((4, 4), (20, 20))
    elif name == "arrow_left":
        pen.line((19, 12), (5, 12))
        pen.line((11, 6), (5, 12), (11, 18))
    elif name == "arrow_right":
        pen.line((5, 12), (19, 12))
        pen.line((13, 6), (19, 12), (13, 18))
    elif name == "panel_right":
        pen.rect(3, 4, 21, 20, radius=2.5)
        pen.line((15, 4.5), (15, 19.5))
    elif name == "book":
        pen.line((12, 6.5), (12, 19.5))
        pen.line((12, 6.5), (9.5, 5), (4, 5), (3, 6), (3, 18), (4, 19), (9.5, 19), (12, 20))
        pen.line((12, 6.5), (14.5, 5), (20, 5), (21, 6), (21, 18), (20, 19), (14.5, 19), (12, 20))
    elif name == "edit":
        pen.line((16.5, 3.5), (20.5, 7.5), (8, 20), (3.5, 20.5), (4, 16), closed=True)
        pen.line((14, 6), (18, 10))
    elif name == "theme":
        pen.circle(12, 12, 8.5)
        pen.pie(3.5, 3.5, 20.5, 20.5, 90, 270)
    elif name == "palette":
        pen.arc(3.5, 3.5, 20.5, 20.5, 110, 385)
        pen.arc(11.5, 12.5, 20.5, 20.5, 295, 115)
        pen.line((13.0, 19.8), (11.5, 17.0), (14.5, 13.8), (20.2, 13.2))
        pen.circle(8.2, 10.2, 1.15, fill=True)
        pen.circle(11.6, 7.6, 1.15, fill=True)
        pen.circle(15.6, 9.2, 1.15, fill=True)
    elif name == "refresh":
        pen.arc(4.5, 4.5, 19.5, 19.5, 45, 330)
        pen.line((18.5, 4.6), (18.5, 8.3), (14.8, 8.3))
    elif name == "import":
        pen.line((4, 15), (4, 19), (5, 20), (19, 20), (20, 19), (20, 15))
        pen.line((12, 4), (12, 15))
        pen.line((7.5, 10.5), (12, 15), (16.5, 10.5))
    elif name == "export":
        pen.line((4, 15), (4, 19), (5, 20), (19, 20), (20, 19), (20, 15))
        pen.line((12, 15), (12, 4))
        pen.line((7.5, 8.5), (12, 4), (16.5, 8.5))
    elif name == "image":
        pen.rect(3.5, 4.5, 20.5, 19.5, radius=2.2)
        pen.circle(8.5, 9.2, 1.5)
        pen.line((4.5, 18.5), (10.5, 12.5), (14, 16), (16.5, 13.5), (19.5, 16.5))
    elif name == "copy":
        pen.rect(8.5, 8.5, 20, 20, radius=2.0)
        pen.line((5.5, 15.5), (4.5, 15.5), (4, 15), (4, 5), (5, 4), (15, 4), (15.5, 4.5), (15.5, 5.5))
    elif name == "zoom_in":
        pen.circle(10.5, 10.5, 6.5)
        pen.line((15.5, 15.5), (20, 20))
        pen.line((10.5, 7.5), (10.5, 13.5))
        pen.line((7.5, 10.5), (13.5, 10.5))
    elif name == "zoom_out":
        pen.circle(10.5, 10.5, 6.5)
        pen.line((15.5, 15.5), (20, 20))
        pen.line((7.5, 10.5), (13.5, 10.5))
    elif name == "rotate_ccw":
        pen.arc(4.5, 4.5, 19.5, 19.5, 230, 500)
        pen.line((5.5, 4.5), (5.5, 9.0), (10.0, 9.0))
    elif name == "rotate_cw":
        pen.arc(4.5, 4.5, 19.5, 19.5, 40, 310)
        pen.line((18.5, 4.5), (18.5, 9.0), (14.0, 9.0))
    elif name == "crop":
        pen.line((6.5, 3), (6.5, 16.5), (7.5, 17.5), (21, 17.5))
        pen.line((3, 6.5), (16.5, 6.5), (17.5, 7.5), (17.5, 21))
    elif name == "undo":
        pen.line((9, 6), (4.5, 10.5), (9, 15))
        pen.line((5, 10.5), (14.5, 10.5), (17.5, 11.5), (19, 14), (18.5, 17), (16, 18.5), (12, 18.5))
    elif name == "maximize":
        pen.line((4, 9), (4, 5), (5, 4), (9, 4))
        pen.line((15, 4), (19, 4), (20, 5), (20, 9))
        pen.line((20, 15), (20, 19), (19, 20), (15, 20))
        pen.line((9, 20), (5, 20), (4, 19), (4, 15))
    elif name == "history":
        pen.circle(12, 12, 8.5)
        pen.line((12, 7.5), (12, 12.2), (15.5, 14.5))
    elif name == "reset":
        pen.line((5.5, 5.5), (5.5, 18.5))
        pen.line((18, 6), (10.5, 12), (18, 18), closed=True)
    elif name == "capsule":
        pen.line((6, 3.5), (18, 3.5))
        pen.line((6, 20.5), (18, 20.5))
        pen.line((7.5, 3.5), (7.5, 7.5), (12, 12), (16.5, 7.5), (16.5, 3.5))
        pen.line((7.5, 20.5), (7.5, 16.5), (12, 12), (16.5, 16.5), (16.5, 20.5))
    elif name == "sticky":
        pen.line((5, 4), (19, 4), (20, 5), (20, 14.5), (14.5, 20), (5, 20), (4, 19), (4, 5), closed=True)
        pen.line((14.5, 20), (14.5, 15.5), (15.5, 14.5), (20, 14.5))
        pen.line((8, 9), (16, 9))
        pen.line((8, 12.5), (13, 12.5))
    elif name == "pin":
        pen.line((9, 4), (15, 4))
        pen.line((10, 4), (9.5, 10), (6.5, 13), (17.5, 13), (14.5, 10), (14, 4))
        pen.line((12, 13), (12, 20.5))
    elif name == "filter":
        pen.line((3.5, 5), (20.5, 5), (14, 12.5), (14, 19.5), (10, 17.5), (10, 12.5), closed=True)
    elif name == "graph":
        pen.line((6, 17), (12, 7))
        pen.line((12, 7), (18, 15))
        pen.line((6, 17), (18, 15))
        pen.circle(12, 7, 2.3, fill=True)
        pen.circle(6, 17, 2.3, fill=True)
        pen.circle(18, 15, 2.3, fill=True)
    elif name == "close":
        pen.line((6, 6), (18, 18))
        pen.line((18, 6), (6, 18))
    elif name == "help":
        pen.circle(12, 12, 9)
        pen.arc(9.2, 7.2, 14.8, 12.2, 190, 45)
        pen.line((14.6, 10.2), (12, 12.6), (12, 14.0))
        pen.circle(12, 17.0, 0.9, fill=True)
    else:
        raise ValueError(f"Unknown icon: {name}")
    return pen.result()


def icon_image(name: str, size: int = 18, tone: str = "muted") -> ctk.CTkImage:
    """Return a cached, theme-aware line icon."""
    _ensure_tk_session()
    return _cached_icon_image(name, size, tone)


@lru_cache(maxsize=256)
def _cached_icon_image(name: str, size: int = 18, tone: str = "muted") -> ctk.CTkImage:
    light, dark = _TONES[tone]
    img = ctk.CTkImage(light_image=_draw(name, light), dark_image=_draw(name, dark), size=(size, size))
    _icon_registry.append((img, name, tone))
    return img


def _safe_configure_ctk_image(img: ctk.CTkImage, light_img: Image.Image, dark_img: Image.Image) -> None:
    import tkinter as tk
    # Keep previous PhotoImages referenced until live widgets switch to the new image,
    # so Tk never deletes an active "pyimageN" while a label/button still references it.
    old_photos = (
        list(img._scaled_light_photo_images.values())
        + list(img._scaled_dark_photo_images.values())
    )
    img._light_image = light_img
    img._dark_image = dark_img
    img._scaled_light_photo_images = {}
    img._scaled_dark_photo_images = {}
    img._check_images()

    if getattr(tk, "_default_root", None) is None:
        img._configure_callback_list.clear()
        return

    alive_callbacks = []
    for callback in list(img._configure_callback_list):
        owner = getattr(callback, "__self__", None)
        if owner is not None:
            try:
                if not owner.winfo_exists():
                    continue
            except Exception:
                continue
        try:
            callback()
            alive_callbacks.append(callback)
        except (RuntimeError, tk.TclError):
            continue
    img._configure_callback_list[:] = alive_callbacks
    del old_photos


def sync_brand_palette(
    is_mono: bool = False,
    *,
    tones: dict[str, tuple[str, str]] | None = None,
    logo_colors: tuple[tuple[str, str], tuple[str, str]] | None = None,
) -> None:
    """Switch cached brand icons and logos to the active theme palette."""
    global _mono_active, _active_logo_colors
    _mono_active = is_mono
    _active_logo_colors = None if is_mono else logo_colors
    if tones is not None:
        _TONES.update(tones)
    else:
        _TONES.update(_MONO_TONES if is_mono else _DEFAULT_TONES)
    for img, name, tone in _icon_registry:
        light, dark = _TONES[tone]
        _safe_configure_ctk_image(img, _draw(name, light), _draw(name, dark))
    if _logo_registry:
        default_img, mono_light, mono_dark = _brand_logos()
        if is_mono:
            light_logo, dark_logo = mono_light, mono_dark
        elif logo_colors is not None:
            (lp, lon), (dp, don) = logo_colors
            light_logo, dark_logo = _tinted_brand_logos(lp, lon, dp, don)
        else:
            light_logo, dark_logo = default_img, default_img
        for logo in _logo_registry:
            _safe_configure_ctk_image(logo, light_logo, dark_logo)
