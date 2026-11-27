"""Centralized design tokens and colour-theme palettes for Secure Notes.

Every token on :class:`Colors` is a 2-element ``[light, dark]`` list so
CustomTkinter widgets switch between Light and Dark appearance modes
automatically. Selecting a built-in theme or applying a custom colour palette
mutates those ``[light, dark]`` pairs in-place and repaints all widgets
without disturbing the Light / Dark toggle.
"""

from __future__ import annotations

import colorsys
from typing import Callable, Mapping, Sequence

import customtkinter as ctk
from customtkinter.windows.widgets.appearance_mode import AppearanceModeTracker

import app.core.config as cf
from .brand import sync_brand_palette

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Cascadia Mono"

BUILTIN_COLOR_THEMES = (
    "default",
    "monochrome",
    "nord",
    "catppuccin",
    "rose_pine",
    "gruvbox",
    "solarized",
    "forest",
)
COLOR_THEMES = (*BUILTIN_COLOR_THEMES, "custom")
COLOR_THEME_LABELS = (
    "Default",
    "Monochrome",
    "Nord",
    "Catppuccin",
    "Rosé Pine",
    "Gruvbox",
    "Solarized",
    "Forest",
    "Custom",
)

_THEME_LABEL_MAP = dict(zip(COLOR_THEMES, COLOR_THEME_LABELS))

_DEFAULT_PALETTE: dict[str, tuple[str, str]] = {
    # Surfaces
    "bg": ("#FFFFFF", "#161618"),
    "sidebar": ("#F7F7F8", "#1C1C1F"),
    "card": ("#FFFFFF", "#202024"),
    "input_bg": ("#FFFFFF", "#232327"),
    "hover": ("#ECECEF", "#26262B"),
    "active": ("#E6E6EA", "#2A2A30"),
    "selected": ("#E3E6FC", "#2C2E4A"),
    "border": ("#E4E4E7", "#2C2C32"),
    "guide": ("#DCDCE0", "#34343A"),

    # Text
    "text": ("#18181B", "#E8E8EB"),
    "text_sub": ("#71717A", "#8E8E96"),
    "text_faint": ("#A1A1AA", "#5E5E66"),
    "on_primary": ("#FFFFFF", "#FFFFFF"),

    # Accents
    "primary": ("#4F46E5", "#6366F1"),
    "primary_hover": ("#4338CA", "#5558E3"),
    "danger": ("#DC2626", "#E5484D"),
    "danger_hover": ("#B91C1C", "#C93A3F"),
    "error": ("#DC2626", "#F87171"),
    "success": ("#15803D", "#4ADE80"),
    "code": ("#0F766E", "#5EEAD4"),
    "code_bg": ("#F3F4F6", "#1E1E24"),
    "highlight": ("#FEF08A", "#6B5A12"),
    "quote_bg": ("#F8F8FA", "#1B1B20"),
    "table_header_bg": ("#F1F2F6", "#23232A"),
    "table_row_bg": ("#FAFAFB", "#1A1A20"),
    "selection": ("#C7D2FE", "#3B3F7A"),
}

_MONO_PALETTE: dict[str, tuple[str, str]] = {
    # Surfaces
    "bg": ("#FFFFFF", "#000000"),
    "sidebar": ("#FAFAFA", "#080808"),
    "card": ("#FFFFFF", "#0C0C0C"),
    "input_bg": ("#FFFFFF", "#0C0C0C"),
    "hover": ("#F0F0F0", "#171717"),
    "active": ("#E6E6E6", "#1F1F1F"),
    "selected": ("#DCDCDC", "#292929"),
    "border": ("#E0E0E0", "#242424"),
    "guide": ("#D6D6D6", "#262626"),

    # Text
    "text": ("#000000", "#FFFFFF"),
    "text_sub": ("#525252", "#A3A3A3"),
    "text_faint": ("#8A8A8A", "#666666"),
    "on_primary": ("#FFFFFF", "#000000"),

    # Accents (strictly monochrome)
    "primary": ("#000000", "#FFFFFF"),
    "primary_hover": ("#262626", "#D9D9D9"),
    "danger": ("#000000", "#FFFFFF"),
    "danger_hover": ("#262626", "#D9D9D9"),
    "error": ("#000000", "#FFFFFF"),
    "success": ("#262626", "#D4D4D4"),
    "code": ("#171717", "#F0F0F0"),
    "code_bg": ("#F2F2F2", "#121212"),
    "highlight": ("#E0E0E0", "#333333"),
    "quote_bg": ("#F7F7F7", "#0D0D0D"),
    "table_header_bg": ("#EFEFEF", "#141414"),
    "table_row_bg": ("#F9F9F9", "#0A0A0A"),
    "selection": ("#D4D4D4", "#383838"),
}

_NORD_PALETTE: dict[str, tuple[str, str]] = {
    "bg": ("#ECEFF4", "#2E3440"),
    "sidebar": ("#E5E9F0", "#272C36"),
    "card": ("#F5F7FA", "#353C4A"),
    "input_bg": ("#FFFFFF", "#3B4252"),
    "hover": ("#D8DEE9", "#3E4656"),
    "active": ("#CFD6E3", "#434C5E"),
    "selected": ("#D3DFEC", "#3A4B61"),
    "border": ("#CFD6E3", "#434C5E"),
    "guide": ("#C4CCD9", "#4C566A"),
    "text": ("#2E3440", "#ECEFF4"),
    "text_sub": ("#4C566A", "#A6B1C2"),
    "text_faint": ("#7B88A1", "#6E7B91"),
    "on_primary": ("#FFFFFF", "#1F242D"),
    "primary": ("#5E81AC", "#88C0D0"),
    "primary_hover": ("#4C6E99", "#75B2C4"),
    "danger": ("#BF616A", "#BF616A"),
    "danger_hover": ("#A64E57", "#A94E57"),
    "error": ("#BF616A", "#D07079"),
    "success": ("#4F8A5B", "#A3BE8C"),
    "code": ("#2E7D87", "#8FBCBB"),
    "code_bg": ("#E5E9F0", "#272C36"),
    "highlight": ("#F3E2B3", "#5E5233"),
    "quote_bg": ("#E5E9F0", "#292F3A"),
    "table_header_bg": ("#DCE2EC", "#384050"),
    "table_row_bg": ("#F2F5F9", "#313744"),
    "selection": ("#B9CDE2", "#465B75"),
}

_CATPPUCCIN_PALETTE: dict[str, tuple[str, str]] = {
    "bg": ("#EFF1F5", "#1E1E2E"),
    "sidebar": ("#E6E9EF", "#181825"),
    "card": ("#F7F8FB", "#242437"),
    "input_bg": ("#FFFFFF", "#28283D"),
    "hover": ("#DCE0E8", "#2F2F46"),
    "active": ("#D2D7E1", "#363650"),
    "selected": ("#E4D8FA", "#382E54"),
    "border": ("#CCD0DA", "#313244"),
    "guide": ("#BCC0CC", "#45475A"),
    "text": ("#4C4F69", "#CDD6F4"),
    "text_sub": ("#6C6F85", "#A6ADC8"),
    "text_faint": ("#8C8FA1", "#6C7086"),
    "on_primary": ("#FFFFFF", "#181825"),
    "primary": ("#8839EF", "#CBA6F7"),
    "primary_hover": ("#7328D9", "#B98EF2"),
    "danger": ("#D20F39", "#F38BA8"),
    "danger_hover": ("#B50D31", "#E66E90"),
    "error": ("#D20F39", "#F38BA8"),
    "success": ("#40A02B", "#A6E3A1"),
    "code": ("#179299", "#94E2D5"),
    "code_bg": ("#E6E9EF", "#181825"),
    "highlight": ("#F5E0A3", "#594E2F"),
    "quote_bg": ("#E8EBF2", "#1B1B29"),
    "table_header_bg": ("#DCE0E8", "#26263A"),
    "table_row_bg": ("#F4F5F9", "#212133"),
    "selection": ("#D6C2F7", "#493B6E"),
}

_ROSE_PINE_PALETTE: dict[str, tuple[str, str]] = {
    "bg": ("#FAF4ED", "#191724"),
    "sidebar": ("#F2E9E1", "#1F1D2E"),
    "card": ("#FFFAF3", "#232136"),
    "input_bg": ("#FFFAF3", "#26233A"),
    "hover": ("#EAE0D7", "#2D2A44"),
    "active": ("#E1D5CA", "#35314F"),
    "selected": ("#F0DCE0", "#3E2D45"),
    "border": ("#DFDAD9", "#34314A"),
    "guide": ("#CECACD", "#403D52"),
    "text": ("#575279", "#E0DEF4"),
    "text_sub": ("#797593", "#908CAA"),
    "text_faint": ("#9893A5", "#6E6A86"),
    "on_primary": ("#FFFFFF", "#191724"),
    "primary": ("#B4637A", "#EBBCBA"),
    "primary_hover": ("#9E5066", "#E0A6A3"),
    "danger": ("#B4637A", "#EB6F92"),
    "danger_hover": ("#9B4D63", "#DC547B"),
    "error": ("#B4637A", "#EB6F92"),
    "success": ("#286983", "#9CCFD8"),
    "code": ("#56949F", "#9CCFD8"),
    "code_bg": ("#F2E9E1", "#1F1D2E"),
    "highlight": ("#F5DEB3", "#5C4C2E"),
    "quote_bg": ("#F4ECE4", "#1D1B2B"),
    "table_header_bg": ("#EDE3DA", "#28253E"),
    "table_row_bg": ("#FDF8F2", "#1D1B2A"),
    "selection": ("#E8CDD4", "#4B3552"),
}

_GRUVBOX_PALETTE: dict[str, tuple[str, str]] = {
    "bg": ("#FBF1C7", "#282828"),
    "sidebar": ("#F2E5BC", "#1D2021"),
    "card": ("#FFF8DC", "#32302F"),
    "input_bg": ("#FFF9E4", "#363331"),
    "hover": ("#EBDBB2", "#3C3836"),
    "active": ("#E0CE9E", "#46413E"),
    "selected": ("#F2D5B6", "#4E3929"),
    "border": ("#D5C4A1", "#443F3C"),
    "guide": ("#BDAE93", "#504945"),
    "text": ("#3C3836", "#EBDBB2"),
    "text_sub": ("#665C54", "#BDAE93"),
    "text_faint": ("#928374", "#928374"),
    "on_primary": ("#FFF8DC", "#1D2021"),
    "primary": ("#AF3A03", "#FE8019"),
    "primary_hover": ("#943002", "#E56B0A"),
    "danger": ("#9D0006", "#FB4934"),
    "danger_hover": ("#7F0005", "#E03420"),
    "error": ("#CC241D", "#FB4934"),
    "success": ("#79740E", "#B8BB26"),
    "code": ("#427B58", "#8EC07C"),
    "code_bg": ("#F2E5BC", "#1D2021"),
    "highlight": ("#F5D67B", "#66511A"),
    "quote_bg": ("#F5E9C2", "#222222"),
    "table_header_bg": ("#EBDBB2", "#353230"),
    "table_row_bg": ("#FDF5D4", "#2D2B2A"),
    "selection": ("#E8C49B", "#5E432C"),
}

_SOLARIZED_PALETTE: dict[str, tuple[str, str]] = {
    "bg": ("#FDF6E3", "#002B36"),
    "sidebar": ("#EEE8D5", "#073642"),
    "card": ("#FFFBF0", "#093D4A"),
    "input_bg": ("#FFFDF5", "#0A4250"),
    "hover": ("#E6DFCB", "#0E4B5A"),
    "active": ("#DDD5BF", "#145566"),
    "selected": ("#D5E5EE", "#104C66"),
    "border": ("#D9D2BE", "#144C5A"),
    "guide": ("#C7C0AC", "#1F5C6B"),
    "text": ("#073642", "#EEE8D5"),
    "text_sub": ("#586E75", "#93A1A1"),
    "text_faint": ("#839496", "#657B83"),
    "on_primary": ("#FFFFFF", "#FFFFFF"),
    "primary": ("#268BD2", "#268BD2"),
    "primary_hover": ("#1D76B5", "#3A9BE0"),
    "danger": ("#DC322F", "#DC322F"),
    "danger_hover": ("#BE2421", "#C22724"),
    "error": ("#DC322F", "#EA524F"),
    "success": ("#859900", "#859900"),
    "code": ("#2AA198", "#2AA198"),
    "code_bg": ("#EEE8D5", "#073642"),
    "highlight": ("#F2DF95", "#574C16"),
    "quote_bg": ("#F5EEDB", "#04313C"),
    "table_header_bg": ("#E8E1CE", "#0B404E"),
    "table_row_bg": ("#FAF3DF", "#04303B"),
    "selection": ("#C4DDF0", "#165773"),
}

_FOREST_PALETTE: dict[str, tuple[str, str]] = {
    "bg": ("#F7F9F6", "#131A16"),
    "sidebar": ("#EDF2EC", "#18211C"),
    "card": ("#FFFFFF", "#1D2822"),
    "input_bg": ("#FFFFFF", "#202C25"),
    "hover": ("#E2EAE0", "#25342C"),
    "active": ("#D6E1D4", "#2C3E34"),
    "selected": ("#D6EBDF", "#1E3E2E"),
    "border": ("#D2DDD0", "#293930"),
    "guide": ("#C1CFC0", "#34473D"),
    "text": ("#1B2A22", "#E5EFE8"),
    "text_sub": ("#4F6558", "#95AD9E"),
    "text_faint": ("#7E9486", "#61786A"),
    "on_primary": ("#FFFFFF", "#0E1712"),
    "primary": ("#2D6A4F", "#52B788"),
    "primary_hover": ("#23553F", "#40A476"),
    "danger": ("#C93B3B", "#E06C75"),
    "danger_hover": ("#AD2D2D", "#CC5660"),
    "error": ("#C93B3B", "#F07178"),
    "success": ("#2D6A4F", "#74C69D"),
    "code": ("#1D7A74", "#64DFDF"),
    "code_bg": ("#EAF0E9", "#19231E"),
    "highlight": ("#EFE4A2", "#4F4B1F"),
    "quote_bg": ("#EFF4EE", "#161F1A"),
    "table_header_bg": ("#E3EBE1", "#212E27"),
    "table_row_bg": ("#F4F7F3", "#17201B"),
    "selection": ("#C2E2D0", "#27503B"),
}

_BUILTIN_PALETTES: dict[str, dict[str, tuple[str, str]]] = {
    "default": _DEFAULT_PALETTE,
    "monochrome": _MONO_PALETTE,
    "nord": _NORD_PALETTE,
    "catppuccin": _CATPPUCCIN_PALETTE,
    "rose_pine": _ROSE_PINE_PALETTE,
    "gruvbox": _GRUVBOX_PALETTE,
    "solarized": _SOLARIZED_PALETTE,
    "forest": _FOREST_PALETTE,
}

_THEME_CLUSTER_COLORS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "default": (
        ("#4F46E5", "#0D9488", "#D97706", "#E11D48", "#7C3AED", "#2563EB", "#16A34A", "#EA580C"),
        ("#818CF8", "#2DD4BF", "#FBBF24", "#FB7185", "#A78BFA", "#60A5FA", "#4ADE80", "#FB923C"),
    ),
    "monochrome": (
        ("#18181B", "#3F3F46", "#52525B", "#71717A"),
        ("#F4F4F5", "#D4D4D8", "#A1A1AA", "#71717A"),
    ),
    "nord": (
        ("#5E81AC", "#2E7D87", "#BF616A", "#B48EAD", "#4F8A5B", "#D08770", "#4C6E99", "#81A1C1"),
        ("#88C0D0", "#8FBCBB", "#EBCB8B", "#B48EAD", "#A3BE8C", "#D08770", "#81A1C1", "#BF616A"),
    ),
    "catppuccin": (
        ("#8839EF", "#179299", "#FE640B", "#D20F39", "#1E66F5", "#40A02B", "#EA76CB", "#DF8E1D"),
        ("#CBA6F7", "#94E2D5", "#FAB387", "#F38BA8", "#89B4FA", "#A6E3A1", "#F5C2E7", "#F9E2AF"),
    ),
    "rose_pine": (
        ("#B4637A", "#286983", "#EA9D34", "#907AA9", "#56949F", "#D7827E", "#6E6A86", "#575279"),
        ("#EBBCBA", "#9CCFD8", "#F6C177", "#C4A7E7", "#31748F", "#EB6F92", "#908CAA", "#E0DEF4"),
    ),
    "gruvbox": (
        ("#AF3A03", "#427B58", "#B57614", "#9D0006", "#076678", "#8F3F71", "#79740E", "#D65D0E"),
        ("#FE8019", "#8EC07C", "#FABD2F", "#FB4934", "#83A598", "#D3869B", "#B8BB26", "#D79921"),
    ),
    "solarized": (
        ("#268BD2", "#2AA198", "#B58900", "#DC322F", "#6C71C4", "#859900", "#D33682", "#CB4B16"),
        ("#268BD2", "#2AA198", "#B58900", "#EA524F", "#818CF8", "#859900", "#EC4899", "#CB4B16"),
    ),
    "forest": (
        ("#2D6A4F", "#1D7A74", "#B6732E", "#C93B3B", "#40916C", "#3B7A9E", "#6B8E23", "#7F5539"),
        ("#52B788", "#64DFDF", "#E9C46A", "#F07178", "#74C69D", "#72B5D8", "#95D5B2", "#F4A261"),
    ),
}

# ---------------------------------------------------------------------------
# Color utilities & custom palette engine
# ---------------------------------------------------------------------------

CUSTOM_PALETTE_ROLES: tuple[tuple[str, str], ...] = (
    ("bg", "Background"),
    ("sidebar", "Sidebar"),
    ("card", "Surface"),
    ("primary", "Accent"),
    ("text", "Text"),
    ("code", "Code"),
)

DEFAULT_CUSTOM_LIGHT_SEED: dict[str, str] = {
    "bg": "#F8FAFC",
    "sidebar": "#EEF2F7",
    "card": "#FFFFFF",
    "primary": "#2563EB",
    "text": "#0F172A",
    "code": "#0D9488",
}

DEFAULT_CUSTOM_DARK_SEED: dict[str, str] = {
    "bg": "#111827",
    "sidebar": "#161F30",
    "card": "#1E293B",
    "primary": "#60A5FA",
    "text": "#F1F5F9",
    "code": "#2DD4BF",
}

CURATED_COLOR_PALETTES: tuple[dict[str, object], ...] = (
    {
        "name": "Tokyo Night",
        "light": {
            "bg": "#D5D6DB",
            "sidebar": "#CBCCD1",
            "card": "#E4E5EA",
            "primary": "#34548A",
            "text": "#343B58",
            "code": "#166775",
        },
        "dark": {
            "bg": "#1A1B26",
            "sidebar": "#16161E",
            "card": "#24283B",
            "primary": "#7AA2F7",
            "text": "#C0CAF5",
            "code": "#7DCFFF",
        },
    },
    {
        "name": "Dracula",
        "light": {
            "bg": "#F8F8F2",
            "sidebar": "#EFEFF5",
            "card": "#FFFFFF",
            "primary": "#7C3AED",
            "text": "#282A36",
            "code": "#0F8B6D",
        },
        "dark": {
            "bg": "#282A36",
            "sidebar": "#21222C",
            "card": "#303341",
            "primary": "#BD93F9",
            "text": "#F8F8F2",
            "code": "#50FA7B",
        },
    },
    {
        "name": "Everforest",
        "light": {
            "bg": "#FDF6E3",
            "sidebar": "#F4F0D9",
            "card": "#FFFBEF",
            "primary": "#708040",
            "text": "#5C6A72",
            "code": "#35A77C",
        },
        "dark": {
            "bg": "#2D353B",
            "sidebar": "#232A2E",
            "card": "#343F44",
            "primary": "#A7C080",
            "text": "#D3C6AA",
            "code": "#83C092",
        },
    },
    {
        "name": "Oceanic",
        "light": {
            "bg": "#F4F8FB",
            "sidebar": "#E9F0F6",
            "card": "#FFFFFF",
            "primary": "#0284C7",
            "text": "#0F172A",
            "code": "#0D9488",
        },
        "dark": {
            "bg": "#0F172A",
            "sidebar": "#0B1120",
            "card": "#162238",
            "primary": "#38BDF8",
            "text": "#E2E8F0",
            "code": "#2DD4BF",
        },
    },
    {
        "name": "Amber Espresso",
        "light": {
            "bg": "#FAF6F0",
            "sidebar": "#F1EAE0",
            "card": "#FFFCF7",
            "primary": "#B45309",
            "text": "#292524",
            "code": "#C2410C",
        },
        "dark": {
            "bg": "#1C1917",
            "sidebar": "#171412",
            "card": "#26211E",
            "primary": "#F59E0B",
            "text": "#F5F5F4",
            "code": "#FB923C",
        },
    },
    {
        "name": "Sakura",
        "light": {
            "bg": "#FFF7FA",
            "sidebar": "#FBEBF2",
            "card": "#FFFFFF",
            "primary": "#DB2777",
            "text": "#3B1F2B",
            "code": "#9333EA",
        },
        "dark": {
            "bg": "#1E1820",
            "sidebar": "#18131A",
            "card": "#271F2A",
            "primary": "#F472B6",
            "text": "#F9EBF2",
            "code": "#C084FC",
        },
    },
    {
        "name": "Midnight Cobalt",
        "light": {
            "bg": "#F8FAFF",
            "sidebar": "#EDF2FF",
            "card": "#FFFFFF",
            "primary": "#2563EB",
            "text": "#111827",
            "code": "#0891B2",
        },
        "dark": {
            "bg": "#111827",
            "sidebar": "#0D1320",
            "card": "#1A2234",
            "primary": "#60A5FA",
            "text": "#F3F4F6",
            "code": "#22D3EE",
        },
    },
    {
        "name": "Graphite Mint",
        "light": {
            "bg": "#F6F8F7",
            "sidebar": "#ECEFEE",
            "card": "#FFFFFF",
            "primary": "#059669",
            "text": "#181A1B",
            "code": "#0284C7",
        },
        "dark": {
            "bg": "#181A1B",
            "sidebar": "#131516",
            "card": "#212426",
            "primary": "#34D399",
            "text": "#ECEEEF",
            "code": "#38BDF8",
        },
    },
)


def normalize_hex(value: str) -> str | None:
    """Return canonical uppercase ``#RRGGBB`` or ``None`` if invalid."""
    raw = (value or "").strip()
    if raw.startswith("#"):
        raw = raw[1:]
    if len(raw) == 3 and all(c in "0123456789abcdefABCDEF" for c in raw):
        raw = "".join(c * 2 for c in raw)
    if len(raw) != 6 or not all(c in "0123456789abcdefABCDEF" for c in raw):
        return None
    return f"#{raw.upper()}"


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    norm = normalize_hex(value) or "#000000"
    return int(norm[1:3], 16), int(norm[3:5], 16), int(norm[5:7], 16)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r))))
    gi = max(0, min(255, int(round(g))))
    bi = max(0, min(255, int(round(b))))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def blend_hex(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate in sRGB between ``c1`` (t=0) and ``c2`` (t=1)."""
    t = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    channels = []
    for c in (r / 255.0, g / 255.0, b / 255.0):
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast_ratio(l1: float, l2: float) -> float:
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def contrast_text_hex(bg_hex: str) -> str:
    """Choose ``#FFFFFF`` or ``#111827`` for highest WCAG contrast against ``bg_hex``."""
    lum = relative_luminance(bg_hex)
    lum_white = 1.0
    lum_dark = relative_luminance("#111827")
    return "#FFFFFF" if _contrast_ratio(lum, lum_white) >= _contrast_ratio(lum, lum_dark) else "#111827"


def shift_lightness(hex_color: str, delta: float) -> str:
    r, g, b = hex_to_rgb(hex_color)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    l = max(0.0, min(1.0, l + delta))
    nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
    return rgb_to_hex(nr * 255.0, ng * 255.0, nb * 255.0)


def hue_rotate_hex(
    hex_color: str,
    degrees: float,
    sat_scale: float = 1.0,
    light_clamp: tuple[float, float] | None = None,
) -> str:
    r, g, b = hex_to_rgb(hex_color)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    h = (h + degrees / 360.0) % 1.0
    s = max(0.25 if s > 0.05 else 0.0, min(0.9, s * sat_scale))
    if light_clamp is not None:
        l = max(light_clamp[0], min(light_clamp[1], l))
    nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
    return rgb_to_hex(nr * 255.0, ng * 255.0, nb * 255.0)


def _clean_seed(raw: Mapping[str, str] | None, fallback: Mapping[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    src = raw or {}
    for role, _label in CUSTOM_PALETTE_ROLES:
        out[role] = normalize_hex(str(src.get(role, ""))) or fallback[role]
    return out


def derive_mode_palette(seed: Mapping[str, str], is_dark: bool) -> dict[str, str]:
    """Derive all 26 UI tokens for a single mode (light or dark) from a 6-colour seed."""
    fallback = DEFAULT_CUSTOM_DARK_SEED if is_dark else DEFAULT_CUSTOM_LIGHT_SEED
    clean = _clean_seed(seed, fallback)
    bg = clean["bg"]
    sidebar = clean["sidebar"]
    card = clean["card"]
    primary = clean["primary"]
    text = clean["text"]
    code = clean["code"]

    if is_dark:
        input_bg = blend_hex(card, "#FFFFFF", 0.04)
        hover = blend_hex(sidebar, text, 0.09)
        active = blend_hex(sidebar, text, 0.14)
        selected = blend_hex(sidebar, primary, 0.24)
        border = blend_hex(bg, text, 0.16)
        guide = blend_hex(bg, text, 0.22)
        text_sub = blend_hex(text, bg, 0.34)
        text_faint = blend_hex(text, bg, 0.54)
        primary_hover = shift_lightness(primary, -0.07)
        danger = "#E5484D"
        danger_hover = "#C93A3F"
        error = "#F87171"
        success = "#4ADE80"
        code_bg = blend_hex(bg, sidebar, 0.55)
        highlight = blend_hex(bg, "#EAB308", 0.34)
        quote_bg = blend_hex(bg, sidebar, 0.45)
        table_header_bg = blend_hex(card, text, 0.07)
        table_row_bg = blend_hex(bg, card, 0.5)
        selection = blend_hex(bg, primary, 0.36)
    else:
        input_bg = blend_hex(card, "#FFFFFF", 0.55)
        hover = blend_hex(sidebar, text, 0.06)
        active = blend_hex(sidebar, text, 0.10)
        selected = blend_hex(bg, primary, 0.16)
        border = blend_hex(bg, text, 0.14)
        guide = blend_hex(bg, text, 0.20)
        text_sub = blend_hex(text, bg, 0.38)
        text_faint = blend_hex(text, bg, 0.58)
        primary_hover = shift_lightness(primary, -0.08)
        danger = "#DC2626"
        danger_hover = "#B91C1C"
        error = "#DC2626"
        success = "#15803D"
        code_bg = blend_hex(bg, sidebar, 0.65)
        highlight = blend_hex(bg, "#FACC15", 0.45)
        quote_bg = blend_hex(bg, sidebar, 0.55)
        table_header_bg = blend_hex(sidebar, border, 0.45)
        table_row_bg = blend_hex(bg, sidebar, 0.35)
        selection = blend_hex(bg, primary, 0.26)

    return {
        "bg": bg,
        "sidebar": sidebar,
        "card": card,
        "input_bg": input_bg,
        "hover": hover,
        "active": active,
        "selected": selected,
        "border": border,
        "guide": guide,
        "text": text,
        "text_sub": text_sub,
        "text_faint": text_faint,
        "on_primary": contrast_text_hex(primary),
        "primary": primary,
        "primary_hover": primary_hover,
        "danger": danger,
        "danger_hover": danger_hover,
        "error": error,
        "success": success,
        "code": code,
        "code_bg": code_bg,
        "highlight": highlight,
        "quote_bg": quote_bg,
        "table_header_bg": table_header_bg,
        "table_row_bg": table_row_bg,
        "selection": selection,
    }


def derive_custom_palette(
    light_seed: Mapping[str, str],
    dark_seed: Mapping[str, str],
) -> dict[str, tuple[str, str]]:
    """Derive a complete 26-token ``[light, dark]`` palette from light and dark seeds."""
    light_tokens = derive_mode_palette(light_seed, is_dark=False)
    dark_tokens = derive_mode_palette(dark_seed, is_dark=True)
    return {key: (light_tokens[key], dark_tokens[key]) for key in _DEFAULT_PALETTE}


def derive_opposite_mode_seed(seed: Mapping[str, str], target_is_dark: bool) -> dict[str, str]:
    """Synthesize a harmonious light seed from a dark seed, or vice versa."""
    src = _clean_seed(seed, DEFAULT_CUSTOM_LIGHT_SEED if target_is_dark else DEFAULT_CUSTOM_DARK_SEED)

    def _remap_accent(hex_val: str, lo: float, hi: float) -> str:
        r, g, b = hex_to_rgb(hex_val)
        h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        l = max(lo, min(hi, 1.0 - l * 0.55 if target_is_dark else 0.9 - l * 0.55))
        s = max(s, 0.45) if s > 0.08 else s
        nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
        return rgb_to_hex(nr * 255.0, ng * 255.0, nb * 255.0)

    r_bg, g_bg, b_bg = hex_to_rgb(src["bg"])
    h_bg, _l_bg, s_bg = colorsys.rgb_to_hls(r_bg / 255.0, g_bg / 255.0, b_bg / 255.0)
    tint_sat = min(0.28, s_bg * 0.65)
    if target_is_dark:
        bg = rgb_to_hex(*[c * 255.0 for c in colorsys.hls_to_rgb(h_bg, 0.11, tint_sat)])
        sidebar = rgb_to_hex(*[c * 255.0 for c in colorsys.hls_to_rgb(h_bg, 0.085, tint_sat)])
        card = rgb_to_hex(*[c * 255.0 for c in colorsys.hls_to_rgb(h_bg, 0.145, tint_sat)])
        text = rgb_to_hex(*[c * 255.0 for c in colorsys.hls_to_rgb(h_bg, 0.92, min(0.18, tint_sat))])
        primary = _remap_accent(src["primary"], 0.60, 0.76)
        code = _remap_accent(src["code"], 0.56, 0.74)
    else:
        bg = rgb_to_hex(*[c * 255.0 for c in colorsys.hls_to_rgb(h_bg, 0.975, min(0.32, tint_sat + 0.05))])
        sidebar = rgb_to_hex(*[c * 255.0 for c in colorsys.hls_to_rgb(h_bg, 0.94, min(0.30, tint_sat + 0.05))])
        card = "#FFFFFF"
        text = rgb_to_hex(*[c * 255.0 for c in colorsys.hls_to_rgb(h_bg, 0.14, min(0.22, tint_sat))])
        primary = _remap_accent(src["primary"], 0.36, 0.50)
        code = _remap_accent(src["code"], 0.28, 0.42)

    return {
        "bg": bg,
        "sidebar": sidebar,
        "card": card,
        "primary": primary,
        "text": text,
        "code": code,
    }


class Colors:
    # Surfaces
    bg = ["#FFFFFF", "#161618"]           # editor / main canvas
    sidebar = ["#F7F7F8", "#1C1C1F"]      # navigation panels
    card = ["#FFFFFF", "#202024"]         # dialogs, raised surfaces
    input_bg = ["#FFFFFF", "#232327"]
    hover = ["#ECECEF", "#26262B"]
    active = ["#E6E6EA", "#2A2A30"]       # open note when something else is selected
    selected = ["#E3E6FC", "#2C2E4A"]     # current tree selection
    border = ["#E4E4E7", "#2C2C32"]
    guide = ["#DCDCE0", "#34343A"]        # tree indent guides

    # Text
    text = ["#18181B", "#E8E8EB"]
    text_sub = ["#71717A", "#8E8E96"]
    text_faint = ["#A1A1AA", "#5E5E66"]
    on_primary = ["#FFFFFF", "#FFFFFF"]

    # Accents
    primary = ["#4F46E5", "#6366F1"]
    primary_hover = ["#4338CA", "#5558E3"]
    danger = ["#DC2626", "#E5484D"]
    danger_hover = ["#B91C1C", "#C93A3F"]
    error = ["#DC2626", "#F87171"]
    success = ["#15803D", "#4ADE80"]
    code = ["#0F766E", "#5EEAD4"]
    code_bg = ["#F3F4F6", "#1E1E24"]
    highlight = ["#FEF08A", "#6B5A12"]
    quote_bg = ["#F8F8FA", "#1B1B20"]
    table_header_bg = ["#F1F2F6", "#23232A"]
    table_row_bg = ["#FAFAFB", "#1A1A20"]
    selection = ["#C7D2FE", "#3B3F7A"]    # text selection inside the editor


class Fonts:
    display = (FONT_FAMILY, 24, "bold")
    header = (FONT_FAMILY, 20, "bold")
    title = (FONT_FAMILY, 26, "bold")
    sub_header = (FONT_FAMILY, 13)
    body = (FONT_FAMILY, 13)
    body_bold = (FONT_FAMILY, 13, "bold")
    small = (FONT_FAMILY, 11)
    small_bold = (FONT_FAMILY, 11, "bold")
    label = (FONT_FAMILY, 12)
    section = (FONT_FAMILY, 11, "bold")
    editor = (FONT_FAMILY, 15)
    icon = (FONT_FAMILY, 15)


class Metrics:
    radius = 6
    radius_lg = 10
    control_height = 34
    button_height = 34
    row_height = 28
    indent = 14
    sidebar_width = 264
    context_width = 248


_active_color_theme = "default"
_custom_light_seed: dict[str, str] = dict(DEFAULT_CUSTOM_LIGHT_SEED)
_custom_dark_seed: dict[str, str] = dict(DEFAULT_CUSTOM_DARK_SEED)
_palette_listeners: list[Callable[[str], None]] = []

_THEME_ALIASES: dict[str, str] = {
    "default": "default",
    "indigo": "default",
    "mono": "monochrome",
    "monochrome": "monochrome",
    "b&w": "monochrome",
    "bw": "monochrome",
    "black & white": "monochrome",
    "nord": "nord",
    "catppuccin": "catppuccin",
    "rose_pine": "rose_pine",
    "rose-pine": "rose_pine",
    "rose pine": "rose_pine",
    "rosé pine": "rose_pine",
    "gruvbox": "gruvbox",
    "solarized": "solarized",
    "forest": "forest",
    "custom": "custom",
}


def normalize_color_theme(name: str) -> str:
    """Normalize a colour theme identifier or display label to its canonical key."""
    value = (name or "default").strip().lower()
    return _THEME_ALIASES.get(value, "default")


def current_color_theme() -> str:
    """Return the active colour theme identifier."""
    return _active_color_theme


def color_theme_label(name: str | None = None) -> str:
    """Return the UI label for a colour theme."""
    return _THEME_LABEL_MAP.get(normalize_color_theme(name or _active_color_theme), "Default")


def on_color_theme_change(listener: Callable[[str], None]) -> None:
    """Register a callback invoked whenever the colour theme changes."""
    if listener not in _palette_listeners:
        _palette_listeners.append(listener)


def get_custom_palette_seeds() -> tuple[dict[str, str], dict[str, str]]:
    """Return copies of the active custom ``(light_seed, dark_seed)`` dictionaries."""
    return dict(_custom_light_seed), dict(_custom_dark_seed)


def set_custom_palette_seeds(
    light_seed: Mapping[str, str],
    dark_seed: Mapping[str, str],
    apply: bool = False,
) -> None:
    """Update the stored custom colour seeds and optionally apply the ``custom`` theme."""
    global _custom_light_seed, _custom_dark_seed
    _custom_light_seed = _clean_seed(light_seed, DEFAULT_CUSTOM_LIGHT_SEED)
    _custom_dark_seed = _clean_seed(dark_seed, DEFAULT_CUSTOM_DARK_SEED)
    if apply:
        apply_color_theme("custom")


def theme_seed_from_builtin(theme_id: str) -> tuple[dict[str, str], dict[str, str]]:
    """Extract 6-colour ``(light_seed, dark_seed)`` from any built-in theme."""
    norm = normalize_color_theme(theme_id)
    if norm == "custom":
        return get_custom_palette_seeds()
    palette = _BUILTIN_PALETTES.get(norm, _DEFAULT_PALETTE)
    light_seed = {role: palette[role][0] for role, _label in CUSTOM_PALETTE_ROLES}
    dark_seed = {role: palette[role][1] for role, _label in CUSTOM_PALETTE_ROLES}
    return light_seed, dark_seed


def theme_preview_swatches(theme_id: str, is_dark: bool) -> tuple[str, str, str, str]:
    """Return ``(bg, sidebar, primary, text)`` hex colours for previewing ``theme_id``."""
    norm = normalize_color_theme(theme_id)
    palette = (
        derive_custom_palette(_custom_light_seed, _custom_dark_seed)
        if norm == "custom"
        else _BUILTIN_PALETTES.get(norm, _DEFAULT_PALETTE)
    )
    idx = 1 if is_dark else 0
    return (
        palette["bg"][idx],
        palette["sidebar"][idx],
        palette["primary"][idx],
        palette["text"][idx],
    )


def graph_cluster_palette(is_dark: bool) -> tuple[str, ...]:
    """Return the graph node cluster colour palette for the active theme."""
    if _active_color_theme == "custom":
        primary = Colors.primary[1] if is_dark else Colors.primary[0]
        code = Colors.code[1] if is_dark else Colors.code[0]
        clamp = (0.58, 0.78) if is_dark else (0.38, 0.54)
        return (
            primary,
            code,
            hue_rotate_hex(primary, 48.0, 1.0, clamp),
            hue_rotate_hex(primary, 135.0, 1.0, clamp),
            hue_rotate_hex(primary, 205.0, 1.0, clamp),
            hue_rotate_hex(primary, 275.0, 1.0, clamp),
            hue_rotate_hex(code, 75.0, 1.0, clamp),
            hue_rotate_hex(code, 225.0, 1.0, clamp),
        )
    light_clusters, dark_clusters = _THEME_CLUSTER_COLORS.get(
        _active_color_theme, _THEME_CLUSTER_COLORS["default"]
    )
    return dark_clusters if is_dark else light_clusters


def load_theme_preferences() -> str:
    """Restore saved custom palette seeds (if present) and return the saved theme key."""
    saved = cf.get_json_preference("custom_theme_palette", None)
    if isinstance(saved, dict):
        light_raw = saved.get("light")
        dark_raw = saved.get("dark")
        if isinstance(light_raw, dict) and isinstance(dark_raw, dict):
            set_custom_palette_seeds(light_raw, dark_raw, apply=False)
    return normalize_color_theme(cf.get_preference("color_theme", "default"))


def _refresh_ctk_widgets() -> None:
    """Repaint all tracked CustomTkinter widgets in the current Light/Dark mode."""
    windows: list[tuple[object, object]] = []
    for callback in list(AppearanceModeTracker.callback_list):
        owner = getattr(callback, "__self__", None)
        if owner is not None and hasattr(owner, "_deactivate_windows_window_header_manipulation"):
            windows.append((owner, owner._deactivate_windows_window_header_manipulation))
            owner._deactivate_windows_window_header_manipulation = True
    try:
        AppearanceModeTracker.update_callbacks()
    finally:
        for owner, prev in windows:
            owner._deactivate_windows_window_header_manipulation = prev


def apply_color_theme(name: str) -> str:
    """Switch the entire app to a built-in theme or the active custom palette."""
    global _active_color_theme
    normalized = normalize_color_theme(name)
    _active_color_theme = normalized

    if normalized == "custom":
        palette = derive_custom_palette(_custom_light_seed, _custom_dark_seed)
    else:
        palette = _BUILTIN_PALETTES.get(normalized, _DEFAULT_PALETTE)

    for token_name, (light, dark) in palette.items():
        token = getattr(Colors, token_name)
        token[0] = light
        token[1] = dark

    if normalized == "default":
        sync_brand_palette(False)
    elif normalized == "monochrome":
        sync_brand_palette(True)
    else:
        tones = {
            "muted": palette["text_sub"],
            "faint": palette["text_faint"],
            "strong": palette["text"],
            "primary": palette["primary"],
            "danger": palette["danger"],
            "on_primary": palette["on_primary"],
        }
        logo_colors = (
            (palette["primary"][0], palette["on_primary"][0]),
            (palette["primary"][1], palette["on_primary"][1]),
        )
        sync_brand_palette(False, tones=tones, logo_colors=logo_colors)

    _refresh_ctk_widgets()

    for listener in list(_palette_listeners):
        try:
            listener(normalized)
        except Exception:
            pass
    return normalized


def resolve(color: Sequence[str]) -> str:
    """Return the hex value of a token for the current appearance mode."""
    return color[1] if ctk.get_appearance_mode() == "Dark" else color[0]
