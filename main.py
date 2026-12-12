import ctypes
import sys
import threading
import webbrowser

import customtkinter as ctk

import app.core.config as cf
from app.UI.brand import APP_NAME, APP_USER_MODEL_ID
from app.UI.components import set_window_icon
from app.core.updater import ReleaseInfo, check_for_update, download_installer, launch_windows_installer
from app.UI.brand import APP_NAME, APP_USER_MODEL_ID, APP_VERSION
from app.UI.components import Dialog, primary_button, secondary_button, set_window_icon
from app.UI.login_view import LoginView
from app.UI.main_view import MainView
from app.UI.setup_view import SetupView
from app.UI.styles import Colors, Fonts, Metrics, apply_color_theme, load_theme_preferences
from app.UI.welcome_view import WelcomeView

AUTO_UPDATE_POLL_MS = 30 * 60 * 1000  # 30 minutes


def _register_windows_app_id() -> None:
    """Give the process its own taskbar identity so Windows shows our icon, not Python's."""
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except (AttributeError, OSError):
            pass


class MainApp(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=Colors.bg)
        self.title(APP_NAME)
        # Calling iconbitmap also stops CustomTkinter replacing the icon with its own.
        set_window_icon(self)
        self._fit_to_screen()

        self.update_dialog: Dialog | None = None
        self._prompted_release_version: str | None = None
        self._update_check_in_progress = False
        self._update_poll_job: str | None = None
        self._update_defer_job: str | None = None

        self.container = ctk.CTkFrame(self, fg_color=Colors.bg, corner_radius=0)
        self.container.pack(fill="both", expand=True)
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

        self.frames = {}
        for view in (WelcomeView, SetupView, LoginView, MainView):
            frame = view(parent=self.container, controller=self)
            self.frames[view.__name__] = frame
            frame.grid(row=0, column=0, sticky="nsew")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.show_frame("WelcomeView")

        if "unittest" not in sys.modules:
            self._update_poll_job = self.after(1500, self._poll_for_updates)

    def _fit_to_screen(self) -> None:
        """Open at a comfortable size for the current monitor and DPI scaling."""
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        screen_w = self.winfo_screenwidth() / scaling
        screen_h = self.winfo_screenheight() / scaling
        width = int(min(1320, max(960, screen_w * 0.78)))
        height = int(min(840, max(600, screen_h * 0.8)))
        width, height = int(min(width, screen_w - 40)), int(min(height, screen_h - 80))
        x = int((screen_w - width) / 2 * scaling)
        y = int((screen_h - height) / 3 * scaling)
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
        self._default_minsize = (min(940, width), min(580, height))
        self.minsize(*self._default_minsize)

    def show_frame(self, page_name, context=None):
        self._current_page = page_name
        frame = self.frames[page_name]
        if hasattr(frame, "update_view"):
            frame.update_view(context)
        if getattr(self, "_current_page", page_name) == page_name:
            frame.tkraise()

    def _poll_for_updates(self) -> None:
        self._update_poll_job = None
        if not self.winfo_exists():
            return
        self.check_for_updates_async()
        self._update_poll_job = self.after(AUTO_UPDATE_POLL_MS, self._poll_for_updates)

    def check_for_updates_async(self, force: bool = False) -> None:
        """Fetch the latest GitHub release in the background and prompt if a newer version exists."""
        if self._update_check_in_progress or not self.winfo_exists():
            return
        self._update_check_in_progress = True

        def worker() -> None:
            try:
                release = check_for_update(APP_VERSION)
            except Exception:
                release = None
            finally:
                self._update_check_in_progress = False
            if release is not None:
                try:
                    self.after(0, lambda r=release: self._on_auto_update_found(r, force=force))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_auto_update_found(self, release: ReleaseInfo, force: bool = False) -> None:
        if not self.winfo_exists():
            return
        if not force and self._prompted_release_version == release.version:
            return
        mv = self.frames.get("MainView")
        if mv is not None and getattr(mv, "tutorial_overlay", None) is not None and mv.tutorial_overlay.active:
            if self._update_defer_job is not None:
                try:
                    self.after_cancel(self._update_defer_job)
                except Exception:
                    pass
            self._update_defer_job = self.after(2000, lambda: self._on_auto_update_found(release, force=force))
            return
        self.show_update_prompt(release)

    def show_update_prompt(self, release: ReleaseInfo) -> Dialog:
        """Present a modal dialog asking the user to update to ``release``."""
        self._prompted_release_version = release.version
        if self.update_dialog is not None and self.update_dialog.winfo_exists():
            self.update_dialog.reveal()
            return self.update_dialog

        dialog = Dialog(self, "Update Available", width=440)
        self.update_dialog = dialog
        dialog.heading(
            f"Update Available — v{release.version}",
            f"A newer version of {APP_NAME} (v{release.version}) is available on GitHub. "
            f"You are currently running v{APP_VERSION}. Would you like to update now?",
        )

        notes_text = (release.body or "").strip()
        if notes_text:
            ctk.CTkLabel(
                dialog.body,
                text="WHAT'S NEW",
                font=Fonts.section,
                text_color=Colors.text_faint,
                anchor="w",
            ).pack(fill="x", pady=(14, 4))
            notes_box = ctk.CTkTextbox(
                dialog.body,
                height=140,
                wrap="word",
                font=Fonts.small,
                fg_color=Colors.sidebar,
                text_color=Colors.text,
                border_width=1,
                border_color=Colors.border,
                corner_radius=Metrics.radius,
                scrollbar_button_color=Colors.border,
                scrollbar_button_hover_color=Colors.text_faint,
            )
            notes_box.pack(fill="x")
            notes_box.insert("1.0", notes_text)
            notes_box.configure(state="disabled")
            dialog.release_notes_box = notes_box

        status_label = ctk.CTkLabel(
            dialog.body,
            text="",
            font=Fonts.small,
            text_color=Colors.text_sub,
            anchor="w",
            justify="left",
            wraplength=390,
        )
        status_label.pack(fill="x", pady=(10, 0))

        can_silent_install = sys.platform.startswith("win") and bool(release.installer_url)
        confirm_label = "Update & Restart" if can_silent_install else f"Download v{release.version}…"

        row = dialog.actions()

        def on_confirm() -> None:
            if not can_silent_install:
                webbrowser.open(release.html_url)
                dialog.close()
                return
            update_btn.configure(state="disabled", text="Downloading…")
            later_btn.configure(state="disabled")
            status_label.configure(text=f"Downloading v{release.version}…", text_color=Colors.text_sub)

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
                self.after(0, lambda m=msg: status_label.configure(text=m) if dialog.winfo_exists() else None)

            def worker() -> None:
                try:
                    installer_path = download_installer(release, on_progress=on_progress)
                except Exception as exc:
                    err = str(exc) or "Update download failed."
                    self.after(
                        0,
                        lambda: (
                            status_label.configure(text=err, text_color=Colors.error),
                            update_btn.configure(state="normal", text="Retry Update"),
                            later_btn.configure(state="normal"),
                        )
                        if dialog.winfo_exists()
                        else None,
                    )
                    return

                def finish_and_restart() -> None:
                    try:
                        if dialog.winfo_exists():
                            dialog.close()
                        self.frames["MainView"].lock(navigate=False)
                        launch_windows_installer(installer_path)
                        self.destroy()
                    except Exception as exc:
                        mv = self.frames.get("MainView")
                        if mv is not None and hasattr(mv, "status"):
                            mv.status.configure(text=f"Could not launch installer: {exc}", text_color=Colors.error)

                self.after(0, finish_and_restart)

            threading.Thread(target=worker, daemon=True).start()

        update_btn = primary_button(row, confirm_label, on_confirm, width=156)
        update_btn.pack(side="right")
        later_btn = secondary_button(row, "Later", dialog.close, width=86)
        later_btn.pack(side="right", padx=(0, 8))
        dialog.update_btn = update_btn
        dialog.later_btn = later_btn
        dialog.status_label = status_label
        dialog.present()
        return dialog

    def _cancel_update_jobs(self) -> None:
        for attr in ("_update_poll_job", "_update_defer_job"):
            job = getattr(self, attr, None)
            setattr(self, attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass

    def on_close(self) -> None:
        """Flush pending edits and close the vault before exiting."""
        self._cancel_update_jobs()
        self.frames["MainView"].lock(navigate=False)
        self.destroy()

    def destroy(self) -> None:
        self._cancel_update_jobs()
        super().destroy()


def _initial_theme() -> str:
    theme = cf.get_preference("theme", "dark").lower()
    return theme if theme in {"dark", "light", "system"} else "dark"


if __name__ == "__main__":
    _register_windows_app_id()
    apply_color_theme(load_theme_preferences())
    ctk.set_appearance_mode(_initial_theme())
    app = MainApp()
    app.mainloop()
