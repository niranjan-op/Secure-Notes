"""The unlocked, local-first Markdown workspace."""

from __future__ import annotations

import ctypes
import gc
import re
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

import app.core.config as cf
from app.core.time_capsule import (
    CapsuleLockedError,
    is_time_capsule,
    parse_capsule,
    seal_capsule,
    short_capsule_badge,
    unseal_capsule,
)
from app.core.updater import ReleaseInfo, check_for_update, download_installer, launch_windows_installer
from app.core.vault import IMAGE_EXTENSIONS, DuplicateNameError, Note, Vault, safe_filename
from .brand import APP_VERSION, icon_image, logo_image
from .components import (
    Dialog, Tooltip, confirm, field_label, icon_button, primary_button, secondary_button, text_entry,
)
from .graph_view import KnowledgeGraphView
from .image_viewer import ImageViewerDialog
from .markdown_editor import (
    ZOOM_DEFAULT,
    ZOOM_MAX,
    ZOOM_MIN,
    MarkdownEditorController,
    load_image_file,
)
from .theme_customizer import ThemeCustomizerDialog
from .time_capsule_ui import NewCapsuleDialog, SealCapsuleDialog, TimeCapsuleOverlay
from .tutorial import TutorialOverlay, TutorialStep
from .styles import (
    COLOR_THEMES,
    COLOR_THEME_LABELS,
    FONT_FAMILY,
    Colors,
    Fonts,
    Metrics,
    apply_color_theme,
    color_theme_label,
    current_color_theme,
    resolve,
    theme_preview_swatches,
)

EDITOR_FONTS = ("Segoe UI", "Cascadia Mono", "Georgia")
AUTOSAVE_DELAY_MS = 650
SEARCH_DELAY_MS = 180
NARROW_WIDTH = 1060
WELCOME_TITLE = "Welcome to your vault"
WELCOME_BODY = (
    "# Your notes, connected\n\n"
    "Write in Markdown. Headings, **bold**, *italic*, ==highlights==, `code`, tables and [[wiki links]] format as you type.\n\n"
    "| Shortcut | Action |\n"
    "| :--- | :--- |\n"
    "| `Ctrl+N` | New note |\n"
    "| `Ctrl+Shift+N` | New folder |\n"
    "| `Ctrl+F` | Search |\n"
    "| `Ctrl+G` | Knowledge Graph view |\n"
    "| `Alt+Left / Right` | Navigate back / forward |\n"
    "| `Ctrl+C` | Copy selected text and/or images |\n"
    "| `Ctrl+V` | Paste text, images or animated GIFs |\n"
    "| `Ctrl+Shift+I` | Insert image or GIF from disk |\n"
    "| `Pinch / Ctrl+Scroll` | Zoom in / out on note (`Ctrl+0` resets) |\n"
    "| `Ctrl+E` | Toggle Live Preview / Source |\n"
    "| `Ctrl+R` | Toggle Reading / Editing mode |\n"
    "| `Ctrl+L` | Lock vault |\n\n"
    "- [x] Local-first encrypted storage\n"
    "- [ ] Create a note or link with [[Note title]]\n"
)

TreeKey = tuple[str, int]  # ("note" | "folder", id)


class MainView(ctk.CTkFrame):
    """Three-pane workspace: file tree, editor and backlinks."""

    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=Colors.bg, corner_radius=0)
        self.controller = controller
        self.vault: Vault | None = None
        self.note_id: int | None = None
        self.folder_id = 0                      # folder of the open note
        self.selection: TreeKey | None = None   # highlighted tree item
        self.expanded_folders: set[int] = set()
        self._all_notes = []
        self._folders = []
        self._note_links: dict[int, set[str]] = {}
        self._rows: dict[TreeKey, tuple[ctk.CTkFrame, ctk.CTkLabel]] = {}
        self._hover_key: TreeKey | None = None
        self._save_job = None
        self._search_job = None
        self._saved_title = ""
        self._editor_family = cf.get_preference("editor_font", EDITOR_FONTS[0])
        if self._editor_family not in EDITOR_FONTS:
            self._editor_family = EDITOR_FONTS[0]
        try:
            saved_zoom = float(cf.get_preference("editor_zoom", str(ZOOM_DEFAULT)))
        except ValueError:
            saved_zoom = ZOOM_DEFAULT
        self._editor_zoom = round(max(ZOOM_MIN, min(ZOOM_MAX, saved_zoom)), 2)
        self._zoom_save_job: str | None = None
        self._context_visible = True
        self._auto_collapsed = False
        self.sticky_mode = False
        self.pinned = False
        self._saved_geometry: str | None = None
        self._saved_window_state: str = "normal"
        self._saved_fullscreen: bool = False
        self._saved_zoomed_attr: bool = False
        self._sticky_geometry: str | None = None
        self._sticky_job: str | None = None
        self._pre_sticky_context_visible = True
        self._filter_visible = False
        self._active_ext_filters: set[str] = set()
        self._nav_history: list[int] = []
        self._nav_index: int = -1
        self._navigating_history: bool = False
        self.graph_visible: bool = False
        self.graph_fullscreen: bool = False
        self._graph_prev_state: str = "normal"
        self._graph_prev_zoomed_attr: bool = False
        self._graph_prev_context_visible: bool = True
        self._capsule_open: bool = False
        self.settings_dialog: Dialog | None = None
        self.theme_customizer_dialog: ThemeCustomizerDialog | None = None
        self.image_viewer_dialog: ImageViewerDialog | None = None
        self._vault_popover: ctk.CTkFrame | None = None
        self._vault_popover_click_bind: str | None = None
        self._vault_popover_esc_bind: str | None = None
        self._settings_theme_tiles: list[tuple[ctk.CTkFrame, tk.Canvas, ctk.CTkLabel, str]] = []
        self.tutorial_overlay: TutorialOverlay | None = None
        self._build()
        self.tutorial_overlay = TutorialOverlay(
            self,
            steps=self._build_tutorial_steps(),
            on_finish=self._on_tutorial_finished,
        )
        self._bind_shortcuts()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(2, weight=1)
        self._build_sidebar()
        self.sidebar_divider = ctk.CTkFrame(self, width=1, corner_radius=0, fg_color=Colors.border)
        self.sidebar_divider.grid(row=0, column=1, sticky="ns")
        self._build_editor()
        self.context_divider = ctk.CTkFrame(self, width=1, corner_radius=0, fg_color=Colors.border)
        self.context_divider.grid(row=0, column=3, sticky="ns")
        self._build_context_panel()
        self.bind("<Configure>", self._on_resize, add="+")

    def _build_sidebar(self) -> None:
        side = ctk.CTkFrame(self, width=Metrics.sidebar_width, fg_color=Colors.sidebar, corner_radius=0)
        side.grid(row=0, column=0, sticky="nsew")
        self.sidebar_frame = side
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(3, weight=1)

        header = ctk.CTkFrame(side, fg_color="transparent", height=48)
        header.grid(row=0, column=0, sticky="ew", padx=(12, 8), pady=(8, 0))
        header.grid_columnconfigure(1, weight=1)
        self.logo = logo_image(22)
        ctk.CTkLabel(header, text="", image=self.logo, width=22).grid(row=0, column=0, padx=(0, 6))
        self.vault_switcher = ctk.CTkFrame(
            header, fg_color="transparent", corner_radius=Metrics.radius, height=28, cursor="hand2"
        )
        self.vault_switcher.grid(row=0, column=1, sticky="ew", padx=(0, 4))
        self.vault_switcher.pack_propagate(False)
        self.vault_label = ctk.CTkLabel(
            self.vault_switcher, text="Vault", font=Fonts.body_bold, text_color=Colors.text, anchor="w", cursor="hand2"
        )
        self.vault_label.pack(side="left", fill="x", expand=True, padx=(4, 2))
        self.vault_chevron = ctk.CTkLabel(
            self.vault_switcher, text="", image=icon_image("chevron_down", 13, "muted"), width=14, cursor="hand2"
        )
        self.vault_chevron.pack(side="right", padx=(0, 4))
        Tooltip(self.vault_switcher, "Switch or rename vault")
        for w in (self.vault_switcher, self.vault_label, self.vault_chevron):
            w.bind("<Button-1>", self._show_vault_switcher_menu)
            w.bind("<Enter>", lambda _e: self.vault_switcher.configure(fg_color=Colors.hover))
            w.bind("<Leave>", lambda _e: self.vault_switcher.configure(fg_color="transparent"))
        self.new_note_button = icon_button(
            header, "note_plus", self.new_note, "New note  (Ctrl+N)", size=28, icon_size=16
        )
        self.new_note_button.grid(row=0, column=2)
        self.new_folder_button = icon_button(
            header, "folder_plus", lambda: self.new_folder(), "New folder  (Ctrl+Shift+N)", size=28, icon_size=16
        )
        self.new_folder_button.grid(row=0, column=3)

        search_row = ctk.CTkFrame(side, fg_color="transparent", height=32)
        search_row.grid(row=1, column=0, sticky="ew", padx=(12, 8), pady=(6, 6))
        search_row.grid_columnconfigure(0, weight=1)

        search_box = ctk.CTkFrame(search_row, fg_color=Colors.input_bg, border_width=1, border_color=Colors.border,
                                  corner_radius=Metrics.radius, height=32)
        search_box.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        search_box.pack_propagate(False)
        ctk.CTkLabel(search_box, text="", image=icon_image("search", 14, "faint"), width=16).pack(side="left",
                                                                                                padx=(9, 2))
        self.search = ctk.CTkEntry(search_box, placeholder_text="Search  (Ctrl+F)", border_width=0,
                                   fg_color="transparent", text_color=Colors.text, font=Fonts.body,
                                   placeholder_text_color=Colors.text_faint, height=28)
        self.search.pack(side="left", fill="both", expand=True, padx=(0, 6), pady=1)
        self.search.bind("<KeyRelease>", self.queue_search)
        self.search.bind("<Escape>", lambda _e: (self.search.delete(0, "end"), self.refresh_tree()))

        self.filter_button = icon_button(
            search_row, "filter", self.toggle_filter_bar, "Filter by file type", size=30, icon_size=15
        )
        self.filter_button.grid(row=0, column=1)

        self.filter_panel = ctk.CTkFrame(side, fg_color="transparent")
        self.filter_panel.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 6))
        self.filter_panel.grid_columnconfigure(0, weight=1)
        self.filter_chips_frame = ctk.CTkFrame(self.filter_panel, fg_color="transparent")
        self.filter_chips_frame.grid(row=0, column=0, sticky="ew")
        self.filter_entry_label = ctk.CTkLabel(
            self.filter_panel,
            text="Custom file types (comma-separated, e.g. .md, .txt)",
            font=Fonts.small,
            text_color=Colors.text_sub,
            anchor="w",
        )
        self.filter_entry_label.grid(row=1, column=0, sticky="ew", pady=(6, 2))
        self.filter_entry = ctk.CTkEntry(
            self.filter_panel,
            placeholder_text=".md, .txt, .env",
            border_width=1,
            border_color=Colors.border,
            fg_color=Colors.input_bg,
            text_color=Colors.text,
            font=Fonts.small,
            placeholder_text_color=Colors.text_faint,
            height=26,
            corner_radius=Metrics.radius - 2,
        )
        self.filter_entry.grid(row=2, column=0, sticky="ew")
        self.filter_entry.bind("<KeyRelease>", self._on_filter_entry_change)
        self.filter_entry.bind("<Escape>", lambda _e: self.clear_file_filters())
        self.filter_panel.grid_remove()

        self.tree = ctk.CTkScrollableFrame(side, fg_color="transparent", corner_radius=0,
                                           scrollbar_button_color=Colors.border,
                                           scrollbar_button_hover_color=Colors.text_faint)
        self.tree.grid(row=3, column=0, sticky="nsew", padx=(4, 0))
        self.tree.bind("<Button-1>", lambda _e: self._select(None))
        self.tree.bind("<Button-3>", lambda e: self._show_context_menu(e, None))
        self.row_action = icon_button(self.tree, "trash", self._delete_hovered, "Delete", size=22, icon_size=14)

        ctk.CTkFrame(side, height=1, corner_radius=0, fg_color=Colors.border).grid(row=4, column=0, sticky="ew")
        footer = ctk.CTkFrame(side, fg_color="transparent", height=44)
        footer.grid(row=5, column=0, sticky="ew", padx=8, pady=6)
        self.settings_button = icon_button(footer, "settings", self.show_settings, "Settings  (Ctrl+,)")
        self.settings_button.pack(side="left")
        self.theme_button = icon_button(footer, "theme", self.toggle_theme, "Toggle light / dark")
        self.theme_button.pack(side="left", padx=(2, 0))
        self.sidebar_graph_button = icon_button(
            footer, "graph", self.toggle_graph_view, "Knowledge Graph  (Ctrl+G)"
        )
        self.sidebar_graph_button.pack(side="left", padx=(2, 0))
        self.export_button = icon_button(
            footer, "export", lambda: self.export_vault_zip(0), "Export vault as .zip"
        )
        self.export_button.pack(side="left", padx=(2, 0))
        self.help_button = icon_button(
            footer, "help", self.start_tutorial, "Interactive button tutorial"
        )
        self.help_button.pack(side="left", padx=(2, 0))
        self.lock_button = icon_button(footer, "lock", self.lock, "Lock vault  (Ctrl+L)")
        self.lock_button.pack(side="right")

    def _build_editor(self) -> None:
        center = ctk.CTkFrame(self, fg_color=Colors.bg, corner_radius=0)
        center.grid(row=0, column=2, sticky="nsew")
        center.grid_rowconfigure(2, weight=1)
        center.grid_columnconfigure(0, weight=1)
        self.center_frame = center

        bar = ctk.CTkFrame(center, fg_color="transparent", height=44)
        bar.grid(row=0, column=0, sticky="ew", padx=(24, 12), pady=(6, 0))
        bar.grid_columnconfigure(2, weight=1)
        self.editor_bar = bar
        self.back_button = icon_button(
            bar, "arrow_left", self.navigate_back, "Go back  (Alt+Left)", size=28, icon_size=16, tone="strong"
        )
        self.back_button.configure(fg_color=Colors.sidebar, border_width=1, border_color=Colors.border)
        self.back_button.grid(row=0, column=0, padx=(0, 3))
        self.forward_button = icon_button(
            bar, "arrow_right", self.navigate_forward, "Go forward  (Alt+Right)", size=28, icon_size=16, tone="strong"
        )
        self.forward_button.configure(fg_color=Colors.sidebar, border_width=1, border_color=Colors.border)
        self.forward_button.grid(row=0, column=1, padx=(0, 8))
        self.breadcrumb = ctk.CTkLabel(bar, text="", font=Fonts.small, text_color=Colors.text_sub, anchor="w")
        self.breadcrumb.grid(row=0, column=2, sticky="ew")
        self.status = ctk.CTkLabel(bar, text="", font=Fonts.small, text_color=Colors.text_faint)
        self.status.grid(row=0, column=3, padx=(8, 4))
        self.zoom_badge = ctk.CTkButton(
            bar,
            text=f"{round(self._editor_zoom * 100)}%",
            width=46,
            height=24,
            corner_radius=Metrics.radius - 1,
            fg_color=Colors.sidebar,
            hover_color=Colors.hover,
            border_width=1,
            border_color=Colors.border,
            text_color=Colors.text_sub,
            font=Fonts.small_bold,
            command=self.reset_zoom,
        )
        Tooltip(self.zoom_badge, "Note zoom · Click or press Ctrl+0 to reset")
        self.zoom_badge.grid(row=0, column=4, padx=(0, 6))
        if round(self._editor_zoom * 100) == 100:
            self.zoom_badge.grid_remove()
        self.copy_note_button = icon_button(
            bar, "copy", self.copy_selection_or_note, "Copy selection or note  (Ctrl+C)"
        )
        self.copy_note_button.grid(row=0, column=5, padx=(0, 2))
        self.insert_image_button = icon_button(
            bar, "image", self.insert_image_dialog, "Insert image or GIF  (Ctrl+Shift+I)"
        )
        self.insert_image_button.grid(row=0, column=6, padx=(0, 2))
        self.capsule_button = icon_button(
            bar, "capsule", self.seal_current_note_dialog, "Seal note as Time Capsule  (Ctrl+Shift+T)"
        )
        self.capsule_button.grid(row=0, column=7, padx=(0, 2))
        self.delete_button = icon_button(bar, "trash", self.delete_current_note, "Delete note")
        self.delete_button.grid(row=0, column=8)
        self.reading_mode_button = icon_button(
            bar, "book", self.toggle_reading_mode, "Toggle reading mode  (Ctrl+R)"
        )
        self.reading_mode_button.grid(row=0, column=9, padx=(2, 0))
        self.graph_button = icon_button(
            bar, "graph", self.toggle_graph_view, "Knowledge Graph  (Ctrl+G)"
        )
        self.graph_button.grid(row=0, column=10, padx=(2, 0))
        self.sticky_button = icon_button(
            bar, "sticky", self.toggle_sticky_mode, "Sticky note mode  (Ctrl+Shift+S)"
        )
        self.sticky_button.grid(row=0, column=11, padx=(2, 0))
        self.pin_button = icon_button(
            bar, "pin", self.toggle_pin_window, "Pin above other windows  (Ctrl+Shift+P)"
        )
        self.pin_button.grid(row=0, column=12, padx=(2, 0))
        self.context_panel_button = icon_button(
            bar, "panel_right", self.toggle_context_panel, "Toggle backlinks panel"
        )
        self.context_panel_button.grid(row=0, column=13, padx=(2, 0))
        self._update_nav_buttons()

        title_size = max(12, round(26 * self._editor_zoom))
        title_height = max(32, round(48 * self._editor_zoom))
        self.title = ctk.CTkEntry(center, placeholder_text="Untitled", font=(FONT_FAMILY, title_size, "bold"),
                                  border_width=0, fg_color="transparent", text_color=Colors.text,
                                  placeholder_text_color=Colors.text_faint, height=title_height)
        self.title.grid(row=1, column=0, sticky="ew", padx=(24, 28), pady=(4, 2))
        self.title.bind("<KeyRelease>", self.queue_save)
        self.title.bind("<Return>", lambda _e: (self.editor.focus_set(), "break")[1])

        self.editor = ctk.CTkTextbox(center, wrap="word", font=(self._editor_family, max(8, round(15 * self._editor_zoom))),
                                     fg_color=Colors.bg, text_color=Colors.text, border_width=0, corner_radius=0,
                                     scrollbar_button_color=Colors.border,
                                     scrollbar_button_hover_color=Colors.text_faint)
        self.editor.grid(row=2, column=0, sticky="nsew", padx=(24, 8), pady=(0, 12))
        text = self.editor._textbox
        text.configure(spacing1=2, spacing3=4, padx=4, undo=True, maxundo=250, autoseparators=True)
        self.empty_hint = ctk.CTkLabel(self.editor, text="Start writing. Markdown formats as you type.",
                                       font=Fonts.body, text_color=Colors.text_faint)
        self.empty_hint.bind("<Button-1>", lambda _e: self.editor.focus_set())
        self.md_controller = MarkdownEditorController(
            self.editor,
            on_open_wikilink=self._open_wikilink_target,
            on_modified=self.queue_save,
            font_family=self._editor_family,
            resolve_image=self._resolve_image_bytes,
            on_paste_image=self._store_pasted_image,
            on_image_context_menu=self._show_editor_context_menu,
            on_copy_image=self._on_copied_image,
            on_copy_feedback=self._on_copy_feedback,
            on_open_image=self.open_image_viewer,
            zoom_level=self._editor_zoom,
            on_zoom_change=self._on_editor_zoom_change,
        )
        for zoom_target in (center, self.title, self.title._entry, self.editor, self.empty_hint):
            zoom_target.bind("<Control-MouseWheel>", self._on_note_zoom_wheel)
            zoom_target.bind("<Control-Button-4>", self._on_note_zoom_wheel)
            zoom_target.bind("<Control-Button-5>", self._on_note_zoom_wheel)
        text.bind("<Button-3>", self._show_editor_context_menu)
        self.editor.bind("<KeyRelease>", self.queue_save)
        self.editor.bind("<KeyRelease>", self._update_empty_hint, add="+")
        self.editor.bind("<Control-s>", self.save)
        self.title.bind("<Control-s>", self.save)

        self.empty_state = ctk.CTkFrame(center, fg_color=Colors.bg, corner_radius=0)
        ctk.CTkLabel(self.empty_state, text="", image=icon_image("note", 40, "faint")).pack(pady=(0, 12))
        ctk.CTkLabel(self.empty_state, text="No note open", font=Fonts.header, text_color=Colors.text).pack()
        ctk.CTkLabel(self.empty_state, text="Select a note in the sidebar or create a new one.",
                     font=Fonts.body, text_color=Colors.text_sub).pack(pady=(4, 16))
        primary_button(self.empty_state, "New note", self.new_note, width=120).pack()

        self.capsule_overlay = TimeCapsuleOverlay(
            center,
            on_open_capsule=self._unseal_current_capsule,
        )

        self.graph_view = KnowledgeGraphView(
            center,
            on_open_note=self._open_note_from_graph,
            on_close=lambda: self.set_graph_view(False),
            on_refresh=self._refresh_graph_view,
            on_toggle_fullscreen=self.toggle_graph_fullscreen,
        )

    def _build_context_panel(self) -> None:
        self.context_panel = ctk.CTkFrame(self, width=Metrics.context_width, fg_color=Colors.sidebar,
                                          corner_radius=0)
        self.context_panel.grid(row=0, column=4, sticky="nsew")
        self.context_panel.grid_propagate(False)
        self.context_panel.grid_columnconfigure(0, weight=1)
        self.context_panel.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(self.context_panel, text="BACKLINKS", font=Fonts.section, text_color=Colors.text_faint,
                     anchor="w").grid(row=0, column=0, sticky="ew", padx=18, pady=(20, 8))
        self.side = ctk.CTkScrollableFrame(self.context_panel, fg_color="transparent", corner_radius=0,
                                           scrollbar_button_color=Colors.border,
                                           scrollbar_button_hover_color=Colors.text_faint)
        self.side.grid(row=1, column=0, sticky="nsew", padx=(6, 0), pady=(0, 8))

    # -------------------------------------------------------------- shortcuts
    def _bind_shortcuts(self) -> None:
        root = self.controller
        shortcuts = {
            "<Control-n>": self.new_note,
            "<Control-N>": lambda: self.new_folder(),
            "<Control-f>": self._focus_search,
            "<Control-I>": self.insert_image_dialog,
            "<Control-T>": self.seal_current_note_dialog,
            "<Control-S>": self.toggle_sticky_mode,
            "<Control-P>": self.toggle_pin_window,
            "<Control-e>": self.toggle_editor_mode,
            "<Control-r>": self.toggle_reading_mode,
            "<Control-g>": self.toggle_graph_view,
            "<Control-l>": self.lock,
            "<Control-comma>": self.show_settings,
            "<Control-plus>": self.zoom_in,
            "<Control-equal>": self.zoom_in,
            "<Control-KP_Add>": self.zoom_in,
            "<Control-minus>": self.zoom_out,
            "<Control-KP_Subtract>": self.zoom_out,
            "<Control-0>": self.reset_zoom,
            "<Control-KP_0>": self.reset_zoom,
            "<Alt-Left>": self.navigate_back,
            "<Alt-Right>": self.navigate_forward,
        }
        for sequence, action in shortcuts.items():
            root.bind(sequence, lambda _e, action=action: self._run_shortcut(action), add="+")
        root.bind("<F11>", self._on_graph_f11, add="+")
        root.bind("<Escape>", self._on_graph_escape, add="+")

    def _on_graph_f11(self, _event=None):
        if self.vault is None or not self.graph_visible:
            return None
        self.toggle_graph_fullscreen()
        return "break"

    def _on_graph_escape(self, _event=None):
        if self.vault is None or not (self.graph_visible and self.graph_fullscreen):
            return None
        focused = self.controller.focus_get()
        if focused is not None and (
            focused == self.graph_view.filter_entry
            or focused == getattr(self.graph_view.filter_entry, "_entry", None)
        ):
            return None
        self.set_graph_fullscreen(False)
        return "break"

    def _run_shortcut(self, action):
        if self.vault is None or self.controller.focus_get() is None:
            return None
        if self.settings_dialog is not None and self.settings_dialog.winfo_exists():
            return None
        if self.image_viewer_dialog is not None and self.image_viewer_dialog.winfo_exists():
            return None
        if self.theme_customizer_dialog is not None and self.theme_customizer_dialog.winfo_exists():
            return None
        action()
        return "break"

    def _focus_search(self) -> None:
        self.search.focus_set()
        self.search.select_range(0, "end")

    # ------------------------------------------------------------- lifecycle
    @staticmethod
    def _release_memory() -> None:
        """Collect cyclic garbage and return unused heap/working-set pages to the OS."""
        gc.collect()
        if sys.platform.startswith("win"):
            try:
                ctypes.cdll.msvcrt._heapmin()
                k32 = ctypes.WinDLL("kernel32")
                k32.GetCurrentProcess.restype = ctypes.c_void_p
                ctypes.WinDLL("psapi").EmptyWorkingSet(ctypes.c_void_p(k32.GetCurrentProcess()))
            except (AttributeError, OSError):
                pass

    def _set_title_text(self, value: str) -> None:
        was_readonly = self.md_controller.reading_mode
        if was_readonly:
            self.title.configure(state="normal")
        self.title.delete(0, "end")
        if value:
            self.title.insert(0, value)
        if was_readonly:
            self.title.configure(state="readonly")

    def _set_editor_text(self, content: str) -> None:
        """Replace editor text without recording full-document copies in Tcl's undo stack."""
        tb = self.editor._textbox
        tb.configure(state="normal", undo=False)
        try:
            self.editor.delete("1.0", "end")
            if content:
                self.editor.insert("1.0", content)
            tb.edit_reset()
        finally:
            tb.configure(
                undo=True,
                state="disabled" if self.md_controller.reading_mode else "normal",
                insertwidth=0 if self.md_controller.reading_mode else 2,
            )

    def update_view(self, context=None) -> None:
        if not context:
            return
        if self.vault:
            self.lock(navigate=False)
        try:
            self.vault = Vault(context["vault_name"], context.get("password", ""))
        except (KeyError, ValueError):
            self.vault = None
            self.controller.show_frame("WelcomeView")
            return
        self.vault_label.configure(text=self.vault.name)
        self.note_id = None
        self.selection = None
        self._nav_history.clear()
        self._nav_index = -1
        self._navigating_history = False
        self._update_nav_buttons()
        self.set_graph_view(False)
        self.search.delete(0, "end")
        self.filter_entry.delete(0, "end")
        self._active_ext_filters.clear()
        self.set_filter_bar_visible(False)
        self.expanded_folders = set()
        self._reload()
        if not self._all_notes and not self._folders:
            self.vault.create_note(WELCOME_TITLE, WELCOME_BODY)
            self._reload()
        self.refresh_tree()
        recent = self._all_notes[0].id if self._all_notes else None
        if recent is not None:
            self.open_note(recent)
        else:
            self._show_empty_state()
        self._apply_editor_theme()
        ready_capsules = [
            n for n in self._all_notes
            if (meta := parse_capsule(n.content)) is not None and meta.is_ready()
        ]
        if ready_capsules:
            count = len(ready_capsules)
            label = "1 Time Capsule is ready to open!" if count == 1 else f"{count} Time Capsules are ready to open!"
            self.status.configure(text=label, text_color=Colors.primary)
        if cf.get_preference("tutorial_completed", "") != "1":
            self.start_tutorial()

    def lock(self, navigate: bool = True) -> None:
        """Save, close the vault and drop decrypted content from the UI."""
        if self.vault is None:
            return
        self.save()
        if self.tutorial_overlay is not None and self.tutorial_overlay.active:
            self.tutorial_overlay.stop()
        for job in (self._save_job, self._search_job, self._sticky_job, self._zoom_save_job):
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        self._save_job = self._search_job = self._sticky_job = self._zoom_save_job = None
        if self.image_viewer_dialog is not None and self.image_viewer_dialog.winfo_exists():
            self.image_viewer_dialog.close()
        self.image_viewer_dialog = None
        if self.theme_customizer_dialog is not None and self.theme_customizer_dialog.winfo_exists():
            self.theme_customizer_dialog.close()
        if self.settings_dialog is not None and self.settings_dialog.winfo_exists():
            self.settings_dialog.close()
        self.vault.close()
        self.vault = None
        self.note_id = None
        self.selection = None
        self._all_notes, self._folders = [], []
        self._note_links.clear()
        self._nav_history.clear()
        self._nav_index = -1
        self._navigating_history = False
        self._update_nav_buttons()
        self.set_graph_view(False)
        self._active_ext_filters.clear()
        self.filter_entry.delete(0, "end")
        self.set_filter_bar_visible(False)
        self.set_sticky_mode(False, announce=False)
        self.set_pinned(False, announce=False)
        self.set_reading_mode(False, announce=False)
        self._close_vault_switcher()
        self._capsule_open = False
        self.capsule_overlay.hide()
        self.md_controller.reset()
        self.md_controller.clear_media_cache()
        self._set_title_text("")
        self._set_editor_text("")
        self.search.delete(0, "end")
        self._clear_tree()
        for child in self.side.winfo_children():
            child.destroy()
        self._release_memory()
        if navigate:
            self.controller.show_frame("WelcomeView")

    # ------------------------------------------------------------------ data
    def _reload(self) -> None:
        self._all_notes = self.vault.notes() if self.vault else []
        self._folders = list(self.vault.folders()) if self.vault else []
        self._note_links = {
            note.id: {link.casefold() for link in Vault.links(note.content)}
            for note in self._all_notes
        }
        if self._filter_visible:
            self._rebuild_filter_chips()

    # ------------------------------------------------------------- file filters
    @staticmethod
    def _normalize_ext_token(token: str) -> str:
        t = token.strip().lower().lstrip("*")
        if not t:
            return ""
        if not t.startswith("."):
            t = f".{t}"
        if t == ".markdown":
            return ".md"
        return t

    def _active_extensions(self) -> set[str]:
        active = set(self._active_ext_filters)
        raw = self.filter_entry.get().strip()
        if raw:
            for part in re.split(r"[,;\s]+", raw):
                norm = self._normalize_ext_token(part)
                if norm:
                    active.add(norm)
        return active

    def _note_matches_filter(self, note: Note, active_exts: set[str] | None = None) -> bool:
        if active_exts is None:
            active_exts = self._active_extensions()
        if not active_exts:
            return True
        ext = (getattr(note, "extension", ".md") or ".md").lower()
        if ext == ".markdown":
            ext = ".md"
        return ext in active_exts

    def _filtered_notes(self) -> list[Note]:
        active = self._active_extensions()
        if not active:
            return list(self._all_notes)
        return [note for note in self._all_notes if self._note_matches_filter(note, active)]

    def toggle_filter_bar(self) -> None:
        self.set_filter_bar_visible(not self._filter_visible)

    def set_filter_bar_visible(self, visible: bool) -> None:
        self._filter_visible = bool(visible)
        if self._filter_visible:
            self._rebuild_filter_chips()
            self.filter_panel.grid()
        else:
            self.filter_panel.grid_remove()
        self._update_filter_button_state()

    def _update_filter_button_state(self) -> None:
        has_active = bool(self._active_extensions())
        highlighted = self._filter_visible or has_active
        self.filter_button.configure(
            image=icon_image("filter", 15, "primary" if highlighted else "muted"),
            fg_color=Colors.selected if highlighted else "transparent",
        )

    def toggle_extension_filter(self, ext: str) -> None:
        norm = self._normalize_ext_token(ext)
        if not norm:
            return
        if norm in self._active_ext_filters:
            self._active_ext_filters.remove(norm)
        else:
            self._active_ext_filters.add(norm)
        self._rebuild_filter_chips()
        self._update_filter_button_state()
        self.refresh_tree()

    def clear_file_filters(self) -> None:
        self._active_ext_filters.clear()
        self.filter_entry.delete(0, "end")
        if self._filter_visible:
            self._rebuild_filter_chips()
        self._update_filter_button_state()
        self.refresh_tree()

    def _on_filter_entry_change(self, _event=None) -> None:
        self._update_filter_button_state()
        self.refresh_tree()

    def _rebuild_filter_chips(self) -> None:
        for child in self.filter_chips_frame.winfo_children():
            child.destroy()
        present_exts: set[str] = set()
        for note in self._all_notes:
            ext = (getattr(note, "extension", ".md") or ".md").lower()
            if ext == ".markdown":
                ext = ".md"
            if ext:
                present_exts.add(ext)
        for default_ext in (".md", ".txt", ".ini", ".env"):
            present_exts.add(default_ext)
        for ext in self._active_ext_filters:
            present_exts.add(ext)
        ordered = sorted(present_exts, key=lambda e: (e not in {".md", ".txt", ".ini", ".env"}, e))

        all_active = not self._active_ext_filters and not self.filter_entry.get().strip()
        row = ctk.CTkFrame(self.filter_chips_frame, fg_color="transparent")
        row.pack(fill="x", pady=(0, 2))
        col_count = 0

        def make_chip(label_text: str, selected: bool, cmd) -> None:
            nonlocal row, col_count
            if col_count >= 4:
                row = ctk.CTkFrame(self.filter_chips_frame, fg_color="transparent")
                row.pack(fill="x", pady=(2, 0))
                col_count = 0
            btn = ctk.CTkButton(
                row,
                text=label_text,
                command=cmd,
                height=22,
                width=44,
                corner_radius=Metrics.radius - 2,
                font=Fonts.small,
                fg_color=Colors.primary if selected else Colors.input_bg,
                hover_color=Colors.primary_hover if selected else Colors.hover,
                text_color=Colors.on_primary if selected else Colors.text_sub,
                border_width=0 if selected else 1,
                border_color=Colors.border,
            )
            btn.pack(side="left", padx=(0, 4))
            col_count += 1

        make_chip("All", all_active, self.clear_file_filters)
        for ext in ordered:
            is_sel = ext in self._active_ext_filters
            make_chip(ext, is_sel, lambda e=ext: self.toggle_extension_filter(e))

    def _note(self, note_id: int | None):
        return next((note for note in self._all_notes if note.id == note_id), None)

    def _folder(self, folder_id: int):
        return next((folder for folder in self._folders if folder.id == folder_id), None)

    def _folder_path(self, folder_id: int) -> list[str]:
        names, seen = [], set()
        while folder_id and folder_id not in seen:
            seen.add(folder_id)
            folder = self._folder(folder_id)
            if folder is None:
                break
            names.append(folder.name)
            folder_id = folder.parent_id
        return list(reversed(names))

    def _target_folder(self) -> int:
        """Folder where new notes/folders go, based on the current selection."""
        if self.selection is None:
            return 0
        kind, item_id = self.selection
        if kind == "folder":
            return item_id
        note = self._note(item_id)
        return note.folder_id if note else 0

    def _expand_to(self, folder_id: int) -> None:
        seen = set()
        while folder_id and folder_id not in seen:
            seen.add(folder_id)
            self.expanded_folders.add(folder_id)
            folder = self._folder(folder_id)
            folder_id = folder.parent_id if folder else 0

    # ------------------------------------------------------------------ tree
    def _clear_tree(self) -> None:
        self.row_action.place_forget()
        for child in self.tree.winfo_children():
            if child is not self.row_action:
                child.destroy()
        self._rows.clear()
        self._hover_key = None

    def refresh_tree(self) -> None:
        self._clear_tree()
        if not self.vault:
            return
        query = self.search.get().strip().casefold()
        if query:
            self._render_search_results(query)
        else:
            self._render_hierarchy()
        self.row_action.lift()

    def _render_hierarchy(self) -> None:
        children: dict[int, list] = {}
        for folder in self._folders:
            children.setdefault(folder.parent_id, []).append(folder)
        notes_by_folder: dict[int, list] = {}
        for note in self._filtered_notes():
            notes_by_folder.setdefault(note.folder_id, []).append(note)
        known_folders = {folder.id for folder in self._folders}
        has_active_filter = bool(self._active_extensions())
        folders_with_matches: set[int] = set()
        if has_active_filter:
            folder_map = {f.id: f.parent_id for f in self._folders}
            for fid, items in notes_by_folder.items():
                if items:
                    curr = fid
                    seen = set()
                    while curr and curr not in seen:
                        seen.add(curr)
                        folders_with_matches.add(curr)
                        curr = folder_map.get(curr, 0)

        def render(parent_id: int, depth: int) -> None:
            for folder in sorted(children.get(parent_id, []), key=lambda item: item.name.casefold()):
                if has_active_filter and folder.id not in folders_with_matches:
                    continue
                expanded = folder.id in self.expanded_folders or has_active_filter
                self._make_row(("folder", folder.id), depth, folder.name, "folder",
                               "chevron_down" if expanded else "chevron_right")
                if expanded:
                    render(folder.id, depth + 1)
            notes = notes_by_folder.get(parent_id, [])
            if parent_id == 0:  # notes whose folder no longer exists stay reachable at the root
                notes = notes + [n for fid, items in notes_by_folder.items() if fid and fid not in known_folders
                                 for n in items]
            for note in sorted(notes, key=lambda item: (item.title or "Untitled").casefold()):
                meta = parse_capsule(note.content)
                if meta is not None:
                    self._make_row(
                        ("note", note.id),
                        depth,
                        note.title or "Untitled",
                        "capsule",
                        hint=short_capsule_badge(meta.unlock_at),
                    )
                else:
                    self._make_row(("note", note.id), depth, note.title or "Untitled", "note")

        render(0, 0)
        if not self._rows:
            empty_msg = "No files match filter." if has_active_filter else "This vault is empty."
            ctk.CTkLabel(self.tree, text=empty_msg, font=Fonts.small, text_color=Colors.text_faint,
                         anchor="w").pack(fill="x", padx=12, pady=8)

    def _render_search_results(self, query: str) -> None:
        pattern = re.compile(re.escape(query), re.IGNORECASE)
        matches = []
        for note in self._filtered_notes():
            meta = parse_capsule(note.content)
            if meta is not None:
                if query in note.title.casefold() or (meta.hint and query in meta.hint.casefold()):
                    matches.append((note, meta))
            elif query in note.title.casefold() or pattern.search(note.content) is not None:
                matches.append((note, None))
        if not matches:
            ctk.CTkLabel(self.tree, text="No matching notes", font=Fonts.small, text_color=Colors.text_faint,
                         anchor="w").pack(fill="x", padx=12, pady=8)
            return
        for note, meta in sorted(matches, key=lambda item: item[0].title.casefold()):
            path = " / ".join(self._folder_path(note.folder_id))
            if meta is not None:
                badge = short_capsule_badge(meta.unlock_at)
                hint = f"{badge} · {path}" if path else badge
                self._make_row(("note", note.id), 0, note.title or "Untitled", "capsule", hint=hint)
            else:
                self._make_row(("note", note.id), 0, note.title or "Untitled", "note", hint=path)

    def _make_row(self, key: TreeKey, depth: int, text: str, icon: str, chevron: str | None = None,
                  hint: str = "") -> None:
        row = ctk.CTkFrame(self.tree, height=Metrics.row_height, corner_radius=Metrics.radius - 2,
                           fg_color="transparent")
        row.pack(fill="x", padx=(0, 6), pady=0)
        row.pack_propagate(False)
        for level in range(depth):
            ctk.CTkFrame(row, width=1, corner_radius=0, fg_color=Colors.guide).place(
                x=13 + level * Metrics.indent, y=0, relheight=1)
        indent = 4 + depth * Metrics.indent
        parts = []
        if chevron:
            chevron_label = ctk.CTkLabel(row, text="", image=icon_image(chevron, 14, "faint"), width=18)
            chevron_label.pack(side="left", padx=(indent, 0))
            parts.append(chevron_label)
        else:
            ctk.CTkFrame(row, width=18, height=1, fg_color="transparent").pack(side="left", padx=(indent, 0))
        icon_label = ctk.CTkLabel(row, text="", image=icon_image(icon, 15), width=20)
        icon_label.pack(side="left", padx=(0, 4))
        label = ctk.CTkLabel(row, text=text, font=Fonts.body, text_color=Colors.text, anchor="w")
        label.pack(side="left", fill="x", expand=True, padx=(0, 28))
        parts += [icon_label, label]
        if hint:
            label.configure(text=f"{text}   ")
            hint_label = ctk.CTkLabel(row, text=hint, font=Fonts.small, text_color=Colors.text_faint, anchor="e")
            hint_label.place(relx=1, x=-30, rely=0.5, anchor="e")
            parts.append(hint_label)
        for widget in (row, *parts):
            widget.bind("<Button-1>", lambda _e, key=key: self._on_row_click(key))
            widget.bind("<Button-3>", lambda e, key=key: self._show_context_menu(e, key))
            widget.bind("<Enter>", lambda _e, key=key: self._on_row_enter(key))
            widget.bind("<Leave>", lambda _e, key=key: self._on_row_leave(key))
        self._rows[key] = (row, label)
        self._paint_row(key)

    def _paint_row(self, key: TreeKey) -> None:
        if key not in self._rows:
            return
        row, label = self._rows[key]
        if key == self.selection:
            color = Colors.selected
        elif key == ("note", self.note_id):
            color = Colors.active
        elif key == self._hover_key:
            color = Colors.hover
        else:
            color = "transparent"
        row.configure(fg_color=color)
        label.configure(font=Fonts.body_bold if key == ("note", self.note_id) else Fonts.body)

    def _repaint_rows(self) -> None:
        for key in self._rows:
            self._paint_row(key)

    def _on_row_enter(self, key: TreeKey) -> None:
        if self._hover_key != key:
            previous, self._hover_key = self._hover_key, key
            if previous:
                self._paint_row(previous)
            self._paint_row(key)
        row, _ = self._rows[key]
        self.row_action.place(in_=row, relx=1, x=-4, rely=0.5, anchor="e")
        self.row_action.lift()

    def _on_row_leave(self, key: TreeKey) -> None:
        self.after(15, lambda: self._check_hover(key))

    def _check_hover(self, key: TreeKey) -> None:
        if key not in self._rows or self._hover_key != key:
            return
        row, _ = self._rows[key]
        pointer = row.winfo_containing(*row.winfo_pointerxy())
        name = str(pointer) if pointer is not None else ""
        if name.startswith(str(row)) or name.startswith(str(self.row_action)):
            return
        self._hover_key = None
        self.row_action.place_forget()
        self._paint_row(key)

    def _on_row_click(self, key: TreeKey) -> str:
        kind, item_id = key
        if kind == "folder":
            self._select(key)
            self.toggle_folder(item_id)
        else:
            if self.graph_visible:
                self.set_graph_view(False)
            self.open_note(item_id)
        return "break"

    def _select(self, key: TreeKey | None) -> None:
        previous, self.selection = self.selection, key
        for item in (previous, key):
            if item:
                self._paint_row(item)

    def toggle_folder(self, folder_id: int) -> None:
        self.expanded_folders.symmetric_difference_update({folder_id})
        self.refresh_tree()

    def _delete_hovered(self) -> None:
        key = self._hover_key
        if key is None:
            return
        if key[0] == "note":
            self.delete_note(key[1])
        else:
            self.delete_folder(key[1])

    def _show_context_menu(self, event, key: TreeKey | None) -> str:
        if not self.vault:
            return "break"
        if key is not None:
            self._select(key)
        else:
            self._select(None)
        menu = tk.Menu(self, tearoff=0, bg=resolve(Colors.card), fg=resolve(Colors.text),
                       activebackground=resolve(Colors.selected), activeforeground=resolve(Colors.text),
                       bd=0, relief="flat", font=Fonts.body)
        if key is None or key[0] == "folder":
            parent = key[1] if key else 0
            menu.add_command(label="New note", command=lambda: self.new_note(parent))
            menu.add_command(label="New Time Capsule…", command=lambda: self.new_time_capsule_dialog(parent))
            menu.add_command(label="New folder", command=lambda: self.new_folder(parent))
            if key:
                expanded = key[1] in self.expanded_folders
                menu.add_command(label="Collapse" if expanded else "Expand",
                                 command=lambda: self.toggle_folder(key[1]))
                menu.add_separator()
                menu.add_command(label="Export folder as .zip…", command=lambda: self.export_vault_zip(key[1]))
                menu.add_command(label="Delete folder…", command=lambda: self.delete_folder(key[1]))
            else:
                menu.add_separator()
                menu.add_command(label="Export vault as .zip…", command=lambda: self.export_vault_zip(0))
        else:
            menu.add_command(label="Open", command=lambda: self.open_note(key[1]))
            target_note = self._note(key[1])
            if target_note is not None and not is_time_capsule(target_note.content):
                menu.add_command(
                    label="Seal as Time Capsule…",
                    command=lambda nid=key[1]: self.seal_current_note_dialog(nid),
                )
            if self.vault.is_encrypted:
                menu.add_command(label="Download note…", command=lambda: self.download_note(key[1]))
            menu.add_separator()
            menu.add_command(label="Delete note…", command=lambda: self.delete_note(key[1]))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    # ---------------------------------------------------------------- search
    def queue_search(self, _event=None) -> None:
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(SEARCH_DELAY_MS, self._run_search)

    def _run_search(self) -> None:
        self._search_job = None
        self.refresh_tree()

    # ------------------------------------------------------------ knowledge graph
    def toggle_graph_view(self) -> None:
        if not self.vault:
            return
        self.set_graph_view(not self.graph_visible)

    def set_graph_view(self, visible: bool) -> None:
        self.graph_visible = bool(visible)
        for btn in (getattr(self, "graph_button", None), getattr(self, "sidebar_graph_button", None)):
            if btn is not None:
                btn.configure(
                    image=icon_image("graph", 17, "primary" if self.graph_visible else "muted"),
                    fg_color=Colors.selected if self.graph_visible else "transparent",
                )
        if self.graph_visible and self.vault is not None:
            if self.tutorial_overlay is not None and self.tutorial_overlay.active:
                self.tutorial_overlay.stop()
            self.save()
            self.graph_view.set_graph_data(
                self._all_notes, self._note_links, self.note_id, folders=self._folders
            )
            self.graph_view.grid(row=0, column=0, rowspan=3, sticky="nsew")
            self.graph_view.lift()
        else:
            if self.graph_fullscreen:
                self.set_graph_fullscreen(False)
            self.graph_view.stop()
            self.graph_view.grid_remove()

    @staticmethod
    def _sync_win32_topmost(root: tk.Misc, topmost: bool) -> None:
        """Explicitly enforce Win32 HWND_TOPMOST / HWND_NOTOPMOST so Tk cannot leave a window stuck on top."""
        if not sys.platform.startswith("win"):
            return
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
            if not hwnd:
                return
            user32.SetWindowPos.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint,
            ]
            user32.SetWindowPos.restype = ctypes.c_bool
            insert_after = ctypes.c_void_p(-1 if topmost else -2)  # HWND_TOPMOST / HWND_NOTOPMOST
            user32.SetWindowPos(
                ctypes.c_void_p(hwnd),
                insert_after,
                0,
                0,
                0,
                0,
                0x0002 | 0x0001 | 0x0010,  # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
            )
        except (AttributeError, OSError, tk.TclError):
            pass

    def toggle_graph_fullscreen(self) -> None:
        if not self.graph_visible:
            return
        self.set_graph_fullscreen(not self.graph_fullscreen)

    def set_graph_fullscreen(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.graph_fullscreen:
            return
        root = self.controller
        if enabled:
            if not self.graph_visible:
                return
            if self.sticky_mode:
                self.set_sticky_mode(False, announce=False)
            self._graph_prev_context_visible = self._context_visible
            try:
                self._graph_prev_state = str(root.state())
            except tk.TclError:
                self._graph_prev_state = "normal"
            try:
                self._graph_prev_zoomed_attr = bool(root.attributes("-zoomed"))
            except tk.TclError:
                self._graph_prev_zoomed_attr = False
            self.graph_fullscreen = True
            self.sidebar_frame.grid_remove()
            self.sidebar_divider.grid_remove()
            self.context_divider.grid_remove()
            self.context_panel.grid_remove()
            # Maximize window instead of Tk's Win32 -fullscreen, which forces HWND_TOPMOST above all apps
            try:
                root.state("zoomed")
            except tk.TclError:
                try:
                    root.attributes("-zoomed", True)
                except tk.TclError:
                    pass
            self._sync_win32_topmost(root, self.pinned)
            self.graph_view.set_fullscreen_state(True)
            self.graph_view.reset_camera()
            self.graph_view.lift()
        else:
            self.graph_fullscreen = False
            if self._graph_prev_state != "zoomed" and not self._graph_prev_zoomed_attr:
                try:
                    root.attributes("-zoomed", False)
                except tk.TclError:
                    pass
                try:
                    if str(root.state()) == "zoomed":
                        root.state("normal")
                except tk.TclError:
                    pass
            try:
                root.attributes("-topmost", self.pinned)
            except tk.TclError:
                pass
            self._sync_win32_topmost(root, self.pinned)
            if not self.sticky_mode:
                self.sidebar_frame.grid()
                self.sidebar_divider.grid()
                self._set_context_visible(self._graph_prev_context_visible)
            self.graph_view.set_fullscreen_state(False)
            if self.graph_visible:
                self.graph_view.reset_camera()

    def _open_note_from_graph(self, note_id: int) -> None:
        self.set_graph_view(False)
        self.open_note(note_id)

    def _refresh_graph_view(self) -> None:
        if not self.vault:
            return
        self.save()
        self._reload()
        self.graph_view.set_graph_data(
            self._all_notes,
            self._note_links,
            self.note_id,
            preserve_positions=False,
            folders=self._folders,
        )

    # ------------------------------------------------------------ navigation
    def _record_navigation(self, note_id: int) -> None:
        if self._navigating_history:
            return
        if self._nav_index >= 0 and self._nav_index < len(self._nav_history):
            if self._nav_history[self._nav_index] == note_id:
                self._update_nav_buttons()
                return
            self._nav_history = self._nav_history[: self._nav_index + 1]
        if not self._nav_history or self._nav_history[-1] != note_id:
            self._nav_history.append(note_id)
            if len(self._nav_history) > 100:
                self._nav_history = self._nav_history[-100:]
        self._nav_index = len(self._nav_history) - 1
        self._update_nav_buttons()

    def _prune_navigation_history(self, removed_note_ids: set[int]) -> None:
        if not self._nav_history or not removed_note_ids:
            return
        new_history: list[int] = []
        new_index = -1
        for idx, nid in enumerate(self._nav_history):
            if nid in removed_note_ids:
                continue
            if new_history and new_history[-1] == nid:
                if idx <= self._nav_index:
                    new_index = len(new_history) - 1
                continue
            new_history.append(nid)
            if idx <= self._nav_index:
                new_index = len(new_history) - 1
        if new_history and new_index < 0:
            new_index = 0
        self._nav_history = new_history
        self._nav_index = new_index
        self._update_nav_buttons()

    def can_go_back(self) -> bool:
        return self.vault is not None and self._nav_index > 0

    def can_go_forward(self) -> bool:
        return self.vault is not None and 0 <= self._nav_index < len(self._nav_history) - 1

    def _update_nav_buttons(self) -> None:
        if not hasattr(self, "back_button") or not hasattr(self, "forward_button"):
            return
        back_ok = self.can_go_back()
        fwd_ok = self.can_go_forward()
        self.back_button.configure(
            state="normal" if back_ok else "disabled",
            image=icon_image("arrow_left", 16, "strong" if back_ok else "muted"),
        )
        self.forward_button.configure(
            state="normal" if fwd_ok else "disabled",
            image=icon_image("arrow_right", 16, "strong" if fwd_ok else "muted"),
        )

    # -------------------------------------------------------- vault switcher
    def _close_vault_switcher(self) -> None:
        root = self.controller
        if self._vault_popover_click_bind:
            try:
                root.unbind("<Button-1>", self._vault_popover_click_bind)
            except tk.TclError:
                pass
            self._vault_popover_click_bind = None
        if self._vault_popover_esc_bind:
            try:
                root.unbind("<Escape>", self._vault_popover_esc_bind)
            except tk.TclError:
                pass
            self._vault_popover_esc_bind = None
        if self._vault_popover is not None:
            try:
                if self._vault_popover.winfo_exists():
                    self._vault_popover.destroy()
            except tk.TclError:
                pass
            self._vault_popover = None

    def _on_vault_popover_outside_click(self, event) -> None:
        pop = self._vault_popover
        if pop is None or not pop.winfo_exists():
            self._close_vault_switcher()
            return
        widget_str = str(getattr(event, "widget", ""))
        if widget_str.startswith(str(pop)) or widget_str.startswith(str(self.vault_switcher)):
            return
        self._close_vault_switcher()

    def _show_vault_switcher_menu(self, _event=None) -> str:
        if not self.vault:
            return "break"
        if self._vault_popover is not None and self._vault_popover.winfo_exists():
            self._close_vault_switcher()
            return "break"

        vaults, _ = cf.read_config() if cf.search_config() else ([], "")
        current = self.vault.name
        ordered = sorted(vaults, key=lambda n: (n != current, n.casefold()))

        pop = ctk.CTkFrame(
            self,
            width=252,
            fg_color=Colors.card,
            border_width=1,
            border_color=Colors.border,
            corner_radius=Metrics.radius_lg,
        )
        self._vault_popover = pop

        ctk.CTkLabel(
            pop, text="SWITCH VAULT", font=Fonts.section, text_color=Colors.text_faint, anchor="w"
        ).pack(fill="x", padx=12, pady=(10, 4))

        max_rows = min(len(ordered), 6)
        list_h = max(36, max_rows * 34 + 4)
        if len(ordered) > 6:
            list_container = ctk.CTkScrollableFrame(
                pop,
                fg_color="transparent",
                corner_radius=0,
                width=228,
                height=list_h,
                scrollbar_button_color=Colors.border,
                scrollbar_button_hover_color=Colors.text_faint,
            )
            list_container.pack(fill="x", padx=6, pady=(0, 4))
        else:
            list_container = ctk.CTkFrame(pop, fg_color="transparent")
            list_container.pack(fill="x", padx=6, pady=(0, 4))

        for name in ordered:
            is_active = name == current
            is_fs = cf.is_filesystem_vault(name)
            row = ctk.CTkFrame(
                list_container,
                height=32,
                corner_radius=Metrics.radius - 1,
                fg_color=Colors.selected if is_active else "transparent",
                cursor="arrow" if is_active else "hand2",
            )
            row.pack(fill="x", pady=1)
            row.pack_propagate(False)

            ico = ctk.CTkLabel(
                row,
                text="",
                image=icon_image("folder" if is_fs else "lock", 14, "primary" if is_active else "muted"),
                width=22,
                cursor="arrow" if is_active else "hand2",
            )
            ico.pack(side="left", padx=(6, 4))
            lbl = ctk.CTkLabel(
                row,
                text=name,
                font=Fonts.body_bold if is_active else Fonts.body,
                text_color=Colors.text,
                anchor="w",
                cursor="arrow" if is_active else "hand2",
            )
            lbl.pack(side="left", fill="x", expand=True)
            tag_text = "Active" if is_active else ("Folder" if is_fs else "Vault")
            tag = ctk.CTkLabel(
                row,
                text=tag_text,
                font=Fonts.small,
                text_color=Colors.primary if is_active else Colors.text_faint,
                anchor="e",
                cursor="arrow" if is_active else "hand2",
            )
            tag.pack(side="right", padx=(4, 8))

            if not is_active:
                def _select(_e=None, target=name) -> None:
                    self._close_vault_switcher()
                    self.switch_vault(target)

                for part in (row, ico, lbl, tag):
                    part.bind("<Button-1>", _select)
                    part.bind("<Enter>", lambda _e, r=row: r.configure(fg_color=Colors.hover))
                    part.bind("<Leave>", lambda _e, r=row: r.configure(fg_color="transparent"))

        ctk.CTkFrame(pop, height=1, fg_color=Colors.border).pack(fill="x", padx=10, pady=4)

        def _action_row(icon_name: str, text: str, cmd) -> None:
            btn = ctk.CTkButton(
                pop,
                text=text,
                image=icon_image(icon_name, 14, "muted"),
                compound="left",
                anchor="w",
                height=30,
                corner_radius=Metrics.radius - 1,
                fg_color="transparent",
                hover_color=Colors.hover,
                text_color=Colors.text,
                font=Fonts.small,
                command=lambda: (self._close_vault_switcher(), cmd()),
            )
            btn.pack(fill="x", padx=6, pady=(0, 3))

        _action_row("edit", "Rename current vault…", self.rename_current_vault_dialog)
        _action_row("arrow_left", "All vaults (Welcome)…", lambda: self.lock(navigate=True))
        ctk.CTkFrame(pop, height=4, fg_color="transparent").pack()

        pop.place(x=12, y=50)
        pop.lift()
        self._vault_popover_click_bind = self.controller.bind(
            "<Button-1>", self._on_vault_popover_outside_click, add="+"
        )
        self._vault_popover_esc_bind = self.controller.bind(
            "<Escape>", lambda _e: self._close_vault_switcher(), add="+"
        )
        return "break"

    def switch_vault(self, target_name: str) -> None:
        """Close the current vault and switch to ``target_name``."""
        if not self.vault or target_name == self.vault.name:
            return
        if cf.is_filesystem_vault(target_name):
            self.lock(navigate=False)
            cf.update_config(target_name)
            self.controller.show_frame("MainView", context={"vault_name": target_name, "password": ""})
        else:
            self.lock(navigate=False)
            self.controller.show_frame("LoginView", context={"vault_name": target_name})

    def rename_current_vault_dialog(self) -> None:
        if not self.vault:
            return
        old_name = self.vault.name
        is_enc = self.vault.is_encrypted
        dlg = Dialog(self, "Rename vault", width=380)
        subtitle = (
            f"Choose a new name for “{old_name}”. Encrypted vaults lock briefly so the database file can be renamed."
            if is_enc
            else f"Choose a new display name for “{old_name}”."
        )
        dlg.heading("Rename vault", subtitle)
        field_label(dlg.body, "Vault name").pack(fill="x", pady=(14, 4))
        entry = text_entry(dlg.body, old_name)
        entry.pack(fill="x")
        entry.insert(0, old_name)
        entry.select_range(0, "end")
        err = ctk.CTkLabel(dlg.body, text="", font=Fonts.small, text_color=Colors.error, anchor="w")
        err.pack(fill="x", pady=(6, 0))

        def accept() -> None:
            new_name = entry.get().strip()
            if not new_name or new_name == old_name:
                dlg.close()
                return
            if is_enc:
                self.lock(navigate=False)
                try:
                    cleaned = cf.rename_vault(old_name, new_name)
                except (ValueError, FileExistsError, OSError) as exc:
                    err.configure(text=str(exc))
                    return
                dlg.close()
                self.controller.show_frame("LoginView", context={"vault_name": cleaned})
            else:
                try:
                    cleaned = cf.rename_vault(old_name, new_name)
                except (ValueError, FileExistsError, OSError) as exc:
                    err.configure(text=str(exc))
                    return
                dlg.close()
                if self.vault:
                    self.vault.name = cleaned
                    self.vault_label.configure(text=cleaned)
                    self._update_breadcrumb()
                    self.status.configure(text=f"Renamed vault to {cleaned}", text_color=Colors.text_faint)

        row = dlg.actions()
        primary_button(row, "Rename", accept, width=96).pack(side="right")
        secondary_button(row, "Cancel", dlg.close, width=86).pack(side="right", padx=(0, 8))
        entry.bind("<Return>", lambda _e: accept())
        dlg.present()
        dlg.after(60, entry.focus_set)

    def navigate_back(self) -> None:
        if not self.can_go_back():
            return
        while self._nav_index > 0:
            self._nav_index -= 1
            target_id = self._nav_history[self._nav_index]
            if self._note(target_id) is None:
                self._reload()
            if self._note(target_id) is not None:
                self._navigating_history = True
                try:
                    self.open_note(target_id, record_history=False)
                finally:
                    self._navigating_history = False
                self._update_nav_buttons()
                return
            self._nav_history.pop(self._nav_index)
        self._update_nav_buttons()

    def navigate_forward(self) -> None:
        if not self.can_go_forward():
            return
        while self._nav_index < len(self._nav_history) - 1:
            self._nav_index += 1
            target_id = self._nav_history[self._nav_index]
            if self._note(target_id) is None:
                self._reload()
            if self._note(target_id) is not None:
                self._navigating_history = True
                try:
                    self.open_note(target_id, record_history=False)
                finally:
                    self._navigating_history = False
                self._update_nav_buttons()
                return
            self._nav_history.pop(self._nav_index)
            self._nav_index -= 1
        self._update_nav_buttons()

    # ----------------------------------------------------------------- notes
    def open_note(self, note_id: int, record_history: bool = True) -> None:
        if not self.vault:
            return
        if note_id == self.note_id and self._note(note_id) is not None:
            if record_history:
                self._record_navigation(note_id)
            return
        self.save()
        if not self._all_notes:
            self._reload()
        note = self._note(note_id)
        if not note:
            self._reload()
            note = self._note(note_id)
            if not note:
                return
        prev_note = self._note(self.note_id)
        was_large = prev_note is not None and len(prev_note.content) > 200_000
        self.note_id = note.id
        self.folder_id = note.folder_id
        self._saved_title = note.title
        if record_history:
            self._record_navigation(note.id)
        else:
            self._update_nav_buttons()
        self.empty_state.grid_forget()
        capsule_meta = parse_capsule(note.content)
        if capsule_meta is not None:
            self._capsule_open = True
            self._set_title_text(note.title)
            self.md_controller.reset()
            self._set_editor_text("")
            self.empty_hint.place_forget()
            self._empty_hint_hidden = True
            self.capsule_overlay.show_capsule(note.title, capsule_meta)
            if capsule_meta.is_ready():
                self.status.configure(text="Time Capsule ready to open!", text_color=Colors.primary)
            else:
                self.status.configure(text="Sealed Time Capsule", text_color=Colors.text_faint)
        else:
            self._capsule_open = False
            self.capsule_overlay.hide()
            self._set_title_text(note.title)
            self.md_controller.reset()
            self._set_editor_text(note.content)
            if was_large:
                self._release_memory()
            self.editor.mark_set("insert", "1.0")
            self.editor.see("1.0")
            self.render_markdown()
            if self.md_controller.reading_mode:
                self.status.configure(text="Reading mode", text_color=Colors.primary)
            else:
                self.status.configure(text=f"Edited {note.updated_at}" if note.updated_at else "", text_color=Colors.text_faint)
        self._update_breadcrumb()
        previous_expanded = set(self.expanded_folders)
        self._expand_to(note.folder_id)
        self.selection = ("note", note.id)
        if previous_expanded != self.expanded_folders or ("note", note.id) not in self._rows:
            self.refresh_tree()
        else:
            self._repaint_rows()
        self.show_backlinks()

    def _show_empty_state(self) -> None:
        self.note_id = None
        self._capsule_open = False
        self.capsule_overlay.hide()
        self.md_controller.reset()
        self._set_title_text("")
        self._set_editor_text("")
        self.breadcrumb.configure(text="")
        self.status.configure(text="")
        self.empty_state.grid(row=0, column=0, rowspan=3, sticky="nsew")
        self.empty_state.lift()
        self.show_backlinks()

    def _update_breadcrumb(self) -> None:
        parts = [self.vault.name if self.vault else "", *self._folder_path(self.folder_id)]
        self.breadcrumb.configure(text="  /  ".join(part for part in parts if part))

    def new_note(self, folder_id: int | None = None) -> None:
        if not self.vault:
            return
        if self.graph_visible:
            self.set_graph_view(False)
        if self.md_controller.reading_mode:
            self.set_reading_mode(False, announce=False)
        self.save()
        folder_id = self._target_folder() if folder_id is None else folder_id
        existing = {note.title.casefold() for note in self._all_notes}
        title, number = "Untitled", 1
        while title.casefold() in existing:
            number += 1
            title = f"Untitled {number}"
        note_id = self.vault.create_note(title, folder_id=folder_id)
        self._reload()
        self._expand_to(folder_id)
        self.refresh_tree()
        self.open_note(note_id)
        self.title.focus_set()
        self.title.select_range(0, "end")

    def new_time_capsule_dialog(self, folder_id: int | None = None) -> NewCapsuleDialog | None:
        """Open a starter-prompt dialog to write a new Time Capsule note."""
        if not self.vault:
            return None
        target_folder = self._target_folder() if folder_id is None else folder_id

        def on_create(title: str, body: str) -> None:
            if not self.vault:
                return
            if self.graph_visible:
                self.set_graph_view(False)
            if self.md_controller.reading_mode:
                self.set_reading_mode(False, announce=False)
            self.save()
            existing = {note.title.casefold() for note in self._all_notes}
            unique_title, num = title, 1
            while unique_title.casefold() in existing:
                num += 1
                unique_title = f"{title} {num}"
            nid = self.vault.create_note(unique_title, body, folder_id=target_folder)
            self._reload()
            self._expand_to(target_folder)
            self.refresh_tree()
            self.open_note(nid)
            self.editor.focus_set()
            self.status.configure(
                text="Write your message, then click the hourglass (Ctrl+Shift+T) to seal",
                text_color=Colors.primary,
            )

        dlg = NewCapsuleDialog(self, on_create)
        dlg.present()
        return dlg

    def seal_current_note_dialog(self, note_id: int | None = None) -> SealCapsuleDialog | None:
        """Open the Time Capsule sealing dialog for the active (or specified) note."""
        if not self.vault:
            return None
        target_id = note_id if note_id is not None else self.note_id
        if target_id is None:
            return self.new_time_capsule_dialog()
        if target_id == self.note_id and not self._capsule_open:
            self.save()
        note = self._note(target_id)
        if note is None:
            return None
        if is_time_capsule(note.content):
            self.open_note(target_id)
            self.status.configure(text="This note is already sealed as a Time Capsule", text_color=Colors.text_faint)
            return None

        dlg = SealCapsuleDialog(
            self,
            note.title,
            on_seal=lambda unlock_dt, hint: self.seal_note(target_id, unlock_dt, hint=hint),
        )
        dlg.present()
        return dlg

    def seal_note(self, note_id: int, unlock_at, *, hint: str = "") -> bool:
        """Encrypt and seal ``note_id`` until ``unlock_at``, persisting immediately to the vault."""
        if not self.vault:
            return False
        if note_id == self.note_id and not self._capsule_open:
            self.save()
        note = self._note(note_id)
        if note is None or is_time_capsule(note.content):
            return False
        try:
            sealed_content = seal_capsule(note.content, unlock_at, hint=hint)
        except ValueError as exc:
            self.status.configure(text=str(exc), text_color=Colors.error)
            return False
        self.vault.save_note(note.id, note.title, sealed_content, note.folder_id)
        self._reload()
        self.refresh_tree()
        if self.note_id == note.id:
            self.note_id = None
            self.open_note(note.id, record_history=False)
        self.status.configure(
            text=f"Time Capsule sealed until {unlock_at.strftime('%b %d, %Y')}",
            text_color=Colors.primary,
        )
        return True

    def _unseal_current_capsule(self, force: bool = False) -> bool:
        """Decrypt and restore the currently viewed Time Capsule note."""
        if not self.vault or self.note_id is None:
            return False
        note = self._note(self.note_id)
        if note is None:
            return False
        meta = parse_capsule(note.content)
        if meta is None:
            return False
        try:
            plaintext = unseal_capsule(note.content, force=force)
        except CapsuleLockedError as exc:
            self.status.configure(text=str(exc), text_color=Colors.error)
            return False
        except ValueError as exc:
            self.status.configure(text=f"Could not open Time Capsule: {exc}", text_color=Colors.error)
            return False

        self.vault.save_note(note.id, note.title, plaintext, note.folder_id)
        self._capsule_open = False
        self.capsule_overlay.hide()
        self._reload()
        self.refresh_tree()
        target_id = note.id
        self.note_id = None
        self.open_note(target_id, record_history=False)
        sealed_str = meta.sealed_at.strftime("%b %d, %Y")
        action = "Seal broken early" if force else "Time Capsule opened"
        self.status.configure(text=f"{action} · Originally sealed {sealed_str}", text_color=Colors.primary)
        return True

    def delete_current_note(self) -> None:
        if self.note_id:
            self.delete_note(self.note_id)

    def delete_note(self, note_id: int) -> None:
        note = self._note(note_id)
        if not note:
            return
        title = note.title or "Untitled"
        confirm(self, "Delete note", f"“{title}” will be permanently deleted.", "Delete",
                lambda: self._delete_note_now(note_id))

    def _delete_note_now(self, note_id: int) -> None:
        if not self.vault:
            return
        if note_id == self.note_id:
            self._cancel_save()
            self.note_id = None
        self.vault.delete_note(note_id)
        if self.selection == ("note", note_id):
            self.selection = None
        self._prune_navigation_history({note_id})
        self._reload()
        self.refresh_tree()
        if self.note_id is None:
            self._open_fallback_note()
        self._release_memory()
        self.status.configure(text="Note deleted", text_color=Colors.text_faint)

    def _open_fallback_note(self) -> None:
        if self._all_notes:
            self.open_note(self._all_notes[0].id)
        else:
            self._show_empty_state()

    # --------------------------------------------------------------- folders
    def new_folder(self, parent_id: int | None = None) -> None:
        """Create a folder through an in-app dialog with live duplicate checks."""
        if not self.vault:
            return
        parent_id = self._target_folder() if parent_id is None else parent_id
        location = " / ".join(self._folder_path(parent_id)) or self.vault.name
        dialog = Dialog(self, "New folder")
        dialog.heading("New folder", f"Inside {location}")
        name = text_entry(dialog.body, "Folder name")
        name.pack(fill="x", pady=(16, 0))
        validation = ctk.CTkLabel(dialog.body, text="", font=Fonts.small, text_color=Colors.error, anchor="w",
                                  height=18)
        validation.pack(fill="x", pady=(4, 0))
        row = dialog.actions()
        create_button = primary_button(row, "Create", lambda: create(), width=96)
        create_button.pack(side="right")
        secondary_button(row, "Cancel", dialog.close, width=86).pack(side="right", padx=(0, 8))

        def problem() -> str:
            value = name.get().strip()
            if not value:
                return ""
            if self.vault.folder_name_exists(value, parent_id):
                return f"A folder named “{value}” already exists here."
            return ""

        def validate(_event=None) -> None:
            message = problem()
            validation.configure(text=message)
            name.configure(border_color=Colors.error if message else Colors.border)
            create_button.configure(state="disabled" if message or not name.get().strip() else "normal")

        def create() -> None:
            validate()
            if create_button.cget("state") == "disabled":
                return
            try:
                folder_id = self.vault.create_folder(name.get(), parent_id)
            except DuplicateNameError as error:
                validation.configure(text=str(error))
                return
            except ValueError as error:
                validation.configure(text=str(error))
                return
            dialog.close()
            self._reload()
            self._expand_to(parent_id)
            self.expanded_folders.add(folder_id)
            self.selection = ("folder", folder_id)
            self.refresh_tree()

        name.bind("<KeyRelease>", validate)
        name.bind("<Return>", lambda _e: create())
        dialog.validate = validate
        validate()
        dialog.present()
        dialog.after(60, name.focus_set)

    def delete_folder(self, folder_id: int) -> None:
        folder = self._folder(folder_id)
        if not folder or not self.vault:
            return
        ids = set(self.vault.descendant_folder_ids(folder_id))
        note_count = sum(1 for note in self._all_notes if note.folder_id in ids)
        sub_count = len(ids) - 1
        details = []
        if note_count:
            details.append(f"{note_count} note{'s' if note_count != 1 else ''}")
        if sub_count:
            details.append(f"{sub_count} sub-folder{'s' if sub_count != 1 else ''}")
        contents = f" and {' and '.join(details)} inside it" if details else ""
        confirm(self, "Delete folder", f"“{folder.name}”{contents} will be permanently deleted.", "Delete",
                lambda: self._delete_folder_now(folder_id, ids))

    def _delete_folder_now(self, folder_id: int, ids: set[int]) -> None:
        if not self.vault:
            return
        removed_note_ids = {note.id for note in self._all_notes if note.folder_id in ids}
        open_note = self._note(self.note_id)
        if open_note and open_note.folder_id in ids:
            self._cancel_save()
            self.note_id = None
        self.vault.delete_folder(folder_id)
        self.expanded_folders -= ids
        if self.selection and self.selection[0] == "folder" and self.selection[1] in ids:
            self.selection = None
        self._prune_navigation_history(removed_note_ids)
        self._reload()
        self.refresh_tree()
        if self.note_id is None:
            self._open_fallback_note()
        self._release_memory()
        self.status.configure(text="Folder deleted", text_color=Colors.text_faint)

    # ------------------------------------------------------------------ save
    def queue_save(self, event=None) -> None:
        if self.note_id is None or self._capsule_open or self.md_controller.reading_mode or (
            event is not None
            and event.keysym
            in {
                "Control_L", "Control_R", "Shift_L", "Shift_R", "Alt_L", "Alt_R",
                "Up", "Down", "Left", "Right", "Prior", "Next", "Home", "End",
                "Escape", "Caps_Lock",
            }
        ):
            return
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(AUTOSAVE_DELAY_MS, self.save)
        if self.status.cget("text") != "Editing…":
            self.status.configure(text="Editing…", text_color=Colors.text_faint)

    def _cancel_save(self) -> None:
        if self._save_job:
            self.after_cancel(self._save_job)
            self._save_job = None

    def save(self, _event=None):
        self._cancel_save()
        if not (self.vault and self.note_id) or self._capsule_open:
            return "break"
        title = self.title.get().strip() or "Untitled"
        content = self.editor.get("1.0", "end-1c")
        note = self._note(self.note_id)
        if note and note.title == title and note.content == content:
            return "break"
        self.vault.save_note(self.note_id, title, content, self.folder_id)
        updated = Note(
            self.note_id,
            self.folder_id,
            title,
            content,
            note.is_markdown if note else True,
            note.created_at if note else "",
            note.updated_at if note else "",
            note.extension if note else ".md",
        )
        self._all_notes = [updated if item.id == self.note_id else item for item in self._all_notes]
        self._note_links[self.note_id] = {link.casefold() for link in Vault.links(content)}
        duplicate = any(other.id != self.note_id and other.title.casefold() == title.casefold()
                        for other in self._all_notes)
        if duplicate:
            self.status.configure(text="Another note has this title", text_color=Colors.error)
        else:
            self.status.configure(text="Saved", text_color=Colors.text_faint)
        if title != self._saved_title:
            self._saved_title = title
            if ("note", self.note_id) in self._rows:
                self._rows[("note", self.note_id)][1].configure(text=title)
            self.show_backlinks()
        return "break"

    # ------------------------------------------------------------- markdown
    def _update_empty_hint(self, _event=None) -> None:
        should_hide = bool(
            self.note_id is None
            or self.md_controller.reading_mode
            or self.editor._textbox.compare("end-1c", ">", "1.200")
            or self.editor.get("1.0", "1.200").strip()
        )
        if getattr(self, "_empty_hint_hidden", None) == should_hide:
            return
        self._empty_hint_hidden = should_hide
        if should_hide:
            self.empty_hint.place_forget()
        else:
            self.empty_hint.place(relx=0.5, rely=0.3, anchor="center")

    def render_markdown(self, _event=None) -> None:
        self._update_empty_hint()
        self.md_controller.render()

    def _apply_editor_theme(self) -> None:
        """Re-resolve plain-Tk colours that CustomTkinter does not manage."""
        self.md_controller.set_font_family(self._editor_family)
        self.md_controller.apply_theme()
        self.graph_view.apply_theme()
        if self.tutorial_overlay is not None and self.tutorial_overlay.active:
            self.tutorial_overlay.apply_theme()
        self.render_markdown()

    def toggle_editor_mode(self) -> None:
        if self.md_controller.reading_mode:
            self.set_reading_mode(False, announce=False)
        self.md_controller.set_live_preview(not self.md_controller.live_preview)
        mode_label = "Live Preview" if self.md_controller.live_preview else "Source mode"
        self.status.configure(text=mode_label, text_color=Colors.text_faint)

    def toggle_reading_mode(self) -> None:
        self.set_reading_mode(not self.md_controller.reading_mode)

    def set_reading_mode(self, enabled: bool, announce: bool = True) -> None:
        if enabled:
            self.save()
        self.title.configure(state="readonly" if enabled else "normal")
        self.md_controller.set_reading_mode(enabled)
        self.reading_mode_button.configure(
            image=icon_image("book", 17, "primary" if enabled else "muted"),
            fg_color=Colors.selected if enabled else "transparent",
        )
        self._update_empty_hint()
        if announce and self.note_id is not None:
            if enabled:
                self.status.configure(text="Reading mode", text_color=Colors.primary)
            else:
                self.status.configure(text="Editing", text_color=Colors.text_faint)

    def _resolve_image_bytes(self, target: str) -> bytes | None:
        if not self.vault:
            return None
        return self.vault.get_attachment(target)

    def _store_pasted_image(self, raw_bytes: bytes, ext: str, name_hint: str) -> str | None:
        if not self.vault or self.note_id is None:
            return None
        try:
            rel_path = self.vault.save_attachment(raw_bytes, ext, name_hint)
        except (OSError, ValueError) as exc:
            self.status.configure(text=f"Could not save image: {exc}", text_color=Colors.error)
            return None
        kind_label = "GIF" if ext.lower() == ".gif" else "image"
        self.status.configure(text=f"Pasted {kind_label}", text_color=Colors.text_faint)
        return rel_path

    def insert_image_dialog(self) -> None:
        """Open a file picker to insert one or more images or animated GIFs into the current note."""
        if not self.vault or self.note_id is None or self.md_controller.reading_mode:
            return
        paths = filedialog.askopenfilenames(
            parent=self.winfo_toplevel(),
            title="Insert image or GIF",
            filetypes=[
                ("Images & GIFs", "*.png *.jpg *.jpeg *.gif *.webp *.bmp"),
                ("Animated GIF", "*.gif"),
                ("PNG / JPEG / WebP", "*.png *.jpg *.jpeg *.webp *.bmp"),
            ],
        )
        if not paths:
            return
        inserted = 0
        for raw_path in paths:
            try:
                raw_bytes, ext, stem = load_image_file(raw_path)
            except (OSError, ValueError) as exc:
                self.status.configure(text=f"Could not read image: {exc}", text_color=Colors.error)
                continue
            if self.md_controller.insert_image_bytes(raw_bytes, ext, stem, render_now=False):
                inserted += 1
        if inserted:
            self._update_empty_hint()
            self.md_controller.render()
            self.queue_save()
            self.editor.focus_set()

    def _on_copied_image(self, _target: str) -> None:
        self.status.configure(text="Copied image to clipboard", text_color=Colors.text_faint)

    def open_image_viewer(self, target: str) -> ImageViewerDialog | None:
        """Open ``target`` in the interactive image viewer (zoom, pan, rotate, crop, save)."""
        if not self.vault or not target:
            return None
        raw = self._resolve_image_bytes(target)
        if not raw:
            self.status.configure(text="Could not load image", text_color=Colors.error)
            return None
        if self.image_viewer_dialog is not None and self.image_viewer_dialog.winfo_exists():
            self.image_viewer_dialog.close()

        def on_save_edited(new_bytes: bytes, ext: str) -> None:
            if not self.vault:
                return
            self.vault.update_attachment(target, new_bytes, extension=ext)
            self.md_controller.clear_media_cache()
            self.md_controller._invalidate_render_cache(clear_widgets=True)
            self.md_controller.render()
            self.status.configure(text="Saved edited image", text_color=Colors.text_faint)

        try:
            dlg = ImageViewerDialog(
                self,
                raw,
                target=target,
                readonly=False,
                on_save=on_save_edited,
                on_copy=lambda: self._on_copied_image(target),
                list_history=lambda: self.vault.attachment_history(target) if self.vault else [],
                load_revision=lambda rev_id: self.vault.get_attachment_revision(target, rev_id) if self.vault else None,
            )
        except ValueError as exc:
            self.status.configure(text=f"Could not open image: {exc}", text_color=Colors.error)
            return None
        self.image_viewer_dialog = dlg
        dlg.present()
        return dlg

    def _on_copy_feedback(self, message: str) -> None:
        self.status.configure(text=message, text_color=Colors.text_faint)

    def copy_selection_or_note(self) -> bool:
        """Copy the current editor selection (text and/or images), or the entire note if nothing is selected."""
        if not self.vault or self.note_id is None or self._capsule_open:
            return False
        tb = self.editor._textbox
        if tb.tag_ranges("sel") or self.md_controller.selected_or_active_image_target():
            return self.md_controller.copy_selection()
        return self.copy_current_note()

    def copy_current_note(self) -> bool:
        """Copy the entire open note (title, text, and any embedded images) to the OS clipboard."""
        if not self.vault or self.note_id is None or self._capsule_open:
            return False
        return self.md_controller.copy_all(title=self.title.get())

    def _on_note_zoom_wheel(self, event) -> str | None:
        if self.vault is None or self.note_id is None or self.graph_visible:
            return None
        return self.md_controller.handle_zoom_wheel(event)

    def zoom_in(self) -> float | None:
        if self.vault is None or self.note_id is None or self.graph_visible:
            return None
        return self.md_controller.zoom_in()

    def zoom_out(self) -> float | None:
        if self.vault is None or self.note_id is None or self.graph_visible:
            return None
        return self.md_controller.zoom_out()

    def reset_zoom(self) -> float | None:
        if self.vault is None or self.note_id is None or self.graph_visible:
            return None
        return self.md_controller.reset_zoom()

    def _on_editor_zoom_change(self, level: float) -> None:
        self._editor_zoom = level
        pct = round(level * 100)
        title_size = max(12, round(26 * level))
        title_height = max(32, round(48 * level))
        self.title.configure(font=(FONT_FAMILY, title_size, "bold"), height=title_height)
        self.zoom_badge.configure(text=f"{pct}%")
        if pct == 100:
            self.zoom_badge.grid_remove()
        else:
            self.zoom_badge.grid()
        if self._zoom_save_job:
            try:
                self.after_cancel(self._zoom_save_job)
            except tk.TclError:
                pass
        self._zoom_save_job = self.after(250, self._persist_editor_zoom)

    def _persist_editor_zoom(self) -> None:
        self._zoom_save_job = None
        cf.set_preference("editor_zoom", f"{self._editor_zoom:.2f}")

    def _show_editor_context_menu(self, event, image_target: str | None = None) -> str:
        if not self.vault or self.note_id is None:
            return "break"
        tb = self.editor._textbox
        has_sel = bool(tb.tag_ranges("sel"))
        readonly = self.md_controller.reading_mode
        img_target = (
            image_target
            or self.md_controller.image_target_at_event(event)
            or self.md_controller.selected_or_active_image_target()
        )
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
        if img_target:
            menu.add_command(
                label="View / Edit image…",
                command=lambda t=img_target: self.open_image_viewer(t),
            )
            menu.add_command(
                label="Copy image",
                command=lambda t=img_target: self.md_controller.copy_image(t),
            )
            if not readonly:
                menu.add_command(
                    label="Edit image Markdown",
                    command=lambda t=img_target, ev=event: self.md_controller.focus_image_markdown(t, ev),
                )
            menu.add_separator()
        if not readonly:
            menu.add_command(
                label="Cut",
                state="normal" if has_sel else "disabled",
                command=lambda: tb.event_generate("<<Cut>>"),
            )
        menu.add_command(
            label="Copy",
            state="normal" if (has_sel or bool(img_target)) else "disabled",
            command=(
                (lambda t=img_target: self.md_controller.copy_image(t))
                if (not has_sel and img_target)
                else self.md_controller.copy_selection
            ),
        )
        menu.add_command(
            label="Copy note",
            command=self.copy_current_note,
        )
        menu.add_command(
            label="Select all",
            command=lambda: (tb.tag_add("sel", "1.0", "end-1c"), tb.focus_set()),
        )
        if not readonly:
            menu.add_command(label="Paste", command=lambda: tb.event_generate("<<Paste>>"))
            menu.add_separator()
            menu.add_command(label="Insert image or GIF…", command=self.insert_image_dialog)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def _open_wikilink_target(self, raw_target: str) -> None:
        """Open the vault note targeted by a clicked wiki link or relative Markdown link."""
        cleaned = raw_target.strip().replace("\\", "/")
        if "#" in cleaned:
            cleaned = cleaned.split("#", 1)[0].strip()
        base = cleaned.rsplit("/", 1)[-1].strip()
        stem = base.removesuffix(".md").removesuffix(".markdown").strip()
        candidates = {c.casefold() for c in (cleaned, base, stem) if c}
        note = next((item for item in self._all_notes if item.title.casefold() in candidates), None)
        if note:
            self.open_note(note.id)
        else:
            self.status.configure(text=f"No note named “{raw_target.strip()}”", text_color=Colors.text_faint)

    def show_backlinks(self) -> None:
        for child in self.side.winfo_children():
            child.destroy()
        if not self.vault or not self.note_id:
            return
        title = self.title.get().strip()
        wanted = title.casefold()
        links = [
            note for note in self._all_notes
            if note.id != self.note_id and wanted in self._note_links.get(note.id, set())
        ]
        if not links:
            ctk.CTkLabel(self.side, text="No other notes link here yet.", font=Fonts.small,
                         text_color=Colors.text_sub, anchor="w", justify="left", wraplength=190).pack(
                fill="x", padx=12, pady=(0, 4))
            ctk.CTkLabel(self.side, text=f"Use [[{title or 'Note title'}]] in another note.", font=Fonts.small,
                         text_color=Colors.text_faint, anchor="w", justify="left", wraplength=190).pack(
                fill="x", padx=12)
            return
        for note in links:
            button = ctk.CTkButton(self.side, text=note.title, image=icon_image("note", 14), compound="left",
                                   anchor="w", height=28, corner_radius=Metrics.radius - 2, font=Fonts.body,
                                   fg_color="transparent", hover_color=Colors.hover, text_color=Colors.text,
                                   command=lambda note_id=note.id: self.open_note(note_id))
            button.pack(fill="x", padx=(6, 8), pady=1)

    # ------------------------------------------------------ panel & theming
    def toggle_context_panel(self) -> None:
        if self.sticky_mode:
            return
        self._auto_collapsed = False
        self._set_context_visible(not self._context_visible)

    def _set_context_visible(self, visible: bool) -> None:
        self._context_visible = visible
        if visible:
            self.context_divider.grid()
            self.context_panel.grid()
        else:
            self.context_divider.grid_remove()
            self.context_panel.grid_remove()

    def toggle_pin_window(self) -> None:
        self.set_pinned(not self.pinned)

    def set_pinned(self, pinned: bool, announce: bool = True) -> None:
        self.pinned = bool(pinned)
        root = self.controller
        try:
            root.attributes("-topmost", self.pinned)
        except tk.TclError:
            pass
        self._sync_win32_topmost(root, self.pinned)
        self.pin_button.configure(
            image=icon_image("pin", 17, "primary" if self.pinned else "muted"),
            fg_color=Colors.selected if self.pinned else "transparent",
        )
        if announce and self.note_id is not None:
            self.status.configure(
                text="Pinned on top" if self.pinned else "Unpinned",
                text_color=Colors.primary if self.pinned else Colors.text_faint,
            )

    @staticmethod
    def _parse_geometry_size(geom: str) -> tuple[int, int] | None:
        try:
            size_part = geom.split("+", 1)[0].split("-", 1)[0]
            w_str, h_str = size_part.split("x", 1)
            return int(w_str), int(h_str)
        except (ValueError, AttributeError):
            return None

    @staticmethod
    def _default_sticky_geometry(root) -> str:
        scaling = ctk.ScalingTracker.get_window_scaling(root)
        screen_w = root.winfo_screenwidth() / max(scaling, 0.5)
        w, h = 360, 420
        x = int(max(16, (screen_w - w - 32) * scaling))
        y = int(48 * scaling)
        return f"{w}x{h}+{x}+{y}"

    def _enforce_sticky_geometry(self, target_geom: str) -> None:
        self._sticky_job = None
        if not self.sticky_mode or not self.winfo_exists():
            return
        root = self.controller
        try:
            if root.attributes("-fullscreen"):
                root.attributes("-fullscreen", False)
        except tk.TclError:
            pass
        try:
            if root.attributes("-zoomed"):
                root.attributes("-zoomed", False)
        except tk.TclError:
            pass
        try:
            if root.state() != "normal":
                root.state("normal")
        except tk.TclError:
            pass
        try:
            root.minsize(260, 260)
            root.geometry(target_geom)
        except tk.TclError:
            pass

    def toggle_sticky_mode(self) -> None:
        self.set_sticky_mode(not self.sticky_mode)

    def set_sticky_mode(self, enabled: bool, announce: bool = True) -> None:
        enabled = bool(enabled)
        if enabled == self.sticky_mode:
            return
        root = self.controller
        if self._sticky_job is not None:
            try:
                self.after_cancel(self._sticky_job)
            except tk.TclError:
                pass
            self._sticky_job = None

        self.sticky_mode = enabled
        self.sticky_button.configure(
            image=icon_image("sticky", 17, "primary" if enabled else "muted"),
            fg_color=Colors.selected if enabled else "transparent",
        )
        if enabled:
            if self.tutorial_overlay is not None and self.tutorial_overlay.active:
                self.tutorial_overlay.stop()
            if self.graph_visible:
                self.set_graph_view(False)

            try:
                state = str(root.state())
            except tk.TclError:
                state = "normal"
            try:
                is_fs = bool(root.attributes("-fullscreen"))
            except tk.TclError:
                is_fs = False
            try:
                is_zoomed_attr = bool(root.attributes("-zoomed"))
            except tk.TclError:
                is_zoomed_attr = False

            self._saved_window_state = state
            self._saved_fullscreen = is_fs
            self._saved_zoomed_attr = is_zoomed_attr
            if (state == "normal" and not is_fs and not is_zoomed_attr) or not self._saved_geometry:
                try:
                    self._saved_geometry = root.geometry()
                except tk.TclError:
                    pass

            if is_fs:
                try:
                    root.attributes("-fullscreen", False)
                except tk.TclError:
                    pass
            if is_zoomed_attr:
                try:
                    root.attributes("-zoomed", False)
                except tk.TclError:
                    pass
            if state != "normal":
                try:
                    root.state("normal")
                except tk.TclError:
                    pass
            root.update_idletasks()

            self._pre_sticky_context_visible = self._context_visible
            self.sidebar_frame.grid_remove()
            self.sidebar_divider.grid_remove()
            self.context_divider.grid_remove()
            self.context_panel.grid_remove()
            self._context_visible = False
            self.editor_bar.grid_configure(padx=(12, 8), pady=(4, 0))
            self.title.grid_configure(padx=(12, 12), pady=(2, 2))
            self.editor.grid_configure(padx=(12, 4), pady=(0, 8))
            root.minsize(260, 260)

            parsed = self._parse_geometry_size(self._sticky_geometry or "")
            if parsed is not None and 240 <= parsed[0] <= 560 and 240 <= parsed[1] <= 640:
                target_geom = self._sticky_geometry  # type: ignore[assignment]
            else:
                target_geom = self._default_sticky_geometry(root)

            root.geometry(target_geom)
            self._sticky_job = self.after(25, lambda g=target_geom: self._enforce_sticky_geometry(g))
            self.set_pinned(True, announce=False)
            if announce and self.note_id is not None:
                self.status.configure(text="Sticky note", text_color=Colors.primary)
        else:
            try:
                cur_state = str(root.state())
            except tk.TclError:
                cur_state = "normal"
            try:
                cur_fs = bool(root.attributes("-fullscreen"))
            except tk.TclError:
                cur_fs = False
            if cur_state == "normal" and not cur_fs:
                try:
                    cand = root.geometry()
                    parsed = self._parse_geometry_size(cand)
                    if parsed is not None and parsed[0] <= 560 and parsed[1] <= 640:
                        self._sticky_geometry = cand
                except tk.TclError:
                    pass

            self.sidebar_frame.grid()
            self.sidebar_divider.grid()
            self.editor_bar.grid_configure(padx=(24, 12), pady=(6, 0))
            self.title.grid_configure(padx=(24, 28), pady=(4, 2))
            self.editor.grid_configure(padx=(24, 8), pady=(0, 12))
            self._set_context_visible(self._pre_sticky_context_visible)
            default_min = getattr(root, "_default_minsize", (940, 580))
            root.minsize(*default_min)
            if self._saved_geometry:
                root.geometry(self._saved_geometry)
            root.update_idletasks()
            if self._saved_window_state == "zoomed":
                try:
                    root.state("zoomed")
                except tk.TclError:
                    pass
            if self._saved_zoomed_attr:
                try:
                    root.attributes("-zoomed", True)
                except tk.TclError:
                    pass
            if self._saved_fullscreen:
                try:
                    root.attributes("-fullscreen", True)
                except tk.TclError:
                    pass
            self.set_pinned(False, announce=False)
            if announce and self.note_id is not None:
                self.status.configure(text="", text_color=Colors.text_faint)

    def _on_resize(self, _event=None) -> None:
        if self.sticky_mode or self.graph_fullscreen:
            return
        logical = self.winfo_width() / ctk.ScalingTracker.get_widget_scaling(self)
        if logical <= 1:  # not mapped yet
            return
        if logical < NARROW_WIDTH and self._context_visible:
            self._auto_collapsed = True
            self._set_context_visible(False)
        elif logical >= NARROW_WIDTH and self._auto_collapsed:
            self._auto_collapsed = False
            self._set_context_visible(True)
        if self.tutorial_overlay is not None and self.tutorial_overlay.active:
            self.tutorial_overlay.reposition()

    # -------------------------------------------------------------- tutorial
    def _build_tutorial_steps(self) -> list[TutorialStep]:
        return [
            TutorialStep(
                key="new_note",
                title="New Note (Ctrl+N)",
                description="Create a fresh Markdown note inside your currently selected folder.",
                widget_getter=lambda: getattr(self, "new_note_button", None),
            ),
            TutorialStep(
                key="new_folder",
                title="New Folder (Ctrl+Shift+N)",
                description="Organize your notes into nested folders and sub-folders.",
                widget_getter=lambda: getattr(self, "new_folder_button", None),
            ),
            TutorialStep(
                key="filter",
                title="Search & File Filter (Ctrl+F)",
                description="Search note titles and contents, or filter the sidebar tree by file type.",
                widget_getter=lambda: getattr(self, "filter_button", None),
            ),
            TutorialStep(
                key="navigation",
                title="Navigate Back & Forward (Alt+Left / Right)",
                description="Jump back and forth through the history of notes and [[wiki-links]] you open.",
                widget_getter=lambda: getattr(self, "back_button", None),
            ),
            TutorialStep(
                key="copy_zoom",
                title="Copy Text & Images · Note Zoom",
                description="Copy selected text, real images, or entire notes (Ctrl+C) to paste into other apps. Pinch on your touchpad or press Ctrl+Scroll / Ctrl+0 to zoom notes smoothly.",
                widget_getter=lambda: getattr(self, "copy_note_button", None),
            ),
            TutorialStep(
                key="insert_image",
                title="Images, GIFs & Image Editor (Ctrl+Shift+I)",
                description="Insert images or animated GIFs from disk or clipboard. Click any image to zoom, rotate, crop, save, or rewind previous saved edits via History (H).",
                widget_getter=lambda: getattr(self, "insert_image_button", None),
            ),
            TutorialStep(
                key="time_capsule",
                title="Time Capsule (Ctrl+Shift+T)",
                description="Write a message to your future self and seal it until a chosen date. Its text stays encrypted and hidden until the countdown ends.",
                widget_getter=lambda: getattr(self, "capsule_button", None),
            ),
            TutorialStep(
                key="reading_mode",
                title="Reading Mode (Ctrl+R)",
                description="Lock editing so you can read notes without accidental typing.",
                widget_getter=lambda: getattr(self, "reading_mode_button", None),
            ),
            TutorialStep(
                key="graph_view",
                title="Knowledge Graph (Ctrl+G)",
                description="Explore [[wiki-links]] in 2D or 3D, switch Hierarchy / Folder / Topics colors under Forces, play Timelapse, press F11 for fullscreen, or hit Refresh to re-space nodes.",
                widget_getter=lambda: getattr(self, "graph_button", None),
            ),
            TutorialStep(
                key="sticky_pin",
                title="Sticky Note & Pin on Top",
                description="Shrink the window (including maximized or fullscreen) into a small floating note (Ctrl+Shift+S), or pin it above other windows (Ctrl+Shift+P).",
                widget_getter=lambda: getattr(self, "sticky_button", None),
            ),
            TutorialStep(
                key="backlinks",
                title="Backlinks Panel",
                description="Toggle the right-hand panel to see every note that references the current note.",
                widget_getter=lambda: getattr(self, "context_panel_button", None),
            ),
            TutorialStep(
                key="themes",
                title="Themes & Custom Color Palettes",
                description="Toggle Light/Dark mode here, or open Settings (Ctrl+,) for 8 built-in themes (Nord, Catppuccin, Gruvbox, Rosé Pine, Solarized, Forest, Monochrome) and a Custom Color Palette editor.",
                widget_getter=lambda: getattr(self, "theme_button", None),
            ),
            TutorialStep(
                key="footer_controls",
                title="Settings, Export & Lock",
                description="Open Settings (Ctrl+,) for themes, palettes, fonts and updates, export .zip backups, or lock your vault (Ctrl+L).",
                widget_getter=lambda: getattr(self, "settings_button", None),
            ),
        ]

    def start_tutorial(self) -> None:
        """Launch the comic-cloud button walkthrough from step 1."""
        if not self.vault or self.tutorial_overlay is None:
            return
        if self.image_viewer_dialog is not None and self.image_viewer_dialog.winfo_exists():
            self.image_viewer_dialog.close()
        self.image_viewer_dialog = None
        if self.theme_customizer_dialog is not None and self.theme_customizer_dialog.winfo_exists():
            self.theme_customizer_dialog.close()
        if self.settings_dialog is not None and self.settings_dialog.winfo_exists():
            self.settings_dialog.close()
        if self.sticky_mode:
            self.set_sticky_mode(False, announce=False)
        if self.graph_visible:
            self.set_graph_view(False)
        self.tutorial_overlay.start(0)

    def _on_tutorial_finished(self) -> None:
        cf.set_preference("tutorial_completed", "1")

    def toggle_theme(self) -> None:
        self.change_theme("Light" if ctk.get_appearance_mode() == "Dark" else "Dark")

    def change_theme(self, value: str) -> None:
        ctk.set_appearance_mode(value.lower())
        cf.set_preference("theme", value.lower())
        self.after(20, self._apply_editor_theme)
        self.after(25, self._refresh_settings_theme_tiles)

    def change_color_theme(self, value: str) -> None:
        palette = apply_color_theme(value)
        cf.set_preference("color_theme", palette)
        self.after(20, self._apply_editor_theme)
        self._refresh_settings_theme_tiles()

    def _refresh_settings_theme_tiles(self) -> None:
        if not self._settings_theme_tiles or self.settings_dialog is None or not self.settings_dialog.winfo_exists():
            return
        active_id = current_color_theme()
        is_dark = ctk.get_appearance_mode() == "Dark"
        for tile, dots, lbl, theme_id in self._settings_theme_tiles:
            if not tile.winfo_exists():
                continue
            is_active = theme_id == active_id
            tile.configure(
                fg_color=Colors.selected if is_active else Colors.sidebar,
                border_width=2 if is_active else 1,
                border_color=Colors.primary if is_active else Colors.border,
            )
            lbl.configure(font=Fonts.small_bold if is_active else Fonts.small)
            dots.configure(bg=resolve(Colors.selected if is_active else Colors.sidebar))
            dots.delete("all")
            bg_c, side_c, pri_c, _txt_c = theme_preview_swatches(theme_id, is_dark)
            border_c = resolve(Colors.border)
            for idx, hex_col in enumerate((bg_c, side_c, pri_c)):
                cx = 6 + idx * 9
                dots.create_oval(cx - 4, 3, cx + 4, 11, fill=hex_col, outline=border_c, width=1)

    def open_theme_customizer(self) -> None:
        """Open the custom colour palette editor with live preview."""
        if not self.vault:
            return
        if self.theme_customizer_dialog is not None and self.theme_customizer_dialog.winfo_exists():
            self.theme_customizer_dialog.reveal()
            return
        owner = self.settings_dialog if (self.settings_dialog is not None and self.settings_dialog.winfo_exists()) else self

        def on_live_update() -> None:
            self._apply_editor_theme()
            self._refresh_settings_theme_tiles()

        dialog = ThemeCustomizerDialog(
            owner,
            on_apply=on_live_update,
            on_revert=on_live_update,
        )
        self.theme_customizer_dialog = dialog
        dialog.present()

    def change_editor_font(self, family: str) -> None:
        self._editor_family = family
        cf.set_preference("editor_font", family)
        self._apply_editor_theme()

    # -------------------------------------------------------------- settings
    def show_settings(self) -> None:
        if not self.vault:
            return
        if self.settings_dialog is not None and self.settings_dialog.winfo_exists():
            self.settings_dialog.reveal()
            return
        dialog = Dialog(self, "Settings", width=420)
        self.settings_dialog = dialog
        self._settings_theme_tiles = []
        dialog.heading("Settings")

        scaling = ctk.ScalingTracker.get_window_scaling(self)
        screen_h = self.winfo_screenheight() / max(scaling, 0.5)
        if screen_h < 820:
            container = ctk.CTkScrollableFrame(
                dialog.body,
                fg_color="transparent",
                corner_radius=0,
                height=min(470, int(screen_h * 0.62)),
                scrollbar_button_color=Colors.border,
                scrollbar_button_hover_color=Colors.text_faint,
            )
            container.pack(fill="both", expand=True)
        else:
            container = ctk.CTkFrame(dialog.body, fg_color="transparent")
            container.pack(fill="both", expand=True)

        def section(text: str) -> None:
            ctk.CTkLabel(container, text=text, font=Fonts.section, text_color=Colors.text_faint,
                         anchor="w").pack(fill="x", pady=(10, 4))

        section("APPEARANCE")
        field_label(container, "Theme").pack(fill="x", pady=(0, 4))

        theme_grid = ctk.CTkFrame(container, fg_color="transparent")
        theme_grid.pack(fill="x")
        for col in range(3):
            theme_grid.grid_columnconfigure(col, weight=1)

        for idx, (theme_id, label) in enumerate(zip(COLOR_THEMES, COLOR_THEME_LABELS)):
            r, c = divmod(idx, 3)
            tile = ctk.CTkFrame(
                theme_grid,
                height=30,
                corner_radius=Metrics.radius,
                fg_color=Colors.sidebar,
                border_width=1,
                border_color=Colors.border,
                cursor="hand2",
            )
            tile.grid(
                row=r,
                column=c,
                sticky="ew",
                padx=(0 if c == 0 else 3, 3 if c < 2 else 0),
                pady=2,
            )
            tile.grid_propagate(False)
            dots = tk.Canvas(tile, width=30, height=14, highlightthickness=0, bd=0, cursor="hand2")
            dots.pack(side="left", padx=(7, 5), pady=7)
            lbl = ctk.CTkLabel(tile, text=label, font=Fonts.small, text_color=Colors.text, anchor="w")
            lbl.pack(side="left", fill="x", expand=True, padx=(0, 4))
            for widget in (tile, dots, lbl):
                widget.bind("<Button-1>", lambda _e, tid=theme_id: self.change_color_theme(tid))
            self._settings_theme_tiles.append((tile, dots, lbl, theme_id))

        self._refresh_settings_theme_tiles()

        self.customize_palette_button = secondary_button(
            container,
            "Customize color palette…",
            self.open_theme_customizer,
            image=icon_image("palette", 15),
            compound="left",
            anchor="w",
        )
        self.customize_palette_button.pack(fill="x", pady=(6, 0))

        field_label(container, "Appearance").pack(fill="x", pady=(10, 4))
        theme = ctk.CTkSegmentedButton(
            container, values=["Light", "Dark", "System"], command=self.change_theme, height=32,
            corner_radius=Metrics.radius, font=Fonts.body, fg_color=Colors.sidebar,
            selected_color=Colors.selected, selected_hover_color=Colors.active,
            unselected_color=Colors.sidebar, unselected_hover_color=Colors.hover, text_color=Colors.text,
        )
        saved_theme = cf.get_preference("theme", ctk.get_appearance_mode().lower()).capitalize()
        theme.set(saved_theme if saved_theme in {"Light", "Dark", "System"} else ctk.get_appearance_mode())
        theme.pack(fill="x")
        field_label(container, "Editor font").pack(fill="x", pady=(10, 4))
        font = ctk.CTkOptionMenu(
            container, values=list(EDITOR_FONTS), command=self.change_editor_font, height=32,
            corner_radius=Metrics.radius, font=Fonts.body, dropdown_font=Fonts.body, fg_color=Colors.input_bg,
            button_color=Colors.input_bg, button_hover_color=Colors.hover, text_color=Colors.text,
            dropdown_fg_color=Colors.card, dropdown_hover_color=Colors.hover, dropdown_text_color=Colors.text,
        )
        font.set(self._editor_family)
        font.pack(fill="x")

        section("IMPORT & EXPORT")
        export_btn = secondary_button(
            container, "Export vault as .zip…", lambda: self.export_vault_zip(0),
            image=icon_image("export", 15), compound="left", anchor="w",
        )
        export_btn.pack(fill="x", pady=3)
        export_all_btn = secondary_button(
            container, "Export all vaults backup (.snbak)…", self.export_all_vaults_backup,
            image=icon_image("export", 15), compound="left", anchor="w",
        )
        export_all_btn.pack(fill="x", pady=3)
        for label, action in (("Import Markdown file…", self.import_markdown),
                              ("Import folder of notes…", self.import_directory),
                              ("Merge another vault…", self.import_database),
                              ("Import portable backup (.snbak)…", self.import_all_vaults_backup)):
            button = secondary_button(container, label, action, image=icon_image("import", 15), compound="left",
                                      anchor="w")
            button.pack(fill="x", pady=3)

        section("HELP")
        self.view_tutorial_button = secondary_button(
            container, "View tutorial", self.start_tutorial,
            image=icon_image("help", 15), compound="left", anchor="w",
        )
        self.view_tutorial_button.pack(fill="x", pady=3)

        section("UPDATES")
        update_status = ctk.CTkLabel(
            container,
            text=f"Current version: v{APP_VERSION}",
            font=Fonts.small,
            text_color=Colors.text_sub,
            anchor="w",
            justify="left",
            wraplength=350,
        )
        update_status.pack(fill="x", pady=(0, 6))
        pending_release: list[ReleaseInfo | None] = [None]

        def install_update(release: ReleaseInfo) -> None:
            if not (sys.platform.startswith("win") and release.installer_url):
                webbrowser.open(release.html_url)
                return
            update_btn.configure(state="disabled", text="Downloading update…")
            update_status.configure(text=f"Downloading v{release.version}…", text_color=Colors.text_sub)

            def on_progress(done: int, total: int) -> None:
                if not dialog.winfo_exists():
                    return
                if total > 0:
                    pct = int(done * 100 / total)
                    mb = done / (1024 * 1024)
                    total_mb = total / (1024 * 1024)
                    msg = f"Downloading v{release.version}: {mb:.1f} / {total_mb:.1f} MB ({pct}%)"
                else:
                    msg = f"Downloading v{release.version}: {done / (1024 * 1024):.1f} MB"
                self.after(0, lambda m=msg: update_status.configure(text=m) if dialog.winfo_exists() else None)

            def worker() -> None:
                try:
                    installer_path = download_installer(release, on_progress=on_progress)
                except Exception as exc:
                    err = str(exc) or "Update download failed."
                    self.after(
                        0,
                        lambda: (
                            update_status.configure(text=err, text_color=Colors.error),
                            update_btn.configure(state="normal", text=f"Retry update (v{release.version})"),
                        )
                        if dialog.winfo_exists()
                        else None,
                    )
                    return

                def finish_and_restart() -> None:
                    try:
                        if dialog.winfo_exists():
                            dialog.close()
                        self.lock(navigate=False)
                        launch_windows_installer(installer_path)
                        self.controller.destroy()
                    except Exception as exc:
                        self.status.configure(text=f"Could not launch installer: {exc}", text_color=Colors.error)

                self.after(0, finish_and_restart)

            threading.Thread(target=worker, daemon=True).start()

        def on_update_click() -> None:
            if pending_release[0] is not None:
                install_update(pending_release[0])
                return
            update_btn.configure(state="disabled", text="Checking…")
            update_status.configure(text=f"Checking GitHub Releases (v{APP_VERSION})…", text_color=Colors.text_sub)

            def worker() -> None:
                try:
                    release = check_for_update(APP_VERSION)
                except Exception as exc:
                    err = str(exc) or "Could not check for updates."
                    self.after(
                        0,
                        lambda: (
                            update_status.configure(text=err, text_color=Colors.error),
                            update_btn.configure(state="normal", text="Check for updates"),
                        )
                        if dialog.winfo_exists()
                        else None,
                    )
                    return

                def apply_result() -> None:
                    if not dialog.winfo_exists():
                        return
                    if release is None:
                        update_status.configure(
                            text=f"You are on the latest version (v{APP_VERSION}).",
                            text_color=Colors.success,
                        )
                        update_btn.configure(state="normal", text="Check for updates")
                    else:
                        pending_release[0] = release
                        if sys.platform.startswith("win") and release.installer_url:
                            label = f"Update & Restart (v{release.version})"
                            msg = f"Version {release.version} is ready to install."
                        else:
                            label = f"Download v{release.version}…"
                            msg = f"Version {release.version} is available on GitHub."
                        update_status.configure(text=msg, text_color=Colors.primary)
                        update_btn.configure(state="normal", text=label)

                self.after(0, apply_result)

            threading.Thread(target=worker, daemon=True).start()

        update_btn = secondary_button(
            container, "Check for updates", on_update_click,
            image=icon_image("import", 15), compound="left", anchor="w",
        )
        update_btn.pack(fill="x", pady=3)

        row = dialog.actions()
        primary_button(row, "Done", dialog.close, width=96).pack(side="right")
        dialog.present()

    # ---------------------------------------------------------------- import & export
    def export_all_vaults_backup(self) -> None:
        from datetime import date
        self.save()
        default_name = f"SecureNotes-Backup-{date.today().isoformat()}{cf.PORTABLE_BUNDLE_EXT}"
        dest = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(),
            title="Export all vaults as portable backup",
            initialfile=default_name,
            defaultextension=cf.PORTABLE_BUNDLE_EXT,
            filetypes=[("Secure Notes Backup", f"*{cf.PORTABLE_BUNDLE_EXT}"), ("All files", "*.*")],
        )
        if not dest:
            return
        try:
            count = cf.export_portable_bundle(dest)
        except (ValueError, OSError) as exc:
            self.status.configure(text=str(exc) or "Could not export backup", text_color=Colors.error)
            return
        self.status.configure(
            text=f"Exported {count} vault{'s' if count != 1 else ''} to {Path(dest).name}",
            text_color=Colors.text_faint,
        )

    def import_all_vaults_backup(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self.winfo_toplevel(),
            title="Import Secure Notes portable backup",
            filetypes=[("Secure Notes Backup", f"*{cf.PORTABLE_BUNDLE_EXT}"), ("ZIP archive", "*.zip"), ("All files", "*.*")],
        )
        if not chosen:
            return
        try:
            restored = cf.import_portable_bundle(chosen)
        except (ValueError, OSError) as exc:
            self.status.configure(text=str(exc) or "Could not import backup", text_color=Colors.error)
            return
        self.status.configure(
            text=f"Imported {len(restored)} vault{'s' if len(restored) != 1 else ''}: {', '.join(restored)}",
            text_color=Colors.primary,
        )

    def download_note(self, note_id: int, destination: Path | str | None = None) -> bool:
        """Download a single note from an encrypted database vault to a file on disk."""
        if not self.vault or not self.vault.is_encrypted:
            return False
        if note_id == self.note_id:
            self.save()
        note = self._note(note_id)
        if not note:
            self._reload()
            note = self._note(note_id)
            if not note:
                return False
        title = note.title or "Untitled"
        default_name = f"{safe_filename(title)}.md"
        if destination is None:
            chosen = filedialog.asksaveasfilename(
                parent=self.winfo_toplevel(),
                title=f"Download “{title}”",
                initialfile=default_name,
                defaultextension=".md",
                filetypes=[("Markdown", "*.md"), ("Text", "*.txt")],
            )
            if not chosen:
                return False
            dest_path = Path(chosen)
        else:
            dest_path = Path(destination)
        try:
            self.vault.export_note(note_id, dest_path)
        except (OSError, ValueError) as error:
            self.status.configure(text=f"Download failed: {error}", text_color=Colors.error)
            return False
        self.status.configure(text=f"Downloaded {dest_path.name}", text_color=Colors.text_faint)
        return True

    def export_vault_zip(self, folder_id: int = 0) -> None:
        """Export the vault (or a folder subtree) as a unencrypted Markdown .zip archive."""
        if not self.vault:
            return
        self.save()
        folder = self._folder(folder_id) if folder_id else None
        subject = folder.name if folder else self.vault.name
        default_name = f"{safe_filename(subject)}.zip"
        confirm(
            self,
            f"Export “{subject}” as .zip",
            "This creates an unencrypted .zip archive containing your Markdown notes and folder hierarchy. "
            "Anyone with access to the exported file will be able to read its contents.",
            "Choose location…",
            lambda: self._export_zip_to_file(folder_id, default_name),
            danger=False,
        )

    def _export_zip_to_file(self, folder_id: int, default_name: str) -> None:
        if not self.vault:
            return
        path = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(),
            title="Export Markdown .zip",
            initialfile=default_name,
            defaultextension=".zip",
            filetypes=[("ZIP archive", "*.zip")],
        )
        if not path:
            return
        try:
            count = self.vault.export_zip(Path(path), folder_id=folder_id)
        except (OSError, ValueError) as error:
            self.status.configure(text=f"Export failed: {error}", text_color=Colors.error)
            return
        self.status.configure(
            text=f"Exported {count} note{'s' if count != 1 else ''} to {Path(path).name}",
            text_color=Colors.text_faint,
        )

    def import_markdown(self) -> None:
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(),
                                          filetypes=[("Markdown", "*.md *.markdown"), ("Text", "*.txt")])
        if not path or not self.vault:
            return
        try:
            source = Path(path)
            note_id = self.vault.create_note(source.stem, source.read_text(encoding="utf-8"), self._target_folder())
        except (OSError, UnicodeError):
            self.status.configure(text="That file could not be read as UTF-8 text.", text_color=Colors.error)
            return
        self._reload()
        self.refresh_tree()
        self.open_note(note_id)

    def import_directory(self) -> None:
        """Import Markdown and text files while preserving directory hierarchy."""
        location = filedialog.askdirectory(parent=self.winfo_toplevel(), title="Import a folder of notes")
        if not location or not self.vault:
            return
        root = Path(location)
        sources = sorted(path for path in root.rglob("*")
                         if path.is_file() and path.suffix.lower() in {".md", ".markdown", ".txt"})
        images = sorted(path for path in root.rglob("*")
                        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS)
        if not sources and not images:
            self.status.configure(text="No Markdown or text files in that folder.", text_color=Colors.text_faint)
            return
        for img_path in images:
            try:
                raw_bytes, ext, stem = load_image_file(img_path)
                self.vault.save_attachment(raw_bytes, ext, stem)
            except (OSError, ValueError):
                continue
        base = self._target_folder()
        folders = {(folder.parent_id, folder.name.casefold()): folder.id for folder in self.vault.folders()}
        imported = failed = 0
        for source in sources:
            folder_id = base
            for segment in source.relative_to(root).parent.parts:
                key = (folder_id, segment.casefold())
                if key not in folders:
                    folders[key] = self.vault.create_folder(segment, folder_id)
                folder_id = folders[key]
            try:
                self.vault.create_note(source.stem, source.read_text(encoding="utf-8"), folder_id)
                imported += 1
            except (OSError, UnicodeError):
                failed += 1
        self._reload()
        self._expand_to(base)
        self.refresh_tree()
        message = f"Imported {imported} note{'s' if imported != 1 else ''}"
        if failed:
            message += f", {failed} skipped"
        self.status.configure(text=message, text_color=Colors.text_faint)

    def import_database(self) -> None:
        """Ask for a compatible, encrypted vault and merge it into this vault."""
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(), title="Choose a Secure Notes database",
                                          filetypes=[("Secure Notes database", "*.db")])
        if not path or not self.vault:
            return
        dialog = Dialog(self, "Merge vault")
        dialog.heading("Merge another vault", f"{Path(path).name} is opened read-only and is not changed.")
        password = ctk.CTkEntry(dialog.body, placeholder_text="Source vault password", show="●",
                                height=Metrics.control_height, corner_radius=Metrics.radius,
                                border_color=Colors.border, fg_color=Colors.input_bg, text_color=Colors.text,
                                font=Fonts.body)
        password.pack(fill="x", pady=(16, 4))
        status = ctk.CTkLabel(dialog.body, text="", font=Fonts.small, text_color=Colors.error, anchor="w")
        status.pack(fill="x")

        def merge() -> None:
            if not password.get():
                status.configure(text="Enter the source vault password.")
                return
            try:
                imported, skipped = self.vault.merge_database(Path(path), password.get())
            except (OSError, ValueError) as error:
                status.configure(text=str(error))
                password.delete(0, "end")
                return
            password.delete(0, "end")
            dialog.close()
            self._reload()
            self.refresh_tree()
            self.status.configure(text=f"Merged {imported} note{'s' if imported != 1 else ''}, "
                                       f"skipped {skipped}", text_color=Colors.text_faint)

        row = dialog.actions()
        primary_button(row, "Merge", merge, width=96).pack(side="right")
        secondary_button(row, "Cancel", dialog.close, width=86).pack(side="right", padx=(0, 8))
        password.bind("<Return>", lambda _e: merge())
        dialog.present()
        dialog.after(60, password.focus_set)
