"""Vault picker: open, search, filter, rename, create or delete local vaults."""

from datetime import date
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

import app.core.config as cf
from .brand import APP_NAME, APP_VERSION, icon_image, logo_image
from .components import (
    Dialog,
    confirm,
    field_label,
    icon_button,
    primary_button,
    secondary_button,
    text_entry,
)
from .styles import Colors, Fonts, Metrics


class WelcomeView(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color=Colors.bg, corner_radius=0)
        self.controller = controller
        self._filter_mode: str = "All"  # "All" | "Vault" | "Folder"
        self._build()

    def _build(self) -> None:
        theme = icon_button(self, "theme", self._toggle_theme, "Toggle light / dark")
        theme.place(relx=1, x=-16, y=14, anchor="ne")

        column = ctk.CTkFrame(self, fg_color="transparent", width=400)
        column.place(relx=0.5, rely=0.47, anchor="center")

        self.logo = logo_image(52)
        ctk.CTkLabel(column, text="", image=self.logo).pack(pady=(0, 10))
        ctk.CTkLabel(column, text=APP_NAME, font=Fonts.display, text_color=Colors.text).pack()
        ctk.CTkLabel(
            column, text="Private notes stored on your device.", font=Fonts.body, text_color=Colors.text_sub,
        ).pack(pady=(4, 18))

        header = ctk.CTkFrame(column, fg_color="transparent")
        header.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(header, text="VAULTS", font=Fonts.section, text_color=Colors.text_faint).pack(side="left")

        self.filter_selector = ctk.CTkSegmentedButton(
            header,
            values=["All", "Vault", "Folder"],
            command=self._on_filter_change,
            height=24,
            corner_radius=Metrics.radius - 1,
            font=Fonts.small,
            fg_color=Colors.sidebar,
            selected_color=Colors.selected,
            selected_hover_color=Colors.active,
            unselected_color=Colors.sidebar,
            unselected_hover_color=Colors.hover,
            text_color=Colors.text,
        )
        self.filter_selector.set("All")
        self.filter_selector.pack(side="right")

        search_box = ctk.CTkFrame(
            column,
            fg_color=Colors.input_bg,
            border_width=1,
            border_color=Colors.border,
            corner_radius=Metrics.radius,
            height=32,
            width=400,
        )
        search_box.pack(fill="x", pady=(0, 8))
        search_box.pack_propagate(False)
        ctk.CTkLabel(search_box, text="", image=icon_image("search", 14, "faint"), width=16).pack(
            side="left", padx=(9, 2)
        )
        self.vault_search = ctk.CTkEntry(
            search_box,
            placeholder_text="Search vaults...",
            border_width=0,
            fg_color="transparent",
            text_color=Colors.text,
            font=Fonts.body,
            placeholder_text_color=Colors.text_faint,
            height=28,
        )
        self.vault_search.pack(side="left", fill="both", expand=True, padx=(0, 6), pady=1)
        self.vault_search.bind("<KeyRelease>", lambda _e: self.refresh_vault_list())
        self.vault_search.bind("<Escape>", lambda _e: (self.vault_search.delete(0, "end"), self.refresh_vault_list()))

        list_shell = ctk.CTkFrame(
            column,
            fg_color=Colors.sidebar,
            border_width=1,
            border_color=Colors.border,
            corner_radius=Metrics.radius_lg,
            width=400,
        )
        list_shell.pack(fill="x")
        self.vault_list = ctk.CTkScrollableFrame(
            list_shell,
            fg_color="transparent",
            corner_radius=0,
            width=378,
            height=205,
            scrollbar_button_color=Colors.border,
            scrollbar_button_hover_color=Colors.text_faint,
        )
        self.vault_list.pack(fill="both", expand=True, padx=4, pady=4)

        primary_button(
            column,
            "Create new vault",
            lambda: self.controller.show_frame("SetupView"),
            width=400,
            height=38,
        ).pack(fill="x", pady=(14, 0))
        secondary_button(
            column,
            "Open existing folder…",
            self.open_existing_folder,
            width=400,
            height=38,
            image=icon_image("folder", 16),
            compound="left",
        ).pack(fill="x", pady=(8, 0))

        backup_row = ctk.CTkFrame(column, fg_color="transparent", width=400)
        backup_row.pack(fill="x", pady=(8, 0))
        backup_row.grid_columnconfigure((0, 1), weight=1)
        self.import_backup_button = secondary_button(
            backup_row,
            "Import backup…",
            self.import_portable_backup,
            height=34,
            image=icon_image("import", 15),
            compound="left",
        )
        self.import_backup_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.export_backup_button = secondary_button(
            backup_row,
            "Export all vaults…",
            self.export_portable_backup,
            height=34,
            image=icon_image("export", 15),
            compound="left",
        )
        self.export_backup_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self.status = ctk.CTkLabel(column, text="", font=Fonts.small, text_color=Colors.error, wraplength=380)
        self.status.pack(pady=(8, 0))

        ctk.CTkLabel(self, text=f"v{APP_VERSION}", font=Fonts.small, text_color=Colors.text_faint).place(
            relx=0.5, rely=1, y=-14, anchor="s"
        )

    def _on_filter_change(self, value: str) -> None:
        self._filter_mode = value
        self.refresh_vault_list()

    def update_view(self, context=None) -> None:
        self.status.configure(text="")
        self.refresh_vault_list()

    def refresh_vault_list(self) -> None:
        for widget in self.vault_list.winfo_children():
            widget.destroy()
        vaults, last_open = cf.read_config() if cf.search_config() else ([], "")
        if not vaults:
            ctk.CTkLabel(
                self.vault_list,
                text="No vaults yet. Create one to get started.",
                font=Fonts.body,
                text_color=Colors.text_sub,
            ).pack(padx=16, pady=18)
            return

        query = self.vault_search.get().strip().casefold()
        filtered = []
        for name in vaults:
            is_fs = cf.is_filesystem_vault(name)
            if self._filter_mode == "Vault" and is_fs:
                continue
            if self._filter_mode == "Folder" and not is_fs:
                continue
            if query and query not in name.casefold():
                continue
            filtered.append(name)

        if not filtered:
            ctk.CTkLabel(
                self.vault_list,
                text="No matching vaults.",
                font=Fonts.body,
                text_color=Colors.text_sub,
            ).pack(padx=16, pady=18)
            return

        ordered = sorted(filtered, key=lambda name: (name != last_open, name.casefold()))
        for index, name in enumerate(ordered):
            if index:
                ctk.CTkFrame(self.vault_list, height=1, fg_color=Colors.border).pack(fill="x", padx=10)
            self._vault_row(name, name == last_open)

    def _vault_row(self, name: str, is_last: bool) -> None:
        is_fs = cf.is_filesystem_vault(name)
        row = ctk.CTkFrame(self.vault_list, fg_color="transparent", corner_radius=Metrics.radius, height=44)
        row.pack(fill="x", padx=2, pady=2)
        row.pack_propagate(False)
        icon = ctk.CTkLabel(row, text="", image=icon_image("folder" if is_fs else "lock", 17), width=28)
        icon.pack(side="left", padx=(8, 6))
        label = ctk.CTkLabel(row, text=name, font=Fonts.body_bold, text_color=Colors.text, anchor="w")
        label.pack(side="left")
        badge_parts = []
        if is_fs:
            badge_parts.append("Local folder")
        if is_last:
            badge_parts.append("Last opened")
        badge = None
        if badge_parts:
            badge = ctk.CTkLabel(
                row, text=" · ".join(badge_parts), font=Fonts.small, text_color=Colors.text_faint, anchor="w"
            )
            badge.pack(side="left", fill="x", expand=True, padx=(10, 0))
        delete = icon_button(row, "trash", lambda: self._confirm_delete(name), "Delete vault", size=28, icon_size=15)
        rename = icon_button(row, "edit", lambda: self._rename_dialog(name), "Rename vault", size=28, icon_size=15)
        hovered = False

        def enter(_event=None):
            nonlocal hovered
            if not hovered:
                hovered = True
                row.configure(fg_color=Colors.hover)
                delete.pack(side="right", padx=(2, 6))
                rename.pack(side="right", padx=(2, 0))

        def leave(_event=None):
            nonlocal hovered
            pointer = row.winfo_containing(*row.winfo_pointerxy())
            if pointer is None or not str(pointer).startswith(str(row)):
                hovered = False
                row.configure(fg_color="transparent")
                delete.pack_forget()
                rename.pack_forget()

        def open_vault(_event=None) -> None:
            if cf.is_filesystem_vault(name):
                cf.update_config(name)
                self.controller.show_frame("MainView", context={"vault_name": name, "password": ""})
            else:
                self.controller.show_frame("LoginView", context={"vault_name": name})

        click_targets = [row, icon, label] + ([badge] if badge is not None else [])
        for widget in click_targets:
            widget.bind("<Enter>", enter)
            widget.bind("<Leave>", leave)
            widget.bind("<Button-1>", open_vault)
            widget.configure(cursor="hand2")
        delete.bind("<Leave>", leave, add="+")
        rename.bind("<Leave>", leave, add="+")

    def _rename_dialog(self, old_name: str) -> None:
        dlg = Dialog(self, "Rename vault", width=380)
        dlg.heading("Rename vault", f"Choose a new name for “{old_name}”.")
        field_label(dlg.body, "Vault name").pack(fill="x", pady=(14, 4))
        entry = text_entry(dlg.body, old_name)
        entry.pack(fill="x")
        entry.insert(0, old_name)
        entry.select_range(0, "end")
        err = ctk.CTkLabel(dlg.body, text="", font=Fonts.small, text_color=Colors.error, anchor="w")
        err.pack(fill="x", pady=(6, 0))

        def accept() -> None:
            try:
                cf.rename_vault(old_name, entry.get())
            except (ValueError, FileExistsError, OSError) as exc:
                err.configure(text=str(exc))
                return
            dlg.close()
            self.status.configure(text="")
            self.refresh_vault_list()

        row = dlg.actions()
        primary_button(row, "Rename", accept, width=96).pack(side="right")
        secondary_button(row, "Cancel", dlg.close, width=86).pack(side="right", padx=(0, 8))
        entry.bind("<Return>", lambda _e: accept())
        dlg.present()
        dlg.after(60, entry.focus_set)

    def _confirm_delete(self, name: str) -> None:
        is_fs = cf.is_filesystem_vault(name)
        msg = (
            f"This permanently deletes the folder “{name}” ({cf.get_vault_dir(name)}) and every note inside it."
            if is_fs
            else f"This permanently erases “{name}” and every note inside it. Encrypted data cannot be recovered."
        )
        confirm(
            self,
            "Delete vault",
            msg,
            "Delete vault",
            lambda: self._delete(name),
            require_text=name,
        )

    def _delete(self, name: str) -> None:
        try:
            cf.delete_vault(name)
        except ValueError:
            self.status.configure(text="That vault name is invalid and was not deleted.")
            return
        except OSError:
            self.status.configure(
                text="The vault files are in use and could not be deleted. Close other copies of Secure Notes and try again."
            )
            return
        self.status.configure(text="")
        self.refresh_vault_list()

    def open_existing_folder(self) -> None:
        initial = str(cf.default_filesystem_root() if cf.default_filesystem_root().exists() else Path.home())
        chosen = filedialog.askdirectory(
            parent=self.winfo_toplevel(),
            title="Open existing folder as vault",
            initialdir=initial,
        )
        if not chosen:
            return
        try:
            vault_name, _ = cf.open_existing_filesystem_vault(Path(chosen))
        except (FileExistsError, OSError, ValueError) as exc:
            self.status.configure(text=str(exc) or "Could not open that folder as a vault.")
            return
        self.status.configure(text="")
        self.controller.show_frame("MainView", context={"vault_name": vault_name, "password": ""})

    def export_portable_backup(self) -> None:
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
            self.status.configure(text=str(exc) or "Could not export backup.", text_color=Colors.error)
            return
        self.status.configure(
            text=f"Exported {count} vault{'s' if count != 1 else ''} to {Path(dest).name}",
            text_color=Colors.success,
        )

    def import_portable_backup(self) -> None:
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
            self.status.configure(text=str(exc) or "Could not import backup.", text_color=Colors.error)
            return
        self.refresh_vault_list()
        self.status.configure(
            text=f"Imported {len(restored)} vault{'s' if len(restored) != 1 else ''}: {', '.join(restored)}",
            text_color=Colors.success,
        )

    def _toggle_theme(self) -> None:
        mode = "light" if ctk.get_appearance_mode() == "Dark" else "dark"
        ctk.set_appearance_mode(mode)
        cf.set_preference("theme", mode)
