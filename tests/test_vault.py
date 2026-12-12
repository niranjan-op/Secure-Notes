import gc
import tempfile
import unittest
import zipfile
from pathlib import Path

import secure_storage

import app.core.config as cf
from app.core.markdown import (
    analyze,
    next_list_prefix,
    parse_inline,
    plain_text,
    split_table_row,
    table_alignments,
)
from app.core.updater import is_newer_version, parse_version, release_from_payload
from app.core.vault import DuplicateNameError, Vault


class VaultTests(unittest.TestCase):
    def test_links_support_wiki_and_markdown_forms(self):
        self.assertEqual(
            Vault.links("[[Project#Plan]] [Label](notes/Reference.md) [web](https://example.com)"),
            {"Project", "Reference"},
        )

    def test_native_storage_returns_markdown_content(self):
        with tempfile.TemporaryDirectory() as directory:
            database = secure_storage.DbOperations(directory)
            self.assertTrue(database.connect("test-password", "test-vault"))
            database.add_note("First", "[[Second]]", True)
            note = database.get_all_notes()[0]
            self.assertEqual((note.title, note.content, note.is_markdown), ("First", "[[Second]]", True))
            database.close()
            del database
            gc.collect()


class VaultFolderAndDeletionTests(unittest.TestCase):
    """Exercises real encrypted storage inside an isolated LOCALAPPDATA."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._original_base = cf.base_path
        cf.base_path = self._tmp.name
        cf.update_config("alpha")
        self.assertTrue(cf.create_db("password-1", "alpha"))
        gc.collect()
        self.vault = Vault("alpha", "password-1")

    def tearDown(self):
        if self.vault:
            self.vault.close()
        self.vault = None
        gc.collect()
        cf.base_path = self._original_base
        self._tmp.cleanup()

    def test_duplicate_folder_names_are_rejected_per_parent(self):
        docs = self.vault.create_folder("Docs")
        with self.assertRaises(DuplicateNameError):
            self.vault.create_folder("  docs ")
        nested = self.vault.create_folder("Docs", docs)  # same name, different parent is fine
        self.assertNotEqual(docs, nested)
        self.assertTrue(self.vault.folder_name_exists("DOCS", 0))
        with self.assertRaises(ValueError):
            self.vault.create_folder("   ")

    def test_create_note_returns_new_id(self):
        first = self.vault.create_note("One")
        second = self.vault.create_note("Two")
        self.assertGreater(second, first)
        self.assertEqual({n.id for n in self.vault.notes()}, {first, second})

    def test_delete_folder_removes_nested_folders_and_notes(self):
        top = self.vault.create_folder("Top")
        child = self.vault.create_folder("Child", top)
        grandchild = self.vault.create_folder("Grandchild", child)
        keep = self.vault.create_note("Keep")
        self.vault.create_note("A", folder_id=top)
        self.vault.create_note("B", folder_id=grandchild)
        self.vault.delete_folder(top)
        self.assertEqual(list(self.vault.folders()), [])
        self.assertEqual([n.id for n in self.vault.notes()], [keep])

    def test_delete_vault_removes_files_and_config_entry(self):
        self.vault.create_note("Secret")
        self.vault.close()
        self.vault = None
        gc.collect()
        cf.update_config("beta")
        cf.delete_vault("alpha")
        self.assertFalse(cf.vault_path("alpha").exists())
        vaults, last_open = cf.read_config()
        self.assertEqual(vaults, ["beta"])
        self.assertEqual(last_open, "beta")

    def test_delete_vault_rejects_path_traversal(self):
        for name in ("..", "../alpha", "a/b", ""):
            with self.assertRaises(ValueError):
                cf.delete_vault(name)
        self.assertTrue(Path(cf.vault_path("alpha")).exists())

    def test_vault_name_validation(self):
        self.assertIsNone(cf.validate_vault_name("Personal"))
        self.assertIsNotNone(cf.validate_vault_name("CON"))
        self.assertIsNotNone(cf.validate_vault_name("bad:name"))

    def test_preferences_round_trip(self):
        cf.set_preference("theme", "light")
        self.assertEqual(cf.get_preference("theme"), "light")
        self.assertEqual(cf.read_config()[0], ["alpha"])

    def test_export_zip_preserves_hierarchy_and_deduplicates_filenames(self):
        eng = self.vault.create_folder("Engineering")
        sub = self.vault.create_folder("API:Specs", eng)
        self.vault.create_note("Overview", "# Overview", 0)
        self.vault.create_note("Endpoints", "GET /v1", sub)
        self.vault.create_note("Endpoints", "POST /v1", sub)  # duplicate title in same folder
        dest = Path(self._tmp.name) / "export.zip"
        count = self.vault.export_zip(dest)
        self.assertEqual(count, 3)
        with zipfile.ZipFile(dest, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("alpha/Overview.md", names)
            self.assertIn("alpha/Engineering/API-Specs/Endpoints.md", names)
            self.assertIn("alpha/Engineering/API-Specs/Endpoints (2).md", names)
            self.assertEqual(zf.read("alpha/Overview.md").decode("utf-8"), "# Overview")

    def test_encrypted_image_and_gif_attachments_persist_export_and_merge(self):
        import io
        from PIL import Image

        # Create a 2-frame animated GIF and a PNG in memory
        gif_buf = io.BytesIO()
        f1 = Image.new("RGBA", (32, 24), (255, 0, 0, 255))
        f2 = Image.new("RGBA", (32, 24), (0, 200, 80, 255))
        f1.save(gif_buf, format="GIF", save_all=True, append_images=[f2], duration=90, loop=0)
        gif_bytes = gif_buf.getvalue()

        png_buf = io.BytesIO()
        Image.new("RGBA", (48, 36), (40, 80, 220, 255)).save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()

        gif_path = self.vault.save_attachment(gif_bytes, ".gif", "demo-anim")
        png_path = self.vault.save_attachment(png_bytes, ".png", "screenshot")
        # Deduplication: saving identical bytes returns the same path
        self.assertEqual(self.vault.save_attachment(gif_bytes, ".gif", "other-name"), gif_path)
        self.assertTrue(gif_path.startswith("assets/") and gif_path.endswith(".gif"))
        self.assertTrue(png_path.startswith("assets/") and png_path.endswith(".png"))

        note_id = self.vault.create_note("Media Note", f"![anim]({gif_path})\n![shot]({png_path})")
        # Attachments must never appear as user notes
        self.assertEqual([n.id for n in self.vault.notes()], [note_id])
        self.assertEqual(self.vault.get_attachment(gif_path), gif_bytes)
        self.assertEqual(self.vault.get_attachment(Path(gif_path).name), gif_bytes)
        self.assertEqual(self.vault.get_attachment(png_path), png_bytes)

        # Reopen the encrypted vault from disk and verify attachments survive
        self.vault.close()
        self.vault = Vault("alpha", "password-1")
        self.assertEqual(self.vault.get_attachment(gif_path), gif_bytes)
        self.assertEqual(self.vault.get_attachment(png_path), png_bytes)
        self.assertEqual([n.title for n in self.vault.notes()], ["Media Note"])

        # Export zip includes assets/
        dest = Path(self._tmp.name) / "with_assets.zip"
        self.assertEqual(self.vault.export_zip(dest), 1)
        with zipfile.ZipFile(dest, "r") as zf:
            self.assertEqual(zf.read(f"alpha/{gif_path}"), gif_bytes)
            self.assertEqual(zf.read(f"alpha/{png_path}"), png_bytes)

        # Merge into a second vault preserves both notes and encrypted attachments
        cf.update_config("beta")
        self.assertTrue(cf.create_db("password-2", "beta"))
        target = Vault("beta", "password-2")
        try:
            source_db = cf.vault_path("alpha") / "alpha.db"
            imported, skipped = target.merge_database(source_db, "password-1")
            self.assertEqual((imported, skipped), (1, 0))
            self.assertEqual(target.get_attachment(gif_path), gif_bytes)
            self.assertEqual(target.get_attachment(png_path), png_bytes)
        finally:
            target.close()

    def test_filesystem_vault_obsidian_style_folders_notes_and_assets_on_disk(self):
        import io
        from PIL import Image

        parent_dir = Path(self._tmp.name) / "ObsidianRoot"
        vdir = cf.create_filesystem_vault("Workspace", parent_dir=parent_dir)
        self.assertTrue(cf.is_filesystem_vault("Workspace"))
        self.assertEqual(cf.get_vault_dir("Workspace"), vdir)
        self.assertTrue((vdir / "assets").is_dir())

        fs_vault = Vault("Workspace")
        try:
            self.assertFalse(fs_vault.is_encrypted)
            eng_id = fs_vault.create_folder("Engineering")
            specs_id = fs_vault.create_folder("Specs", eng_id)
            self.assertTrue((vdir / "Engineering" / "Specs").is_dir())
            with self.assertRaises(DuplicateNameError):
                fs_vault.create_folder("engineering", 0)

            nid = fs_vault.create_note("Architecture", "# V1", folder_id=specs_id)
            md_file = vdir / "Engineering" / "Specs" / "Architecture.md"
            self.assertTrue(md_file.is_file())
            self.assertEqual(md_file.read_text(encoding="utf-8"), "# V1")

            # Rename and update note -> renames .md file on disk
            fs_vault.save_note(nid, "System Design", "# V2", folder_id=specs_id)
            self.assertFalse(md_file.exists())
            renamed_file = vdir / "Engineering" / "Specs" / "System Design.md"
            self.assertTrue(renamed_file.is_file())
            self.assertEqual(renamed_file.read_text(encoding="utf-8"), "# V2")

            # Save an animated GIF attachment -> stored as real file in <vault>/assets/
            gif_buf = io.BytesIO()
            f1 = Image.new("RGBA", (20, 20), (255, 0, 0, 255))
            f2 = Image.new("RGBA", (20, 20), (0, 0, 255, 255))
            f1.save(gif_buf, format="GIF", save_all=True, append_images=[f2], duration=70, loop=0)
            gif_bytes = gif_buf.getvalue()
            rel_gif = fs_vault.save_attachment(gif_bytes, ".gif", "demo")
            self.assertTrue((vdir / rel_gif).is_file())
            self.assertEqual(fs_vault.get_attachment(rel_gif), gif_bytes)

            # Delete folder removes directory and notes on disk
            fs_vault.delete_folder(eng_id)
            self.assertFalse((vdir / "Engineering").exists())
            self.assertEqual(fs_vault.notes(), [])
        finally:
            fs_vault.close()

        cf.delete_vault("Workspace")
        self.assertFalse(vdir.exists())
        self.assertNotIn("Workspace", cf.read_config()[0])


class MarkdownAnalysisTests(unittest.TestCase):
    def test_heading_markers_and_inline_tokens(self):
        doc = "# Hello **World** and [[Target|Alias]]\nParagraph with `code` and ==mark==."
        infos = analyze(doc)
        self.assertEqual(infos[0].kind, "heading")
        self.assertEqual(infos[0].level, 1)
        self.assertEqual(infos[0].marker_end, 2)  # "# "
        tokens = parse_inline(doc.splitlines()[0], base=0)
        kinds = [t.kind for t in tokens]
        self.assertEqual(kinds, ["bold", "wikilink"])
        self.assertEqual(tokens[0].markers, [(8, 10), (15, 17)])
        self.assertEqual(tokens[1].target, "Target")
        self.assertEqual(plain_text("Hello **World** [[Target|Alias]]"), "Hello World Alias")

    def test_table_and_code_fence_blocks(self):
        doc = (
            "| Name | Score |\n"
            "| :--- | ---: |\n"
            "| Alice | 95 |\n\n"
            "```python\n"
            "# Not a heading\n"
            "```\n"
        )
        infos = analyze(doc)
        self.assertEqual(
            [i.kind for i in infos],
            ["table_header", "table_separator", "table_row", "blank", "fence", "code", "fence", "blank"],
        )
        self.assertEqual(table_alignments("| :--- | :---: | ---: |"), ["left", "center", "right"])
        cells = split_table_row("| Alice | 95 |")
        self.assertEqual(["| Alice | 95 |"[s:e] for s, e in cells], ["Alice", "95"])

    def test_list_and_task_continuation(self):
        self.assertEqual(next_list_prefix("- [ ] Buy milk"), ("- [ ] ", False))
        self.assertEqual(next_list_prefix("1. First"), ("2. ", False))
        self.assertEqual(next_list_prefix("- "), ("- ", True))

    def test_large_document_analysis_stays_fast(self):
        block = "# Section\nParagraph with **bold**, *italic*, `code` and [[Link|Alias]].\n- [ ] Task item\n\n"
        large_doc = block * 500
        infos = analyze(large_doc)
        self.assertEqual(len(infos), 2001)
        self.assertEqual(infos[0].kind, "heading")
        self.assertEqual(infos[1].kind, "paragraph")
        self.assertEqual(infos[2].kind, "list")
        self.assertEqual(infos[2].task, " ")


class UpdaterTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertEqual(parse_version("v1.3.0"), (1, 3, 0))
        self.assertTrue(is_newer_version("v1.4.0", "1.3.0"))
        self.assertTrue(is_newer_version("1.3.1", "1.3.0"))
        self.assertFalse(is_newer_version("v1.3.0", "1.3.0"))
        self.assertFalse(is_newer_version("v1.2.9", "1.3.0"))

    def test_release_payload_extracts_trusted_windows_installer(self):
        payload = {
            "tag_name": "v1.4.0",
            "draft": False,
            "prerelease": False,
            "html_url": "https://github.com/niranjan-op/Notes/releases/tag/v1.4.0",
            "body": "## What's New\n- Image editor & note zoom",
            "assets": [
                {
                    "name": "NotesApp-windows-x64.zip",
                    "browser_download_url": "https://github.com/niranjan-op/Notes/releases/download/v1.4.0/NotesApp-windows-x64.zip",
                    "size": 12000,
                },
                {
                    "name": "SecureNotes-Setup-1.4.0-x64.exe",
                    "browser_download_url": "https://github.com/niranjan-op/Notes/releases/download/v1.4.0/SecureNotes-Setup-1.4.0-x64.exe",
                    "size": 45000000,
                },
            ],
        }
        info = release_from_payload(payload, "1.3.0")
        self.assertIsNotNone(info)
        self.assertEqual(info.version, "1.4.0")
        self.assertEqual(info.installer_name, "SecureNotes-Setup-1.4.0-x64.exe")
        self.assertIn("Image editor", info.body)
        self.assertIsNone(release_from_payload(payload, "1.4.0"))


class ThemeTests(unittest.TestCase):
    def tearDown(self):
        import customtkinter as ctk
        from app.UI.styles import apply_color_theme
        apply_color_theme("default")
        ctk.set_appearance_mode("dark")

    def test_default_and_monochrome_themes_with_independent_light_dark_toggle(self):
        import customtkinter as ctk
        from app.UI.brand import _TONES, logo_image
        from app.UI.styles import Colors, _DEFAULT_PALETTE, apply_color_theme, current_color_theme, resolve

        logo = logo_image(22)

        # 1. Default theme (built-in indigo palette) with Light and Dark toggle
        self.assertEqual(apply_color_theme("Default"), "default")
        self.assertEqual(current_color_theme(), "default")
        ctk.set_appearance_mode("light")
        self.assertEqual(resolve(Colors.bg), "#FFFFFF")
        self.assertEqual(resolve(Colors.primary), "#4F46E5")
        ctk.set_appearance_mode("dark")
        self.assertEqual(resolve(Colors.bg), "#161618")
        self.assertEqual(resolve(Colors.primary), "#6366F1")
        default_logo_light = logo.cget("light_image")

        # 2. Monochrome theme (black & white) with independent Light and Dark toggle
        self.assertEqual(apply_color_theme("Monochrome"), "monochrome")
        self.assertEqual(current_color_theme(), "monochrome")

        for name in _DEFAULT_PALETTE:
            pair = getattr(Colors, name)
            self.assertEqual(len(pair), 2, name)
            for hex_val in pair:
                r, g, b = hex_val[1:3], hex_val[3:5], hex_val[5:7]
                self.assertTrue(r == g == b, f"{name} ({hex_val}) is not pure black/white/grayscale")

        for tone_name, pair in _TONES.items():
            for hex_val in pair:
                r, g, b = hex_val[1:3], hex_val[3:5], hex_val[5:7]
                self.assertTrue(r == g == b, f"Icon tone {tone_name} ({hex_val}) is not monochrome")

        # Light mode in Monochrome
        ctk.set_appearance_mode("light")
        self.assertEqual(resolve(Colors.bg), "#FFFFFF")
        self.assertEqual(resolve(Colors.text), "#000000")
        self.assertEqual(resolve(Colors.primary), "#000000")
        self.assertEqual(resolve(Colors.on_primary), "#FFFFFF")
        self.assertEqual(current_color_theme(), "monochrome")

        # Dark mode in Monochrome
        ctk.set_appearance_mode("dark")
        self.assertEqual(resolve(Colors.bg), "#000000")
        self.assertEqual(resolve(Colors.text), "#FFFFFF")
        self.assertEqual(resolve(Colors.primary), "#FFFFFF")
        self.assertEqual(resolve(Colors.on_primary), "#000000")
        self.assertEqual(current_color_theme(), "monochrome")
        self.assertIsNot(logo.cget("light_image"), default_logo_light)
        self.assertIsNot(logo.cget("light_image"), logo.cget("dark_image"))

    def test_all_builtin_themes_have_complete_valid_palettes_and_brand_tones(self):
        import re
        import customtkinter as ctk
        from app.UI.brand import _TONES
        from app.UI.styles import (
            BUILTIN_COLOR_THEMES,
            Colors,
            _DEFAULT_PALETTE,
            apply_color_theme,
            current_color_theme,
            graph_cluster_palette,
            relative_luminance,
        )

        hex_re = re.compile(r"^#[0-9A-Fa-f]{6}$")
        for theme_id in BUILTIN_COLOR_THEMES:
            applied = apply_color_theme(theme_id)
            self.assertEqual(applied, theme_id)
            self.assertEqual(current_color_theme(), theme_id)

            for token_name in _DEFAULT_PALETTE:
                pair = getattr(Colors, token_name)
                self.assertEqual(len(pair), 2, f"{theme_id}.{token_name}")
                for hex_val in pair:
                    self.assertRegex(hex_val, hex_re, f"{theme_id}.{token_name}")

            for tone_name, pair in _TONES.items():
                self.assertEqual(len(pair), 2, f"{theme_id} tone {tone_name}")
                for hex_val in pair:
                    self.assertRegex(hex_val, hex_re, f"{theme_id} tone {tone_name}")

            for is_dark in (False, True):
                ctk.set_appearance_mode("dark" if is_dark else "light")
                clusters = graph_cluster_palette(is_dark)
                self.assertGreaterEqual(len(clusters), 4)
                for c_hex in clusters:
                    self.assertRegex(c_hex, hex_re)

                idx = 1 if is_dark else 0
                l_pri = relative_luminance(Colors.primary[idx])
                l_on = relative_luminance(Colors.on_primary[idx])
                ratio = (max(l_pri, l_on) + 0.05) / (min(l_pri, l_on) + 0.05)
                self.assertGreater(ratio, 3.0, f"Low primary contrast in {theme_id} ({is_dark=})")

    def test_custom_theme_palette_derivation_persistence_and_customizer_dialog(self):
        import customtkinter as ctk
        from app.UI.styles import (
            Colors,
            _DEFAULT_PALETTE,
            apply_color_theme,
            current_color_theme,
            derive_custom_palette,
            derive_opposite_mode_seed,
            load_theme_preferences,
            set_custom_palette_seeds,
        )
        from app.UI.theme_customizer import ThemeCustomizerDialog

        light_seed = {
            "bg": "#F4F8FB",
            "sidebar": "#E8F0F6",
            "card": "#FFFFFF",
            "primary": "#0284C7",
            "text": "#0F172A",
            "code": "#0D9488",
        }
        dark_seed = derive_opposite_mode_seed(light_seed, target_is_dark=True)
        self.assertEqual(set(dark_seed.keys()), set(light_seed.keys()))
        derived = derive_custom_palette(light_seed, dark_seed)
        self.assertEqual(set(derived.keys()), set(_DEFAULT_PALETTE.keys()))

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                set_custom_palette_seeds(light_seed, dark_seed, apply=True)
                self.assertEqual(current_color_theme(), "custom")
                self.assertEqual(Colors.primary[0], "#0284C7")

                # Verify JSON & '%' safe preference round-trip
                cf.set_json_preference(
                    "custom_theme_palette",
                    {"name": "100% Ocean", "light": light_seed, "dark": dark_seed},
                )
                cf.set_preference("color_theme", "custom")
                apply_color_theme("nord")
                restored = load_theme_preferences()
                self.assertEqual(restored, "custom")
                self.assertEqual(apply_color_theme(restored), "custom")
                self.assertEqual(Colors.bg[0], "#F4F8FB")

                # GUI customizer dialog live preview, Cancel revert, and Apply persistence
                try:
                    root = ctk.CTk()
                    root.withdraw()
                except Exception as exc:
                    self.skipTest(f"Display unavailable for GUI test: {exc}")
                try:
                    apply_color_theme("nord")
                    ctk.set_appearance_mode("dark")
                    reverted_calls = []
                    applied_calls = []
                    dlg = ThemeCustomizerDialog(
                        root,
                        on_apply=lambda: applied_calls.append(True),
                        on_revert=lambda: reverted_calls.append(True),
                    )
                    self.assertTrue(dlg.apply_preset("Tokyo Night"))
                    self.assertEqual(current_color_theme(), "custom")
                    self.assertTrue(dlg.set_role_color("primary", "#FF5500", mode="dark"))
                    self.assertEqual(Colors.primary[1], "#FF5500")

                    # Cancel reverts back to Nord
                    dlg.cancel_and_close()
                    self.assertEqual(current_color_theme(), "nord")
                    self.assertTrue(reverted_calls)

                    # Re-open, customize, save named palette with '%', and Apply Theme
                    dlg2 = ThemeCustomizerDialog(
                        root,
                        on_apply=lambda: applied_calls.append(True),
                        on_revert=lambda: reverted_calls.append(True),
                    )
                    self.assertTrue(dlg2.apply_preset("Tokyo Night"))
                    self.assertTrue(dlg2.set_role_color("primary", "#38BDF8", mode="dark"))
                    self.assertTrue(dlg2.save_named_palette("100% Custom Sky"))
                    dlg2.apply_and_close()
                    self.assertEqual(current_color_theme(), "custom")
                    self.assertEqual(Colors.primary[1], "#38BDF8")
                    self.assertEqual(cf.get_preference("color_theme"), "custom")
                    saved_list = cf.get_json_preference("saved_color_palettes", [])
                    self.assertTrue(any(item["name"] == "100% Custom Sky" for item in saved_list))
                finally:
                    root.destroy()
            finally:
                cf.base_path = old_base


class ImageAndGifEditorTests(unittest.TestCase):
    def test_markdown_and_wiki_image_tokens_and_backlink_exclusion(self):
        line = "See ![demo|320](assets/anim.gif) and ![[assets/photo.png|240]] plus [[RealNote]]."
        tokens = parse_inline(line)
        self.assertEqual([(t.kind, t.target) for t in tokens], [
            ("image", "assets/anim.gif"),
            ("image", "assets/photo.png"),
            ("wikilink", "RealNote"),
        ])
        self.assertEqual(Vault.links(line), {"RealNote"})

    def _create_gui_or_skip(self, factory):
        import tkinter as tk
        try:
            win = factory()
            win.withdraw()
            return win
        except tk.TclError as exc:
            self.skipTest(f"Display unavailable for GUI test: {exc}")

    def test_editor_controller_inserts_and_renders_images_and_animated_gifs(self):
        import io
        import tkinter as tk
        import customtkinter as ctk
        from PIL import Image
        from app.UI.brand import icon_image
        from app.UI.markdown_editor import MarkdownEditorController, serialize_pil_image

        # Verify the new image/sticky/pin toolbar icons render cleanly even without a display
        self.assertIsNotNone(icon_image("image", 16))
        self.assertIsNotNone(icon_image("sticky", 16))
        self.assertIsNotNone(icon_image("pin", 16))

        root = self._create_gui_or_skip(tk.Tk)
        try:

            store: dict[str, bytes] = {}

            def on_paste(raw: bytes, ext: str, hint: str) -> str:
                key = f"assets/{hint}{ext}"
                store[key] = raw
                return key

            textbox = ctk.CTkTextbox(root, width=600, height=400)
            ctrl = MarkdownEditorController(
                textbox,
                on_open_wikilink=lambda _t: None,
                on_modified=lambda: None,
                resolve_image=lambda target: store.get(target),
                on_paste_image=on_paste,
            )

            # Create a 3-frame animated GIF
            f1 = Image.new("RGBA", (60, 40), (255, 0, 0, 255))
            f2 = Image.new("RGBA", (60, 40), (0, 255, 0, 255))
            f3 = Image.new("RGBA", (60, 40), (0, 0, 255, 255))
            gif_buf = io.BytesIO()
            f1.save(gif_buf, format="GIF", save_all=True, append_images=[f2, f3], duration=60, loop=0)
            gif_img = Image.open(io.BytesIO(gif_buf.getvalue()))
            raw_gif, ext, hint = serialize_pil_image(gif_img)
            self.assertEqual(ext, ".gif")

            self.assertTrue(ctrl.insert_image_bytes(raw_gif, ext, "looping", render_now=True))
            content = textbox.get("1.0", "end-1c")
            self.assertIn("![looping](assets/looping.gif)", content)
            # Caret moved to line 2, so line 1 is off-cursor and rendered as an embedded animated GIF widget
            self.assertEqual(len(ctrl._embedded_widgets), 1)
            self.assertEqual(len(ctrl._gif_jobs), 1)
            media = next(iter(ctrl._media_cache.values()))
            self.assertTrue(media.is_gif)
            self.assertEqual(len(media.frames), 3)

            # Focusing line 1 hides the embedded widget so raw Markdown can be edited
            ctrl._focus_line(1, 0)
            ctrl.clear_media_cache()
            self.assertEqual(len(ctrl._gif_jobs), 0)
        finally:
            root.destroy()

    def test_editor_differential_render_avoids_full_refresh_and_reuses_widgets(self) -> None:
        import io
        from PIL import Image
        import customtkinter as ctk
        from app.UI.markdown_editor import MarkdownEditorController

        root = self._create_gui_or_skip(ctk.CTk)
        try:
            textbox = ctk.CTkTextbox(root, width=600, height=400)
            textbox.pack()
            buf = io.BytesIO()
            Image.new("RGB", (40, 30), (20, 120, 220)).save(buf, format="PNG")
            assets = {"assets/pic.png": buf.getvalue()}

            ctrl = MarkdownEditorController(
                textbox,
                on_open_wikilink=lambda _t: None,
                on_modified=lambda: None,
                font_family="Segoe UI",
                resolve_image=lambda target: assets.get(target),
            )
            w = ctrl.widget
            doc = (
                "# Title Heading\n"
                "![pic](assets/pic.png)\n"
                "| Col A | Col B |\n"
                "| --- | --- |\n"
                "| 1 | 2 |\n"
                "Typing line"
            )
            w.insert("1.0", doc)
            w.mark_set("insert", "6.end")
            ctrl.render()

            self.assertEqual(len(ctrl._embedded_widgets), 2)
            initial_widgets = list(ctrl._embedded_widgets)

            # Spy on tag_add / tag_remove calls during incremental typing on line 6
            touched_indices: list[str] = []
            orig_add = w.tag_add
            orig_remove = w.tag_remove

            def spy_add(tag, index1, *args):
                touched_indices.append(str(index1))
                return orig_add(tag, index1, *args)

            def spy_remove(tag, index1, index2=None):
                touched_indices.append(str(index1))
                return orig_remove(tag, index1, index2)

            w.tag_add = spy_add
            w.tag_remove = spy_remove
            try:
                w.insert("insert", " more **bold** text")
                ctrl.render()
            finally:
                w.tag_add = orig_add
                w.tag_remove = orig_remove

            # Only line 6 should have been touched by tag operations; lines 1..5 must not be refreshed
            touched_lines = {int(idx.split(".")[0]) for idx in touched_indices if "." in idx}
            self.assertEqual(touched_lines, {6})

            # Embedded image and table widgets on lines 2..5 must be the exact same widget instances
            self.assertEqual(ctrl._embedded_widgets, initial_widgets)
            for child in initial_widgets:
                self.assertTrue(child.winfo_exists())
        finally:
            root.destroy()

    def test_filesystem_vault_rejects_duplicate_or_nested_vault_folder_paths(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                custom_folder = Path(tmp) / "UserSelectedFolder"
                vdir_a = cf.create_filesystem_vault("Alpha", parent_dir=custom_folder)
                self.assertTrue(vdir_a.is_dir())

                # Cannot create a second vault inside Alpha's vault directory (nested vault)
                with self.assertRaises(FileExistsError):
                    cf.create_filesystem_vault("Beta", parent_dir=vdir_a)

                # Cannot create a second vault inside the same custom folder chosen for Alpha
                with self.assertRaises(FileExistsError):
                    cf.create_filesystem_vault("Gamma", parent_dir=custom_folder)
            finally:
                cf.base_path = old_base

    def test_welcome_view_local_folder_row_opens_on_badge_and_row_clicks(self) -> None:
        import tempfile
        import customtkinter as ctk
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                cf.create_filesystem_vault("u", parent_dir=Path(tmp) / "CustomRoot")
                app.show_frame("MainView", context={"vault_name": "u", "password": ""})
                app.update_idletasks()
                self.assertEqual(app.frames["MainView"].vault.name, "u")

                # Close/lock the local folder vault -> returns to WelcomeView
                app.frames["MainView"].lock(navigate=True)
                app.update_idletasks()
                self.assertIsNone(app.frames["MainView"].vault)

                wv = app.frames["WelcomeView"]
                row = wv.vault_list.winfo_children()[0]
                # Every CTkLabel in the row (icon, name label, and 'Local folder · Last opened' badge) must have <Button-1> bound
                labels = [child for child in row.winfo_children() if isinstance(child, ctk.CTkLabel)]
                self.assertGreaterEqual(len(labels), 3)
                for lbl in labels:
                    self.assertTrue(bool(lbl._label.bind("<Button-1>")), f"Missing <Button-1> on {lbl.cget('text')!r}")
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_theme_switch_after_destroying_icon_widgets_preserves_live_icons_and_backgrounds(self) -> None:
        import customtkinter as ctk
        from app.UI.brand import icon_image
        from app.UI.styles import Colors, apply_color_theme

        ctk.set_appearance_mode("dark")
        apply_color_theme("default")
        root = self._create_gui_or_skip(lambda: ctk.CTk(fg_color=Colors.card))
        try:
            # Create and destroy widgets using cached icons (simulating tree refresh / closing Settings)
            dead_lbl = ctk.CTkLabel(root, text="", image=icon_image("folder", 15))
            dead_lbl.pack()
            dead_btn = ctk.CTkButton(root, text="Import", image=icon_image("import", 15), fg_color="transparent")
            dead_btn.pack()
            root.update_idletasks()
            dead_lbl.destroy()
            dead_btn.destroy()

            # Create live widgets using the same cached icons
            live_lbl = ctk.CTkLabel(root, text="", image=icon_image("folder", 15))
            live_lbl.pack()
            live_btn = ctk.CTkButton(root, text="Import 2", image=icon_image("import", 15), fg_color="transparent")
            live_btn.pack()
            root.update_idletasks()

            # Switch to Monochrome + Light mode
            apply_color_theme("monochrome")
            ctk.set_appearance_mode("light")
            root.update_idletasks()

            # Live Tcl images must exist (no TclError: image "pyimage..." doesn't exist)
            lbl_img = live_lbl._label.cget("image")
            btn_img = live_btn._image_label.cget("image")
            self.assertEqual(root.tk.call("image", "type", lbl_img), "photo")
            self.assertEqual(root.tk.call("image", "type", btn_img), "photo")

            # Icon backgrounds must match light surface (no dark/black block left behind)
            self.assertEqual(live_btn._image_label.cget("bg"), live_btn._text_label.cget("bg"))
            self.assertEqual(live_lbl._label.cget("bg"), live_lbl._canvas.cget("bg"))
        finally:
            apply_color_theme("default")
            root.destroy()

    def test_sticky_note_mode_and_pin_toggle_shrinks_and_restores_workspace(self) -> None:
        import tempfile
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                cf.create_filesystem_vault("StickyVault", parent_dir=Path(tmp) / "StickyRoot")
                app.show_frame("MainView", context={"vault_name": "StickyVault", "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                self.assertFalse(mv.sticky_mode)
                self.assertFalse(mv.pinned)
                self.assertTrue(bool(mv.sidebar_frame.grid_info()))

                topmost_calls: list[bool] = []
                orig_attributes = app.attributes

                def spy_attributes(*args):
                    if len(args) >= 2 and args[0] == "-topmost":
                        topmost_calls.append(bool(args[1]))
                    return orig_attributes(*args)

                app.attributes = spy_attributes
                try:
                    # Enter sticky note mode -> collapses sidebar & backlinks, pins window, shrinks geometry
                    mv.toggle_sticky_mode()
                    app.update_idletasks()
                    self.assertTrue(mv.sticky_mode)
                    self.assertTrue(mv.pinned)
                    self.assertEqual(topmost_calls[-1], True)
                    self.assertEqual(mv.sidebar_frame.grid_info(), {})
                    self.assertEqual(mv.context_panel.grid_info(), {})

                    # Independent pin toggle while in sticky mode
                    mv.toggle_pin_window()
                    app.update_idletasks()
                    self.assertTrue(mv.sticky_mode)
                    self.assertFalse(mv.pinned)
                    self.assertEqual(topmost_calls[-1], False)

                    # Re-pin, then exit sticky mode -> restores sidebar & unpins window
                    mv.toggle_pin_window()
                    self.assertTrue(mv.pinned)
                    self.assertEqual(topmost_calls[-1], True)
                    mv.toggle_sticky_mode()
                    app.update_idletasks()
                    self.assertFalse(mv.sticky_mode)
                    self.assertFalse(mv.pinned)
                    self.assertEqual(topmost_calls[-1], False)
                    self.assertTrue(bool(mv.sidebar_frame.grid_info()))

                    # Entering sticky mode from fullscreen or maximized must exit fullscreen/zoomed and shrink window
                    fs_state = {"fullscreen": True}
                    state_calls = {"cur": "zoomed"}
                    geom_calls: list[str] = []
                    orig_state = app.state
                    orig_geom = app.geometry

                    def spy_state(*args):
                        if args:
                            state_calls["cur"] = args[0]
                            return ""
                        return state_calls["cur"]

                    def spy_attr_fs(*args):
                        if len(args) >= 2 and args[0] == "-fullscreen":
                            fs_state["fullscreen"] = bool(args[1])
                            return ""
                        if len(args) == 1 and args[0] == "-fullscreen":
                            return fs_state["fullscreen"]
                        return spy_attributes(*args)

                    def spy_geom(*args):
                        if args:
                            geom_calls.append(args[0])
                        return orig_geom(*args)

                    app.attributes = spy_attr_fs
                    app.state = spy_state
                    app.geometry = spy_geom
                    try:
                        mv.toggle_sticky_mode()
                        app.update_idletasks()
                        self.assertTrue(mv.sticky_mode)
                        self.assertFalse(fs_state["fullscreen"])
                        self.assertEqual(state_calls["cur"], "normal")
                        self.assertTrue(geom_calls)
                        parsed = mv._parse_geometry_size(geom_calls[-1])
                        self.assertIsNotNone(parsed)
                        self.assertLessEqual(parsed[0], 420)
                        self.assertLessEqual(parsed[1], 460)

                        mv.toggle_sticky_mode()
                        app.update_idletasks()
                        self.assertFalse(mv.sticky_mode)
                        self.assertTrue(fs_state["fullscreen"])
                        self.assertEqual(state_calls["cur"], "zoomed")
                    finally:
                        app.state = orig_state
                        app.geometry = orig_geom
                finally:
                    app.attributes = orig_attributes
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_open_existing_folder_reads_markdown_txt_ini_env_and_filters_in_sidebar(self) -> None:
        import tempfile
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            existing_dir = Path(tmp) / "MyProjectNotes"
            sub_dir = existing_dir / "config"
            sub_dir.mkdir(parents=True)

            (existing_dir / "README.md").write_text("# Project Readme\nHello world", encoding="utf-8")
            (existing_dir / "todo.txt").write_text("Buy milk\nFix bug", encoding="utf-8")
            (existing_dir / ".env").write_text("API_URL=https://example.com", encoding="utf-8")
            (sub_dir / "settings.ini").write_text("[general]\nmode=fast", encoding="utf-8")
            # Binary file should be ignored automatically
            (existing_dir / "binary.bin").write_bytes(b"\x00\x01\x02\x03\xff")

            vname, vpath = cf.open_existing_filesystem_vault(existing_dir)
            self.assertEqual(vname, "MyProjectNotes")
            self.assertEqual(vpath, existing_dir.resolve())

            vault = Vault(vname)
            try:
                notes = {n.title: n for n in vault.notes()}
                self.assertEqual(set(notes.keys()), {"README", "todo.txt", ".env", "settings.ini"})
                self.assertEqual(notes["README"].extension, ".md")
                self.assertEqual(notes["todo.txt"].extension, ".txt")
                self.assertEqual(notes[".env"].extension, ".env")
                self.assertEqual(notes["settings.ini"].extension, ".ini")

                # Editing a non-md file preserves its extension on disk
                txt_note = notes["todo.txt"]
                vault.save_note(txt_note.id, "todo.txt", "Updated text", txt_note.folder_id)
                self.assertEqual((existing_dir / "todo.txt").read_text(encoding="utf-8"), "Updated text")
                self.assertFalse((existing_dir / "todo.txt.md").exists())
            finally:
                vault.close()

            try:
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": vname, "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                # All 4 text files should be loaded
                self.assertEqual(len(mv._all_notes), 4)

                # Toggle sidebar filter bar and filter by .ini
                mv.toggle_filter_bar()
                self.assertTrue(mv._filter_visible)
                mv.toggle_extension_filter(".ini")
                filtered = mv._filtered_notes()
                self.assertEqual([n.title for n in filtered], ["settings.ini"])
                note_rows = [k for k in mv._rows if k[0] == "note"]
                self.assertEqual(len(note_rows), 1)

                # Filter via custom entry for .env and .txt
                mv.clear_file_filters()
                mv.filter_entry.insert(0, ".env, txt")
                mv._on_filter_entry_change()
                self.assertEqual({n.title for n in mv._filtered_notes()}, {".env", "todo.txt"})

                # Clear filters restores all 4 files
                mv.clear_file_filters()
                self.assertEqual(len(mv._filtered_notes()), 4)
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_navigation_history_back_and_forward_across_notes_and_wikilinks(self) -> None:
        import tempfile
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            vdir = Path(tmp) / "NavVault"
            vdir.mkdir(parents=True)
            (vdir / "NoteA.md").write_text("# A\nGo to [[NoteB]]", encoding="utf-8")
            (vdir / "NoteB.md").write_text("# B\nGo to [[NoteC]]", encoding="utf-8")
            (vdir / "NoteC.md").write_text("# C\nEnd of chain", encoding="utf-8")
            (vdir / "NoteD.md").write_text("# D\nBranch note", encoding="utf-8")

            vname, _ = cf.open_existing_filesystem_vault(vdir)

            try:
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": vname, "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                notes_by_title = {n.title: n.id for n in mv._all_notes}
                id_a = notes_by_title["NoteA"]
                id_b = notes_by_title["NoteB"]
                id_c = notes_by_title["NoteC"]
                id_d = notes_by_title["NoteD"]

                # Start at NoteA, then follow wikilinks to NoteB and NoteC
                mv.open_note(id_a)
                mv._open_wikilink_target("NoteB")
                self.assertEqual(mv.note_id, id_b)
                self.assertTrue(mv.can_go_back())
                self.assertFalse(mv.can_go_forward())

                mv._open_wikilink_target("NoteC")
                self.assertEqual(mv.note_id, id_c)
                self.assertTrue(mv.can_go_back())
                self.assertFalse(mv.can_go_forward())

                # Go back: NoteC -> NoteB -> NoteA
                mv.navigate_back()
                self.assertEqual(mv.note_id, id_b)
                self.assertTrue(mv.can_go_back())
                self.assertTrue(mv.can_go_forward())

                mv.navigate_back()
                self.assertEqual(mv.note_id, id_a)
                self.assertTrue(mv.can_go_forward())

                # Go forward: NoteA -> NoteB
                mv.navigate_forward()
                self.assertEqual(mv.note_id, id_b)

                # Branching: opening NoteD from NoteB truncates forward history (NoteC)
                mv.open_note(id_d)
                self.assertEqual(mv.note_id, id_d)
                self.assertTrue(mv.can_go_back())
                self.assertFalse(mv.can_go_forward())

                # Deleting NoteB prunes it from history so going back from NoteD lands on NoteA
                mv._delete_note_now(id_b)
                mv.navigate_back()
                self.assertEqual(mv.note_id, id_a)
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_knowledge_graph_visualization_clusters_and_interactive_view(self) -> None:
        import tempfile
        from app.UI.graph_view import build_knowledge_graph, step_force_layout
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            vdir = Path(tmp) / "GraphVault"
            vdir.mkdir(parents=True)
            # Cluster 1: Hub -> Spoke1, Spoke2
            (vdir / "Hub.md").write_text("# Hub\nLinks to [[Spoke1]] and [[Spoke2]]", encoding="utf-8")
            (vdir / "Spoke1.md").write_text("# Spoke 1", encoding="utf-8")
            (vdir / "Spoke2.md").write_text("# Spoke 2\nBack to [[Hub]]", encoding="utf-8")
            # Cluster 2: Alpha <-> Beta
            (vdir / "Alpha.md").write_text("See [Beta](Beta.md)", encoding="utf-8")
            (vdir / "Beta.md").write_text("content", encoding="utf-8")
            # Isolated orphan node
            (vdir / "Orphan.md").write_text("Unconnected thought", encoding="utf-8")

            vname, _ = cf.open_existing_filesystem_vault(vdir)
            vault = Vault(vname)
            try:
                notes = vault.notes()
                links = {n.id: {l.casefold() for l in Vault.links(n.content)} for n in notes}
            finally:
                vault.close()

            nodes, edges = build_knowledge_graph(notes, links)
            self.assertEqual(len(nodes), 6)
            self.assertEqual(len(edges), 3)
            by_title = {n.title: n for n in nodes.values()}
            self.assertEqual(by_title["Hub"].degree, 2)
            self.assertEqual(by_title["Orphan"].degree, 0)
            self.assertEqual(by_title["Orphan"].cluster, -1)
            # Hub, Spoke1, Spoke2 share cluster 0 (the largest cluster)
            self.assertEqual(by_title["Hub"].cluster, 0)
            self.assertEqual(by_title["Spoke1"].cluster, 0)
            self.assertEqual(by_title["Spoke2"].cluster, 0)
            # Alpha and Beta share cluster 1
            self.assertEqual(by_title["Alpha"].cluster, 1)
            self.assertEqual(by_title["Beta"].cluster, 1)

            moved = step_force_layout(nodes, edges, temperature=0.8)
            self.assertGreater(moved, 0.0)

            try:
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": vname, "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                hub_id = next(n.id for n in mv._all_notes if n.title == "Hub")
                spoke1_id = next(n.id for n in mv._all_notes if n.title == "Spoke1")
                mv.open_note(hub_id)

                # Toggle Knowledge Graph view open
                mv.toggle_graph_view()
                app.update_idletasks()
                self.assertTrue(mv.graph_visible)
                gv = mv.graph_view
                self.assertEqual(len(gv.nodes), 6)
                self.assertEqual(len(gv.edges), 3)

                # Hide orphans -> Orphan is excluded
                gv.toggle_orphans()
                sub_nodes, _ = gv._visible_subgraph()
                self.assertEqual(len(sub_nodes), 5)
                gv.toggle_orphans()

                # Local graph around Hub -> only Hub, Spoke1, Spoke2
                gv.toggle_local_graph()
                sub_nodes, _ = gv._visible_subgraph()
                self.assertEqual({n.title for n in sub_nodes.values()}, {"Hub", "Spoke1", "Spoke2"})
                gv.toggle_local_graph()

                # Fullscreen graph hides side panels without forcing always-on-top, and restores on Escape / note open
                self.assertFalse(mv.graph_fullscreen)
                gv.fullscreen_button.invoke()
                app.update_idletasks()
                self.assertTrue(mv.graph_fullscreen)
                self.assertTrue(gv._is_fullscreen)
                self.assertFalse(bool(mv.sidebar_frame.grid_info()))
                self.assertFalse(bool(mv.context_panel.grid_info()))
                self.assertFalse(bool(app.attributes("-topmost")))
                self.assertFalse(bool(app.attributes("-fullscreen")))

                self.assertEqual(mv._on_graph_escape(), "break")
                app.update_idletasks()
                self.assertFalse(mv.graph_fullscreen)
                self.assertFalse(gv._is_fullscreen)
                self.assertTrue(bool(mv.sidebar_frame.grid_info()))
                self.assertFalse(bool(app.attributes("-topmost")))

                # Opening a note while graph is fullscreen cleanly exits fullscreen and restores layout
                mv.toggle_graph_fullscreen()
                self.assertTrue(mv.graph_fullscreen)
                mv._open_note_from_graph(spoke1_id)
                self.assertFalse(mv.graph_visible)
                self.assertFalse(mv.graph_fullscreen)
                self.assertTrue(bool(mv.sidebar_frame.grid_info()))
                self.assertFalse(bool(app.attributes("-topmost")))
                self.assertEqual(mv.note_id, spoke1_id)
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_knowledge_graph_smooth_verlet_convergence_and_retained_canvas_items(self) -> None:
        import math
        import customtkinter as ctk
        from app.core.vault import Note
        from app.UI.graph_view import (
            ALPHA_DECAY,
            KnowledgeGraphView,
            build_knowledge_graph,
            step_force_layout,
        )
        from app.UI.styles import apply_color_theme

        # 1. Build an 80-node multi-cluster graph to exercise Barnes-Hut + 1/r Verlet cooling
        notes: list[Note] = []
        links: dict[int, set[str]] = {}
        for i in range(1, 81):
            notes.append(Note(i, 0, f"Very Long Knowledge Note Title Number {i}", "", True, "", "", ".md"))
            targets: set[str] = set()
            if i % 20 != 1:
                hub = ((i - 1) // 20) * 20 + 1
                targets.add(f"very long knowledge note title number {hub}")
            if i % 5 == 0 and i < 80:
                targets.add(f"very long knowledge note title number {i + 1}")
            links[i] = targets

        nodes, edges = build_knowledge_graph(notes, links)
        self.assertEqual(len(nodes), 80)

        alpha = 1.0
        displacements: list[float] = []
        for _ in range(250):
            alpha += (0.0 - alpha) * ALPHA_DECAY
            displacements.append(step_force_layout(nodes, edges, alpha))

        for node in nodes.values():
            self.assertTrue(math.isfinite(node.x) and math.isfinite(node.y))
            self.assertTrue(math.isfinite(node.vx) and math.isfinite(node.vy))

        # Graph must settle smoothly AND spread generously across space instead of collapsing
        early_avg = sum(displacements[:10]) / 10.0
        late_avg = sum(displacements[-10:]) / 10.0
        self.assertLess(late_avg, early_avg * 0.35)
        self.assertLess(late_avg, 0.35)
        xs = [n.x for n in nodes.values()]
        ys = [n.y for n in nodes.values()]
        self.assertGreater(max(xs) - min(xs), 400.0)
        self.assertGreater(max(ys) - min(ys), 400.0)

        # 2. Verify retained-mode canvas items, label occlusion culling, and Forces popover updates
        root = self._create_gui_or_skip(ctk.CTk)
        try:
            gv = KnowledgeGraphView(root, on_open_note=lambda _nid: None, on_close=lambda: None)
            gv.pack(fill="both", expand=True)
            root.update_idletasks()
            gv.set_graph_data(notes[:24], {k: links[k] for k in range(1, 25)}, active_note_id=1)

            initial_node_ids = dict(gv._node_items)
            initial_edge_ids = dict(gv._edge_items)
            initial_label_ids = dict(gv._label_items)
            self.assertEqual(len(initial_node_ids), 24)
            self.assertGreater(len(initial_edge_ids), 0)

            gv._update_positions()
            gv._zoom_at(200, 150, 1.15)
            gv.hover_node_id = 5
            gv._styles_dirty = True
            gv._update_positions(force_styles=True)

            # Hovered node label must be visible with its full untruncated title
            self.assertIn(5, gv._visible_label_boxes)
            self.assertEqual(
                gv.canvas.itemcget(gv._label_items[5], "text"),
                "Very Long Knowledge Note Title Number 5",
            )
            # No two visible labels may overlap each other in screen coordinates
            boxes = list(gv._visible_label_boxes.values())
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    overlaps = not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])
                    self.assertFalse(overlaps, f"Overlapping labels detected: {a} vs {b}")

            # Forces controls update parameters cleanly without recreating Canvas items
            gv.toggle_forces_panel()
            self.assertTrue(gv._forces_visible)
            gv._on_repel_change(360.0)
            self.assertEqual(gv._repel_strength, 360.0)
            gv.rebloom_graph()
            gv.reset_force_defaults()
            self.assertEqual(gv._repel_strength, 260.0)

            gv.apply_theme()
            apply_color_theme("nord")
            gv.apply_theme()

            self.assertEqual(gv._node_items, initial_node_ids)
            self.assertEqual(gv._edge_items, initial_edge_ids)
            self.assertEqual(gv._label_items, initial_label_ids)

            # Nodes and halos render as anti-aliased PhotoImage sprites rather than jagged ovals
            from app.UI.brand import icon_image
            self.assertIsNotNone(icon_image("refresh", 14))
            sample_oid = gv._node_items[1]
            sample_hid = gv._halo_items[1]
            self.assertEqual(gv.canvas.type(sample_oid), "image")
            self.assertEqual(gv.canvas.type(sample_hid), "image")
            self.assertEqual(gv.canvas.tk.call("image", "type", gv.canvas.itemcget(sample_oid, "image")), "photo")

            # Refresh resets collapsed/dragged positions back to an equally spaced layout
            for node in gv.nodes.values():
                node.x = 0.0
                node.y = 0.0
            gv.refresh_graph()
            ref_xs = [n.x for n in gv.nodes.values()]
            ref_ys = [n.y for n in gv.nodes.values()]
            self.assertGreater(max(ref_xs) - min(ref_xs), 250.0)
            self.assertGreater(max(ref_ys) - min(ref_ys), 250.0)

            # Narrow toolbar wraps all controls onto row 1 while keeping Close pinned at row 0
            gv._update_toolbar_layout(width_override=520)
            self.assertTrue(gv._toolbar_wrapped)
            self.assertEqual(int(gv._controls.grid_info()["row"]), 1)
            self.assertEqual(int(gv._close_button.grid_info()["row"]), 0)
            gv._update_toolbar_layout(width_override=1400)
            self.assertFalse(gv._toolbar_wrapped)
            self.assertEqual(int(gv._controls.grid_info()["row"]), 0)
            gv.stop()
        finally:
            apply_color_theme("default")
            root.destroy()

    def test_copy_uploaded_image_and_gif_in_note_to_clipboard(self) -> None:
        import io
        import tkinter as tk
        import customtkinter as ctk
        from PIL import Image
        from app.UI.markdown_editor import (
            MarkdownEditorController,
            copy_image_to_clipboard,
            grab_clipboard_images,
        )

        # 1. Direct round-trip of PNG and animated GIF through copy_image_to_clipboard -> grab_clipboard_images
        png_buf = io.BytesIO()
        Image.new("RGBA", (32, 24), (20, 140, 240, 255)).save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()
        self.assertTrue(copy_image_to_clipboard(png_bytes, "chart"))
        grabbed_png = grab_clipboard_images()
        self.assertGreaterEqual(len(grabbed_png), 1)
        self.assertEqual(grabbed_png[0][1], ".png")

        gif_buf = io.BytesIO()
        f1 = Image.new("RGBA", (28, 28), (255, 0, 0, 255))
        f2 = Image.new("RGBA", (28, 28), (0, 255, 0, 255))
        f1.save(gif_buf, format="GIF", save_all=True, append_images=[f2], duration=80, loop=0)
        gif_bytes = gif_buf.getvalue()
        self.assertTrue(copy_image_to_clipboard(gif_bytes, "anim"))
        grabbed_gif = grab_clipboard_images()
        self.assertEqual(grabbed_gif[0][0], gif_bytes)
        self.assertEqual(grabbed_gif[0][1], ".gif")

        # 2. Editor controller right-click / selection copy on uploaded image
        root = self._create_gui_or_skip(tk.Tk)
        try:
            store: dict[str, bytes] = {"assets/diagram.png": png_bytes}
            copied_targets: list[str] = []
            right_clicked_targets: list[str] = []

            textbox = ctk.CTkTextbox(root, width=600, height=400)
            ctrl = MarkdownEditorController(
                textbox,
                on_open_wikilink=lambda _t: None,
                on_modified=lambda: None,
                resolve_image=lambda target: store.get(target),
                on_paste_image=lambda raw, ext, hint: f"assets/{hint}{ext}",
                on_image_context_menu=lambda _e, target: right_clicked_targets.append(target),
                on_copy_image=lambda target: copied_targets.append(target),
            )
            w = ctrl.widget
            w.insert("1.0", "![diagram](assets/diagram.png)\nSecond line")
            w.mark_set("insert", "2.0")
            ctrl.render()

            # Embedded image widget is created on line 1 with _md_image_target set
            self.assertEqual(len(ctrl._embedded_widgets), 1)
            img_lbl = ctrl._embedded_widgets[0]
            self.assertEqual(getattr(img_lbl, "_md_image_target", None), "assets/diagram.png")

            # Right-clicking the embedded image triggers the context menu callback with its target
            ctrl._on_media_right_click(None, "assets/diagram.png")
            self.assertEqual(right_clicked_targets, ["assets/diagram.png"])

            # Copying when caret is on the image line or when image markdown is selected copies the image
            w.mark_set("insert", "1.5")
            self.assertEqual(ctrl.selected_or_active_image_target(), "assets/diagram.png")
            self.assertTrue(ctrl.copy_image())
            self.assertEqual(copied_targets, ["assets/diagram.png"])
        finally:
            root.destroy()

    def test_download_single_note_in_database_vault(self) -> None:
        import tempfile
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                cf.update_config("EncVault")
                self.assertTrue(cf.create_db("secret-pw", "EncVault"))
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": "EncVault", "password": "secret-pw"})
                app.update_idletasks()
                mv = app.frames["MainView"]
                self.assertTrue(mv.vault.is_encrypted)

                nid = mv.vault.create_note("Design Spec", "# Confidential Spec\nBody text")
                mv._reload()
                mv.refresh_tree()

                dest_file = Path(tmp) / "DownloadedSpec.md"
                self.assertTrue(mv.download_note(nid, destination=dest_file))
                self.assertTrue(dest_file.is_file())
                self.assertEqual(dest_file.read_text(encoding="utf-8"), "# Confidential Spec\nBody text")
                self.assertIn("Downloaded DownloadedSpec.md", mv.status.cget("text"))
            finally:
                if "MainView" in getattr(app, "frames", {}):
                    app.frames["MainView"].lock(navigate=False)
                app.destroy()
                gc.collect()
                cf.base_path = old_base

    def test_comic_cloud_tutorial_for_newly_logged_in_users(self) -> None:
        import tempfile
        from app.UI.tutorial import render_comic_cloud_image
        from main import MainApp

        # Verify the comic cloud image renderer produces a valid RGBA image
        cloud_img = render_comic_cloud_image(
            width=380,
            height=220,
            box=(22, 48, 358, 200),
            tip=(60, 12),
            bg_fill="#161618",
            cloud_fill="#1E1E22",
            border_color="#6366F1",
            sidebar_split_x=240,
            sidebar_fill="#121214",
            divider_fill="#2A2A30",
        )
        self.assertEqual(cloud_img.size, (380, 220))

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                cf.create_filesystem_vault("TourVault", parent_dir=Path(tmp) / "TourRoot")
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                # First login: tutorial_completed is not set, so tutorial starts automatically
                self.assertEqual(cf.get_preference("tutorial_completed", ""), "")
                app.show_frame("MainView", context={"vault_name": "TourVault", "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                tour = mv.tutorial_overlay
                self.assertIsNotNone(tour)
                self.assertTrue(tour.active)
                self.assertEqual(tour.current_index, 0)
                self.assertEqual(tour.steps[0].key, "new_note")
                step_map = {s.key: s for s in tour.steps}
                self.assertIn("themes", step_map)
                self.assertIn("copy_zoom", step_map)
                self.assertIn("zoom", step_map["copy_zoom"].description.lower())
                self.assertIn("History", step_map["insert_image"].description)
                self.assertIn("Refresh", step_map["graph_view"].description)
                self.assertIn("fullscreen", step_map["sticky_pin"].description)
                self.assertIn("1 /", tour.step_badge.cget("text"))
                self.assertEqual(tour.next_button.cget("text"), "Next →")
                self.assertGreaterEqual(
                    tour.content_frame.winfo_height(),
                    tour.btn_row.winfo_y() + tour.btn_row.winfo_height(),
                )
                self.assertGreaterEqual(
                    tour.content_frame.winfo_width(),
                    tour.desc_label.winfo_x() + tour.desc_label.winfo_reqwidth(),
                )

                # Step forward and backward through the comic clouds
                tour.next_step()
                self.assertEqual(tour.current_index, 1)
                self.assertEqual(tour.steps[1].key, "new_folder")
                tour.prev_step()
                self.assertEqual(tour.current_index, 0)

                # Advance through all remaining steps to finish
                while tour.active:
                    tour.next_step()
                self.assertFalse(tour.active)
                self.assertEqual(cf.get_preference("tutorial_completed", ""), "1")

                # Re-opening the vault after completing the tutorial does not auto-launch it again
                mv.lock(navigate=True)
                app.show_frame("MainView", context={"vault_name": "TourVault", "password": ""})
                app.update_idletasks()
                self.assertFalse(mv.tutorial_overlay.active)

                # Clicking "View tutorial" inside Settings closes Settings and launches the tutorial
                mv.show_settings()
                self.assertEqual(mv.view_tutorial_button.cget("text"), "View tutorial")
                mv.view_tutorial_button.invoke()
                self.assertFalse(mv.settings_dialog.winfo_exists())
                self.assertTrue(mv.tutorial_overlay.active)
                mv.tutorial_overlay.finish()
                self.assertFalse(mv.tutorial_overlay.active)
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_auto_fetch_github_release_and_prompt_user_to_update(self) -> None:
        from app.core.updater import ReleaseInfo
        from main import MainApp

        app = self._create_gui_or_skip(MainApp)
        try:
            release = ReleaseInfo(
                version="9.9.9",
                tag_name="v9.9.9",
                html_url="https://github.com/niranjan-op/Notes/releases/tag/v9.9.9",
                installer_url="https://github.com/niranjan-op/Notes/releases/download/v9.9.9/SecureNotes-Setup-9.9.9-x64.exe",
                installer_name="SecureNotes-Setup-9.9.9-x64.exe",
                installer_size=1024,
                body="## What's New\n- Rich text & image clipboard copy\n- Image viewer with edit history",
            )
            app._on_auto_update_found(release)
            self.assertIsNotNone(app.update_dialog)
            self.assertTrue(app.update_dialog.winfo_exists())
            self.assertEqual(app._prompted_release_version, "9.9.9")
            self.assertTrue(hasattr(app.update_dialog, "release_notes_box"))
            self.assertIn("edit history", app.update_dialog.release_notes_box.get("1.0", "end"))
            self.assertIn(
                app.update_dialog.update_btn.cget("text"),
                {"Update & Restart", "Download v9.9.9…"},
            )
            self.assertEqual(app.update_dialog.later_btn.cget("text"), "Later")

            # Dismissing via "Later" closes the dialog and prevents duplicate prompts for the same version
            app.update_dialog.later_btn.invoke()
            self.assertFalse(app.update_dialog.winfo_exists())
            app._on_auto_update_found(release)
            self.assertFalse(app.update_dialog.winfo_exists())
        finally:
            app.destroy()

    def test_copy_text_images_and_mixed_content_to_clipboard(self) -> None:
        import io
        import re
        import sys
        import tempfile
        from PIL import Image
        from app.UI.brand import icon_image
        from app.UI.markdown_editor import (
            build_cf_html,
            copy_content_to_clipboard,
            copy_image_to_clipboard,
            grab_clipboard_images,
            markdown_to_clipboard_html,
        )
        from main import MainApp

        # Verify the new copy toolbar icon renders cleanly
        self.assertIsNotNone(icon_image("copy", 16))

        # Verify CF_HTML byte offsets are exact even with multi-byte UTF-8 characters
        cf_bytes = build_cf_html("<p>Hello — Café 🚀</p>")
        self.assertTrue(cf_bytes.endswith(b"\x00"))
        cf_str = cf_bytes[:-1].decode("utf-8")
        offsets = {
            m.group(1): int(m.group(2))
            for m in re.finditer(r"(StartHTML|EndHTML|StartFragment|EndFragment):(\d{10})", cf_str)
        }
        self.assertEqual(cf_bytes[offsets["StartHTML"]:offsets["StartHTML"] + 6], b"<html>")
        self.assertEqual(cf_bytes[offsets["EndHTML"] - 7:offsets["EndHTML"]], b"</html>")
        self.assertEqual(
            cf_bytes[offsets["StartFragment"]:offsets["EndFragment"]].decode("utf-8"),
            "<p>Hello — Café 🚀</p>",
        )

        # Build PNG and GIF fixtures
        png_buf = io.BytesIO()
        Image.new("RGBA", (32, 24), (60, 120, 240, 200)).save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()

        gif_buf = io.BytesIO()
        Image.new("RGBA", (20, 20), (255, 40, 40, 255)).save(
            gif_buf,
            format="GIF",
            save_all=True,
            append_images=[Image.new("RGBA", (20, 20), (40, 255, 40, 255))],
            duration=70,
            loop=0,
        )
        gif_bytes = gif_buf.getvalue()
        assets = {"assets/shot.png": png_bytes, "assets/anim.gif": gif_bytes}

        md_doc = (
            "# Spec\n\n"
            "Summary with **bold** and `code`.\n\n"
            "![shot](assets/shot.png)\n"
            "![anim](assets/anim.gif)\n"
        )
        html_frag, img_count = markdown_to_clipboard_html(md_doc, resolve_image=assets.get)
        self.assertEqual(img_count, 2)
        self.assertIn("<h1>Spec</h1>", html_frag)
        self.assertIn("<strong>bold</strong>", html_frag)
        self.assertIn("<code>code</code>", html_frag)
        self.assertIn("data:image/png;base64,", html_frag)
        self.assertIn("data:image/gif;base64,", html_frag)

        # Copying an image then copying pure text clears the stale image fallback
        clip_root = self._create_gui_or_skip(lambda: __import__("tkinter").Tk())
        try:
            self.assertTrue(copy_image_to_clipboard(png_bytes, "shot"))
            ok_text, count_text = copy_content_to_clipboard(
                "Plain copied text", resolve_image=assets.get, tk_widget=clip_root
            )
            self.assertTrue(ok_text)
            self.assertEqual(count_text, 0)
            if sys.platform == "win32":
                self.assertEqual(grab_clipboard_images(), [])

            # Copying mixed text + image writes real image formats (CF_DIB/PNG) + rich HTML + clean text (no raw path!)
            ok_mix, count_mix = copy_content_to_clipboard(
                "Check this:\n![shot](assets/shot.png)\nDone.",
                resolve_image=assets.get,
                tk_widget=clip_root,
            )
            self.assertTrue(ok_mix)
            self.assertEqual(count_mix, 1)
            if sys.platform == "win32":
                from PIL import ImageGrab
                from app.UI.markdown_editor import _grab_win32_clipboard_markdown

                grabbed = ImageGrab.grabclipboard()
                self.assertIsInstance(grabbed, Image.Image)
                self.assertEqual(grabbed.size, (32, 24))
                # Plain text on OS clipboard must NOT contain the raw vault image path
                os_text = clip_root.clipboard_get()
                self.assertIn("Check this:", os_text)
                self.assertIn("Done.", os_text)
                self.assertNotIn("assets/shot.png", os_text)
                self.assertNotIn("![shot]", os_text)
                # In-app Markdown format preserves exact Markdown for pasting inside Secure Notes
                self.assertEqual(_grab_win32_clipboard_markdown(), "Check this:\n![shot](assets/shot.png)\nDone.")
        finally:
            clip_root.destroy()

        # Full MainView integration: Ctrl+C on selection, Copy note button, and Reading mode
        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                cf.create_filesystem_vault("CopyVault", parent_dir=Path(tmp) / "CopyRoot")
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": "CopyVault", "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                rel_png = mv.vault.save_attachment(png_bytes, ".png", "diagram")
                nid = mv.vault.create_note("Copy Test", f"Intro text\n\n![diagram]({rel_png})\n\nOutro text")
                mv._reload()
                mv.open_note(nid)
                app.update_idletasks()

                # Selecting only the image markdown line and triggering _on_copy returns 'break' and copies image
                tb = mv.editor._textbox
                tb.tag_remove("sel", "1.0", "end")
                tb.tag_add("sel", "3.0", "3.end")
                self.assertEqual(mv.md_controller._on_copy(), "break")
                self.assertIn("Copied image", mv.status.cget("text"))

                # Selecting text + image copies both and reports image count
                tb.tag_remove("sel", "1.0", "end")
                tb.tag_add("sel", "1.0", "5.end")
                self.assertEqual(mv.md_controller._on_copy(), "break")
                self.assertIn("1 image", mv.status.cget("text"))

                # Copy note button copies entire note when nothing is selected
                tb.tag_remove("sel", "1.0", "end")
                tb.mark_set("insert", "1.0")
                self.assertTrue(mv.copy_selection_or_note())
                self.assertIn("Copied note", mv.status.cget("text"))
                self.assertIn("1 image", mv.status.cget("text"))
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_note_zoom_touchpad_pinch_shortcuts_and_scaling(self) -> None:
        import io
        import tempfile
        from types import SimpleNamespace
        from PIL import Image
        from app.UI.markdown_editor import ZOOM_MAX, ZOOM_MIN
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                cf.create_filesystem_vault("ZoomVault", parent_dir=Path(tmp) / "ZoomRoot")
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": "ZoomVault", "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                png_buf = io.BytesIO()
                Image.new("RGBA", (120, 80), (40, 140, 220, 255)).save(png_buf, format="PNG")
                rel_png = mv.vault.save_attachment(png_buf.getvalue(), ".png", "chart")

                nid = mv.vault.create_note(
                    "Zoom Note",
                    f"# Heading\n\nBody text\n\n![chart]({rel_png})\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n",
                )
                mv._reload()
                mv.open_note(nid)
                mv.editor._textbox.mark_set("insert", "3.0")
                mv.md_controller.render()
                app.update_idletasks()

                ctrl = mv.md_controller
                self.assertAlmostEqual(ctrl.zoom_level, 1.0, places=2)
                self.assertFalse(bool(mv.zoom_badge.grid_info()))

                base_img_lbl = next(w for w in ctrl._embedded_widgets if getattr(w, "_md_image_target", None))
                base_media_w = base_img_lbl.winfo_reqwidth()

                # Simulate precision touchpad pinch-out (fractional Ctrl+MouseWheel deltas)
                self.assertEqual(ctrl.handle_zoom_wheel(SimpleNamespace(delta=60)), "break")
                self.assertAlmostEqual(ctrl.zoom_level, 1.05, places=2)
                self.assertEqual(ctrl.handle_zoom_wheel(SimpleNamespace(delta=60)), "break")
                self.assertAlmostEqual(ctrl.zoom_level, 1.10, places=2)

                # Zoom in to 150% and verify fonts, title, zoom badge, and embedded image all scale up
                ctrl.set_zoom(1.5, immediate=True)
                app.update_idletasks()
                self.assertAlmostEqual(ctrl.zoom_level, 1.5, places=2)
                self.assertEqual(mv.zoom_badge.cget("text"), "150%")
                self.assertTrue(bool(mv.zoom_badge.grid_info()))
                self.assertGreater(mv.title.cget("font")[1], 26)
                self.assertGreater(mv.editor.cget("font")[1], 15)

                zoomed_img_lbl = next(w for w in ctrl._embedded_widgets if getattr(w, "_md_image_target", None))
                self.assertGreater(zoomed_img_lbl.winfo_reqwidth(), base_media_w)

                # Changing editor font preserves active zoom scale
                mv.change_editor_font("Georgia")
                self.assertEqual(mv.editor.cget("font")[0], "Georgia")
                self.assertEqual(mv.editor.cget("font")[1], round(15 * 1.5))

                # Clamping at upper and lower bounds
                self.assertEqual(ctrl.set_zoom(10.0), ZOOM_MAX)
                self.assertEqual(ctrl.set_zoom(0.05), ZOOM_MIN)

                # Clicking zoom badge resets back to 100% and hides the badge
                mv.zoom_badge.invoke()
                self.assertAlmostEqual(ctrl.zoom_level, 1.0, places=2)
                self.assertFalse(bool(mv.zoom_badge.grid_info()))

                # Persist zoom preference
                ctrl.set_zoom(1.3, immediate=True)
                mv._persist_editor_zoom()
                self.assertEqual(cf.get_preference("editor_zoom"), "1.30")
            finally:
                app.destroy()
                cf.base_path = old_base

    def test_image_viewer_zoom_rotate_crop_and_vault_persistence(self) -> None:
        import io
        import tempfile
        from types import SimpleNamespace
        from PIL import Image
        from app.UI.brand import icon_image
        from app.UI.image_viewer import ImageEditSession
        from main import MainApp

        # Verify all new viewer toolbar icons render cleanly and reset differs from rotate_cw
        from app.UI.brand import APP_VERSION, _draw

        for icon_name in ("zoom_in", "zoom_out", "rotate_ccw", "rotate_cw", "crop", "undo", "maximize", "history", "reset"):
            self.assertIsNotNone(icon_image(icon_name, 16))
        self.assertNotEqual(
            _draw("reset", "#FFFFFF").tobytes(),
            _draw("rotate_cw", "#FFFFFF").tobytes(),
        )
        self.assertEqual(APP_VERSION, "1.5.4")

        # 1. Pure ImageEditSession transforms on static PNG
        png_buf = io.BytesIO()
        Image.new("RGBA", (160, 100), (30, 120, 210, 255)).save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()

        sess = ImageEditSession(png_bytes, "photo.png")
        self.assertEqual(sess.size, (160, 100))
        self.assertFalse(sess.modified)
        sess.rotate_right()
        self.assertEqual(sess.size, (100, 160))
        self.assertTrue(sess.modified)
        self.assertTrue(sess.crop((10, 20, 90, 120)))
        self.assertEqual(sess.size, (80, 100))
        self.assertTrue(sess.undo())
        self.assertEqual(sess.size, (100, 160))
        self.assertTrue(sess.reset())
        self.assertEqual(sess.size, (160, 100))
        self.assertFalse(sess.modified)

        # 2. Pure ImageEditSession transforms on multi-frame animated GIF preserve animation
        gif_buf = io.BytesIO()
        f1 = Image.new("RGBA", (80, 50), (255, 0, 0, 255))
        f2 = Image.new("RGBA", (80, 50), (0, 255, 0, 255))
        f1.save(gif_buf, format="GIF", save_all=True, append_images=[f2], duration=75, loop=0)
        gif_sess = ImageEditSession(gif_buf.getvalue(), "anim.gif")
        self.assertTrue(gif_sess.is_animated)
        gif_sess.rotate_left()
        self.assertEqual(gif_sess.size, (50, 80))
        self.assertTrue(gif_sess.crop((5, 10, 45, 70)))
        out_gif, out_ext = gif_sess.export_bytes()
        self.assertEqual(out_ext, ".gif")
        with Image.open(io.BytesIO(out_gif)) as checked_gif:
            self.assertEqual(checked_gif.size, (40, 60))
            self.assertTrue(getattr(checked_gif, "is_animated", False))
            self.assertEqual(getattr(checked_gif, "n_frames", 1), 2)

        # 3. Vault.update_attachment on encrypted SQLCipher vault + GUI ImageViewerDialog flow on filesystem vault
        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                # Encrypted vault update_attachment persistence
                cf.update_config("EncImgVault")
                self.assertTrue(cf.create_db("pw-img", "EncImgVault"))
                enc_v = Vault("EncImgVault", "pw-img")
                try:
                    rel_enc = enc_v.save_attachment(png_bytes, ".png", "diagram")
                    rotated_sess = ImageEditSession(png_bytes, "diagram.png")
                    rotated_sess.rotate_right()
                    rotated_bytes, rot_ext = rotated_sess.export_bytes()
                    updated_path = enc_v.update_attachment(rel_enc, rotated_bytes, extension=rot_ext)
                    self.assertEqual(updated_path, rel_enc)
                finally:
                    enc_v.close()
                enc_v2 = Vault("EncImgVault", "pw-img")
                try:
                    reloaded = enc_v2.get_attachment(rel_enc)
                    self.assertIsNotNone(reloaded)
                    with Image.open(io.BytesIO(reloaded)) as im:
                        self.assertEqual(im.size, (100, 160))
                    # History persisted across vault reopen and excluded from notes()/attachments()
                    enc_hist = enc_v2.attachment_history(rel_enc)
                    self.assertEqual(len(enc_hist), 1)
                    self.assertEqual(enc_v2.notes(), [])
                    self.assertEqual(set(enc_v2.attachments().keys()), {rel_enc})
                    orig_rev = enc_v2.get_attachment_revision(rel_enc, enc_hist[0].revision_id)
                    self.assertIsNotNone(orig_rev)
                    with Image.open(io.BytesIO(orig_rev)) as orig_im:
                        self.assertEqual(orig_im.size, (160, 100))
                finally:
                    enc_v2.close()

                # GUI ImageViewerDialog zoom, rotate, crop, and Save to vault
                cf.create_filesystem_vault("ViewerVault", parent_dir=Path(tmp) / "ViewerRoot")
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": "ViewerVault", "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                rel_png = mv.vault.save_attachment(png_bytes, ".png", "sample")
                nid = mv.vault.create_note("Viewer Test", f"![sample]({rel_png})\n")
                mv._reload()
                mv.open_note(nid)
                app.update_idletasks()

                dlg = mv.open_image_viewer(rel_png)
                self.assertIsNotNone(dlg)
                self.assertTrue(dlg.winfo_exists())
                self.assertEqual(dlg.session.size, (160, 100))

                # Zoom in / out / wheel zoom
                z0 = dlg.set_zoom(1.0)
                self.assertGreater(dlg.zoom_in(), z0)
                self.assertEqual(dlg._on_wheel(SimpleNamespace(delta=120, x=100, y=100)), "break")
                self.assertGreater(dlg.zoom, z0)

                # Rotate + interactive crop + Save back to vault
                dlg.rotate_right()
                self.assertEqual(dlg.session.size, (100, 160))
                dlg.enter_crop_mode()
                self.assertTrue(dlg.crop_mode)
                dlg.crop_rect_img = [10.0, 20.0, 90.0, 120.0]
                self.assertTrue(dlg.apply_crop())
                self.assertFalse(dlg.crop_mode)
                self.assertEqual(dlg.session.size, (80, 100))

                self.assertTrue(dlg.save_to_note())
                self.assertFalse(dlg.session.modified)
                saved_bytes = mv.vault.get_attachment(rel_png)
                self.assertIsNotNone(saved_bytes)
                with Image.open(io.BytesIO(saved_bytes)) as saved_im:
                    self.assertEqual(saved_im.size, (80, 100))

                # Copy current image from viewer
                self.assertTrue(dlg.copy_current_image())
                dlg.close()
                self.assertFalse(dlg.winfo_exists())

                # Clicking an embedded image in Editing mode opens the viewer directly (not raw markdown)
                mv.editor._textbox.mark_set("insert", "2.0")
                mv.md_controller.render()
                self.assertEqual(mv.md_controller._on_media_click(1, 0, rel_png), "break")
                self.assertIsNotNone(mv.image_viewer_dialog)
                self.assertTrue(mv.image_viewer_dialog.winfo_exists())
                mv.image_viewer_dialog.close()

                # Opening the viewer from Reading mode still allows saving image edits
                mv.set_reading_mode(True, announce=False)
                dlg_read = mv.open_image_viewer(rel_png)
                self.assertIsNotNone(dlg_read)
                self.assertFalse(dlg_read.readonly)
                dlg_read.rotate_left()
                self.assertEqual(str(dlg_read.save_btn.cget("state")), "normal")
                self.assertTrue(dlg_read.save_to_note())
                # Two saved edits -> history holds Original (160x100) + previous saved edit (80x100)
                hist = mv.vault.attachment_history(rel_png)
                self.assertEqual(len(hist), 2)
                self.assertEqual(str(dlg_read.history_btn.cget("state")), "normal")
                # Rewind to previous edit recovers 80x100
                self.assertTrue(dlg_read.rewind_previous(save_now=False))
                self.assertEqual(dlg_read.session.size, (80, 100))
                self.assertTrue(dlg_read.session.modified)
                # Undo reverts rewind, then Reset with no unsaved edits loads Original (160x100)
                self.assertTrue(dlg_read.undo_edit())
                self.assertFalse(dlg_read.session.modified)
                self.assertTrue(dlg_read.reset_edits())
                self.assertEqual(dlg_read.session.size, (160, 100))
                self.assertTrue(dlg_read.save_to_note())
                with Image.open(io.BytesIO(mv.vault.get_attachment(rel_png))) as restored_im:
                    self.assertEqual(restored_im.size, (160, 100))
                dlg_read.close()
                mv.set_reading_mode(False, announce=False)
            finally:
                app.destroy()
                gc.collect()
                cf.base_path = old_base

    def test_time_capsule_seal_countdown_search_hiding_and_unseal(self) -> None:
        from datetime import datetime, timedelta
        import tempfile
        from app.core.time_capsule import (
            CapsuleLockedError,
            capsule_progress,
            format_countdown,
            is_time_capsule,
            parse_capsule,
            preset_unlock_dates,
            seal_capsule,
            short_capsule_badge,
            unseal_capsule,
        )
        from app.UI.brand import icon_image
        from main import MainApp

        self.assertIsNotNone(icon_image("capsule", 16))
        self.assertEqual(len(preset_unlock_dates()), 5)

        sealed_at = datetime(2026, 12, 12, 10, 0, 0)
        unlock_at = datetime(2027, 6, 12, 10, 0, 0)
        secret_md = "# Dear Future Me\n\nSecret phrase: **nebula-horizon** and [[HiddenTarget]] 🚀"

        sealed = seal_capsule(secret_md, unlock_at, hint="Open next summer", sealed_at=sealed_at)
        self.assertTrue(is_time_capsule(sealed))
        self.assertNotIn("nebula-horizon", sealed)
        self.assertNotIn("HiddenTarget", sealed)
        self.assertEqual(Vault.links(sealed), set())

        meta = parse_capsule(sealed)
        self.assertIsNotNone(meta)
        self.assertEqual(meta.hint, "Open next summer")
        self.assertFalse(meta.is_ready(sealed_at + timedelta(days=10)))
        self.assertTrue(meta.is_ready(unlock_at))

        # Locked before unlock_at; unlocks cleanly at/after unlock_at or with force=True
        with self.assertRaises(CapsuleLockedError):
            unseal_capsule(sealed, now=sealed_at + timedelta(days=5))
        self.assertEqual(unseal_capsule(sealed, now=unlock_at), secret_md)
        self.assertEqual(unseal_capsule(sealed, now=sealed_at + timedelta(minutes=1), force=True), secret_md)

        # Tampering with hint invalidates HMAC integrity check
        tampered = sealed.replace("Open next summer", "Tampered hint")
        with self.assertRaises(ValueError):
            unseal_capsule(tampered, now=unlock_at)

        # Countdown, badge, and progress helpers
        cd_text, is_ready = format_countdown(unlock_at, now=sealed_at + timedelta(days=2))
        self.assertFalse(is_ready)
        self.assertIn("d", cd_text)
        self.assertEqual(short_capsule_badge(unlock_at, now=unlock_at), "Ready!")
        self.assertAlmostEqual(
            capsule_progress(sealed_at, unlock_at, now=sealed_at + (unlock_at - sealed_at) / 2),
            0.5,
            places=2,
        )

        # Full MainView integration: seal, overlay, search hiding, ready banner, and unseal
        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                cf.create_filesystem_vault("CapsuleVault", parent_dir=Path(tmp) / "CapsuleRoot")
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                app.show_frame("MainView", context={"vault_name": "CapsuleVault", "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]

                # Tutorial includes time_capsule step
                self.assertIn("time_capsule", {s.key for s in mv.tutorial_overlay.steps})

                nid = mv.vault.create_note("Future Letter", secret_md)
                mv._reload()
                mv.open_note(nid)
                app.update_idletasks()

                future_dt = datetime.now() + timedelta(days=30)
                self.assertTrue(mv.seal_note(nid, future_dt, hint="Birthday surprise"))
                self.assertTrue(mv._capsule_open)
                self.assertTrue(mv.capsule_overlay.is_visible)
                self.assertEqual(mv.editor.get("1.0", "end-1c"), "")
                self.assertFalse(mv.copy_current_note())

                # Saving while overlay is visible must NOT overwrite the sealed capsule
                mv.save()
                self.assertTrue(is_time_capsule(mv._note(nid).content))

                # Search must NOT match sealed plaintext, but DOES match teaser hint
                mv.search.delete(0, "end")
                mv.search.insert(0, "nebula-horizon")
                mv.refresh_tree()
                self.assertNotIn(("note", nid), mv._rows)

                mv.search.delete(0, "end")
                mv.search.insert(0, "Birthday")
                mv.refresh_tree()
                self.assertIn(("note", nid), mv._rows)
                mv.search.delete(0, "end")
                mv.refresh_tree()

                # Force-break seal restores exact original Markdown and hides overlay
                self.assertTrue(mv._unseal_current_capsule(force=True))
                self.assertFalse(mv._capsule_open)
                self.assertFalse(mv.capsule_overlay.is_visible)
                self.assertEqual(mv.editor.get("1.0", "end-1c").replace("\r\n", "\n"), secret_md)
                self.assertEqual(Vault.links(mv._note(nid).content), {"HiddenTarget"})

                # Ready-to-open capsule announces on vault open and unseals without force=True
                past_sealed = seal_capsule(
                    "Hello from the past!",
                    datetime.now() - timedelta(minutes=1),
                    hint="Ready now",
                    sealed_at=datetime.now() - timedelta(days=2),
                )
                mv.vault.create_note("Past Capsule", past_sealed)
                mv.lock(navigate=False)
                app.show_frame("MainView", context={"vault_name": "CapsuleVault", "password": ""})
                app.update_idletasks()
                self.assertIn("Time Capsule", mv.status.cget("text"))
                ready_note = next(n for n in mv._all_notes if n.title == "Past Capsule")
                mv.open_note(ready_note.id)
                self.assertTrue(mv._capsule_open)
                self.assertTrue(mv._unseal_current_capsule(force=False))
                self.assertEqual(mv.editor.get("1.0", "end-1c").replace("\r\n", "\n"), "Hello from the past!")
            finally:
                app.destroy()
                gc.collect()
                cf.base_path = old_base

    def test_rename_vault_welcome_search_filter_and_switcher(self) -> None:
        import tempfile
        import customtkinter as ctk
        from main import MainApp

        with tempfile.TemporaryDirectory() as tmp:
            old_base = cf.base_path
            cf.base_path = tmp
            try:
                # 1. Rename encrypted vault preserves notes and unlocks under new name
                cf.update_config("SecretBox")
                self.assertTrue(cf.create_db("pw-123", "SecretBox"))
                v_enc = Vault("SecretBox", "pw-123")
                try:
                    v_enc.create_note("Top Secret", "Still intact")
                finally:
                    v_enc.close()
                gc.collect()

                self.assertEqual(cf.rename_vault("SecretBox", "PrivateBox"), "PrivateBox")
                self.assertIn("PrivateBox", cf.read_config()[0])
                self.assertNotIn("SecretBox", cf.read_config()[0])
                v_enc2 = Vault("PrivateBox", "pw-123")
                try:
                    self.assertEqual([n.title for n in v_enc2.notes()], ["Top Secret"])
                finally:
                    v_enc2.close()
                gc.collect()

                # 2. Rename local-folder vault updates label without moving directory on disk
                fs_dir = cf.create_filesystem_vault("WorkNotes", parent_dir=Path(tmp) / "WorkRoot")
                self.assertEqual(cf.rename_vault("WorkNotes", "OfficeNotes"), "OfficeNotes")
                self.assertEqual(cf.get_vault_dir("OfficeNotes"), fs_dir)
                cf.create_filesystem_vault("SecondFolder", parent_dir=Path(tmp) / "SecondRoot")

                # 3. WelcomeView scrollable list, search, Vault/Folder filter, and MainView switcher
                app = self._create_gui_or_skip(MainApp)
            except BaseException:
                cf.base_path = old_base
                raise
            try:
                wv = app.frames["WelcomeView"]
                wv.update_view()
                self.assertIsInstance(wv.vault_list, ctk.CTkScrollableFrame)

                # Filter to encrypted Vault only -> shows PrivateBox only
                wv._on_filter_change("Vault")
                rows_enc = [c for c in wv.vault_list.winfo_children() if isinstance(c, ctk.CTkFrame) and c.cget("height") == 44]
                self.assertEqual(len(rows_enc), 1)

                # Filter to Folder only -> shows OfficeNotes + SecondFolder
                wv._on_filter_change("Folder")
                rows_fs = [c for c in wv.vault_list.winfo_children() if isinstance(c, ctk.CTkFrame) and c.cget("height") == 44]
                self.assertEqual(len(rows_fs), 2)

                # Search narrows list
                wv.vault_search.insert(0, "Office")
                wv.refresh_vault_list()
                rows_match = [c for c in wv.vault_list.winfo_children() if isinstance(c, ctk.CTkFrame) and c.cget("height") == 44]
                self.assertEqual(len(rows_match), 1)

                # MainView vault switcher opens styled in-app popover and switches folder vaults
                app.show_frame("MainView", context={"vault_name": "OfficeNotes", "password": ""})
                app.update_idletasks()
                mv = app.frames["MainView"]
                self.assertEqual(mv.vault.name, "OfficeNotes")
                self.assertIn("Custom file types", mv.filter_entry_label.cget("text"))
                mv._show_vault_switcher_menu()
                self.assertIsNotNone(mv._vault_popover)
                self.assertTrue(mv._vault_popover.winfo_exists())
                mv._close_vault_switcher()
                self.assertIsNone(mv._vault_popover)
                mv.switch_vault("SecondFolder")
                app.update_idletasks()
                self.assertEqual(mv.vault.name, "SecondFolder")
                self.assertEqual(mv.vault_label.cget("text"), "SecondFolder")

                # Knowledge Graph chronological Timelapse reveals notes one by one in creation order
                from app.core.vault import Note

                n_old = Note(1, 0, "First", "[[Second]]", True, "2026-01-01 10:00:00", "2026-01-01 10:00:00")
                n_mid = Note(2, 0, "Second", "[[Third]]", True, "2026-03-15 10:00:00", "2026-03-15 10:00:00")
                n_new = Note(3, 0, "Third", "End", True, "2026-06-20 10:00:00", "2026-06-20 10:00:00")
                gv = mv.graph_view
                gv.set_graph_data(
                    [n_new, n_old, n_mid],
                    {1: {"second"}, 2: {"third"}, 3: set()},
                    active_note_id=1,
                    preserve_positions=False,
                )
                self.assertEqual(gv._chrono_order, [1, 2, 3])
                self.assertTrue(gv.start_timelapse())
                self.assertTrue(gv._timelapse_active)
                self.assertEqual(set(gv._visible_subgraph()[0].keys()), {1})
                self.assertIn("1/3", gv.stats_label.cget("text"))
                gv._step_timelapse()
                self.assertEqual(set(gv._visible_subgraph()[0].keys()), {1, 2})
                gv._step_timelapse()
                self.assertEqual(set(gv._visible_subgraph()[0].keys()), {1, 2, 3})
                gv.stop_timelapse()
                self.assertFalse(gv._timelapse_active)
                self.assertEqual(len(gv._visible_subgraph()[0]), 3)
            finally:
                app.destroy()
                gc.collect()
                cf.base_path = old_base

    def test_portable_bundle_export_and_import_across_pcs(self) -> None:
        import io
        import tempfile
        from PIL import Image

        png_buf = io.BytesIO()
        Image.new("RGBA", (24, 24), (80, 160, 240, 255)).save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()

        with tempfile.TemporaryDirectory() as pc_a, tempfile.TemporaryDirectory() as pc_b:
            old_base = cf.base_path
            bundle = Path(pc_a) / "transfer.snbak"
            try:
                # --- PC A: create encrypted vault + local-folder vault + preferences ---
                cf.base_path = pc_a
                cf.set_preference("color_theme", "nord")
                cf.set_preference("editor_font", "Georgia")

                cf.update_config("Personal")
                self.assertTrue(cf.create_db("master-pw", "Personal"))
                v_enc = Vault("Personal", "master-pw")
                try:
                    proj = v_enc.create_folder("Projects")
                    sub = v_enc.create_folder("2026", proj)
                    rel_img = v_enc.save_attachment(png_bytes, ".png", "pic")
                    v_enc.create_note("Roadmap", f"# Plans\n![pic]({rel_img})", folder_id=sub)
                finally:
                    v_enc.close()
                gc.collect()

                fs_root = Path(pc_a) / "UserFolders"
                cf.create_filesystem_vault("Work", parent_dir=fs_root)
                v_fs = Vault("Work")
                try:
                    eng = v_fs.create_folder("Engineering")
                    v_fs.create_folder("EmptySub", eng)
                    fs_img = v_fs.save_attachment(png_bytes, ".png", "diagram")
                    v_fs.create_note("Design", f"See ![d]({fs_img})", folder_id=eng)
                finally:
                    v_fs.close()

                exported_count = cf.export_portable_bundle(bundle)
                self.assertEqual(exported_count, 2)
                self.assertTrue(bundle.is_file())

                # --- PC B: completely empty machine, import .snbak ---
                cf.base_path = pc_b
                restored = cf.import_portable_bundle(bundle)
                self.assertEqual(set(restored), {"Personal", "Work"})
                self.assertEqual(cf.get_preference("color_theme"), "nord")
                self.assertEqual(cf.get_preference("editor_font"), "Georgia")

                # Verify encrypted vault unlocks with original password & preserves folders/notes/assets
                v_enc_b = Vault("Personal", "master-pw")
                try:
                    self.assertEqual({f.name for f in v_enc_b.folders()}, {"Projects", "2026"})
                    notes_b = v_enc_b.notes()
                    self.assertEqual([n.title for n in notes_b], ["Roadmap"])
                    self.assertEqual(v_enc_b.get_attachment(rel_img), png_bytes)
                finally:
                    v_enc_b.close()
                gc.collect()

                # Verify local-folder vault preserves nested + empty folders, notes, and assets
                v_fs_b = Vault("Work")
                try:
                    self.assertEqual({f.name for f in v_fs_b.folders()}, {"Engineering", "EmptySub"})
                    self.assertEqual([n.title for n in v_fs_b.notes()], ["Design"])
                    self.assertEqual(v_fs_b.get_attachment(fs_img), png_bytes)
                finally:
                    v_fs_b.close()

                # Re-importing onto PC B must NOT overwrite existing vaults (auto-suffixes Restored)
                restored_again = cf.import_portable_bundle(bundle)
                self.assertEqual(set(restored_again), {"Personal (Restored)", "Work (Restored)"})
                v_enc_dup = Vault("Personal (Restored)", "master-pw")
                try:
                    self.assertEqual([n.title for n in v_enc_dup.notes()], ["Roadmap"])
                finally:
                    v_enc_dup.close()
                gc.collect()
            finally:
                cf.base_path = old_base

    def test_knowledge_graph_3d_mode_physics_orbit_and_depth_picking(self) -> None:
        import math
        from types import SimpleNamespace
        import customtkinter as ctk
        from app.core.vault import FolderItem, Note
        from app.UI.graph_view import (
            ALPHA_DECAY,
            KnowledgeGraphView,
            _DEFAULT_PITCH_3D,
            _DEFAULT_YAW_3D,
            build_knowledge_graph,
            step_force_layout,
        )

        # 1. Verify 3D physics + hierarchy tiers + community detection on a connected multi-topic vault
        folders = [
            FolderItem(1, "Architecture", 0),
            FolderItem(2, "SubArch", 1),
            FolderItem(3, "Research", 0),
        ]
        notes = [
            Note(1, 1, "_index", "", True, "2026-01-01", "2026-01-01", ".md"),
            Note(2, 2, "Core Engine", "", True, "2026-01-02", "2026-01-02", ".md"),
            Note(3, 2, "Storage", "", True, "2026-01-03", "2026-01-03", ".md"),
            Note(4, 2, "Crypto", "", True, "2026-01-04", "2026-01-04", ".md"),
            Note(5, 3, "ML Hub", "", True, "2026-01-05", "2026-01-05", ".md"),
            Note(6, 3, "Deep KT", "", True, "2026-01-06", "2026-01-06", ".md"),
            Note(7, 3, "BKT Stack", "", True, "2026-01-07", "2026-01-07", ".md"),
            Note(8, 3, "Dataset", "", True, "2026-01-08", "2026-01-08", ".md"),
            Note(9, 0, "Orphan Idea", "", True, "2026-01-09", "2026-01-09", ".md"),
        ]
        links = {
            1: {"core engine", "storage", "crypto", "ml hub"},
            2: {"storage", "crypto"},
            3: {"crypto"},
            5: {"deep kt", "bkt stack", "dataset"},
            6: {"bkt stack", "dataset"},
            7: {"dataset"},
        }
        nodes, edges = build_knowledge_graph(notes, links)
        self.assertEqual(nodes[1].tier, 0)  # Hub (_index with 4 links)
        self.assertEqual(nodes[9].tier, 3)  # Orphan
        # Connected graph splits into multiple topic communities instead of one uniform cluster
        topic_ids = {n.community for n in nodes.values() if n.community >= 0}
        self.assertGreaterEqual(len(topic_ids), 2)

        alpha = 1.0
        displacements: list[float] = []
        for _ in range(180):
            alpha += (0.0 - alpha) * ALPHA_DECAY
            displacements.append(step_force_layout(nodes, edges, alpha, mode_3d=True, hierarchy_tiers=True))

        for node in nodes.values():
            self.assertTrue(math.isfinite(node.x) and math.isfinite(node.y) and math.isfinite(node.z))
            self.assertTrue(math.isfinite(node.vx) and math.isfinite(node.vy) and math.isfinite(node.vz))
        zs = [n.z for n in nodes.values()]
        self.assertGreater(max(zs) - min(zs), 80.0)
        # Hub tier floats above Orphan tier on Y when hierarchy_tiers=True
        self.assertLess(nodes[1].y, nodes[9].y)
        self.assertLess(sum(displacements[-10:]) / 10.0, 0.35)

        # 2. Verify KnowledgeGraphView 3D toggle, color modes (Hierarchy/Folder/Topics), legend, orbit & picking
        root = self._create_gui_or_skip(ctk.CTk)
        try:
            opened: list[int] = []
            gv = KnowledgeGraphView(root, on_open_note=opened.append, on_close=lambda: None)
            gv.pack(fill="both", expand=True)
            root.update_idletasks()
            gv.set_graph_data(notes, links, active_note_id=1, folders=folders)

            initial_node_items = dict(gv._node_items)
            self.assertFalse(gv.mode_3d)
            self.assertEqual(gv.color_mode, "hierarchy")

            # Hierarchy mode gives Hubs, Bridges/Leaves, and Orphans distinct colors
            hub_col = gv._node_fill_color(gv.nodes[1], is_dark=True)
            orphan_col = gv._node_fill_color(gv.nodes[9], is_dark=True)
            self.assertNotEqual(hub_col, orphan_col)

            # Folder mode groups nested SubArch under Architecture and distinguishes Research
            gv.set_color_mode("folder")
            self.assertEqual(
                gv._node_fill_color(gv.nodes[1], is_dark=True),
                gv._node_fill_color(gv.nodes[2], is_dark=True),
            )
            self.assertNotEqual(
                gv._node_fill_color(gv.nodes[1], is_dark=True),
                gv._node_fill_color(gv.nodes[5], is_dark=True),
            )
            folder_legend = [lbl for _, lbl in gv._legend_entries(is_dark=True)]
            self.assertIn("Architecture", folder_legend)
            self.assertIn("Research", folder_legend)

            # Topics mode assigns distinct colors across detected communities
            gv.set_color_mode("topics")
            topic_colors = {gv._node_fill_color(n, is_dark=True) for n in gv.nodes.values() if n.community >= 0}
            self.assertGreaterEqual(len(topic_colors), 2)

            # Cycle back to Hierarchy
            gv.cycle_color_mode()
            self.assertEqual(gv.color_mode, "hierarchy")

            gv.toggle_3d_mode()
            self.assertTrue(gv.mode_3d)
            self.assertAlmostEqual(gv.yaw, 0.0, places=3)
            self.assertAlmostEqual(gv.pitch, 1.32, places=2)
            self.assertIn("3D", gv.stats_label.cget("text"))
            self.assertTrue(any(key[3] is True for key in gv._node_sprite_cache))
            self.assertTrue(bool(gv.nav_3d_frame.place_info()))

            # Plain scroll zooms even when Windows NumLock bit (0x0008) is set
            zoom_before = gv._target_zoom
            yaw_before = gv._target_yaw
            pitch_before = gv._target_pitch
            gv._on_mousewheel(SimpleNamespace(x=200, y=150, delta=120, state=0x0008))
            self.assertGreater(gv._target_zoom, zoom_before)
            self.assertAlmostEqual(gv._target_pitch, pitch_before, places=4)

            # Shift+Scroll orbits yaw and Alt+Scroll tilts pitch effortlessly without zooming
            zoom_before = gv._target_zoom
            gv._on_shift_mousewheel(SimpleNamespace(delta=120, state=0x0001))
            self.assertGreater(gv._target_yaw, yaw_before)
            self.assertAlmostEqual(gv._target_zoom, zoom_before, places=4)
            gv._on_alt_mousewheel(SimpleNamespace(delta=-120, state=0x0008))
            self.assertGreater(gv._target_pitch, pitch_before)
            self.assertAlmostEqual(gv._target_zoom, zoom_before, places=4)

            # Hover-scroll on 3D dock sliders, view presets, and auto-spin toggle
            yaw_mid = gv._target_yaw
            gv._on_slider_wheel(SimpleNamespace(delta=120), axis="yaw")
            self.assertGreater(gv._target_yaw, yaw_mid)
            gv.set_3d_view(0.0, 1.32)
            self.assertAlmostEqual(gv._target_pitch, 1.32, places=2)
            gv.toggle_auto_spin_3d()
            self.assertTrue(gv._auto_spin_3d)
            gv.toggle_auto_spin_3d()
            self.assertFalse(gv._auto_spin_3d)

            # Orbiting via empty-canvas left drag changes yaw/pitch and shifts projected coords
            gv.nodes[1].x, gv.nodes[1].y, gv.nodes[1].z = 120.0, 0.0, 0.0
            before_sx, before_sy, _, _ = gv.project_3d(120.0, 0.0, 0.0)
            gv._on_press(SimpleNamespace(x=10, y=10, state=0))
            gv._on_drag(SimpleNamespace(x=90, y=50, state=0))
            gv._on_release(SimpleNamespace(x=90, y=50, state=0))
            self.assertNotAlmostEqual(gv.yaw, _DEFAULT_YAW_3D, places=2)
            self.assertNotAlmostEqual(gv.pitch, _DEFAULT_PITCH_3D, places=2)
            after_sx, after_sy, _, _ = gv.project_3d(120.0, 0.0, 0.0)
            self.assertGreater(math.hypot(after_sx - before_sx, after_sy - before_sy), 10.0)

            # Reset camera restores default 3D orientation
            gv.reset_camera()
            self.assertAlmostEqual(gv._target_yaw, _DEFAULT_YAW_3D, places=3)
            self.assertAlmostEqual(gv._target_pitch, _DEFAULT_PITCH_3D, places=3)

            # Frontmost node wins _node_at when two nodes align along the camera Z axis
            gv.yaw = 0.0
            gv.pitch = 0.0
            gv.zoom = 1.0
            gv.pan_x = 0.0
            gv.pan_y = 0.0
            gv.nodes[1].x, gv.nodes[1].y, gv.nodes[1].z = 0.0, 0.0, -140.0  # closer to camera
            gv.nodes[2].x, gv.nodes[2].y, gv.nodes[2].z = 0.0, 0.0, 140.0   # farther from camera
            sx, sy, _, _ = gv.project_3d(0.0, 0.0, -140.0)
            self.assertEqual(gv._node_at(sx, sy), 1)

            # Flip depths: node 2 is now in front and must be picked instead
            gv.nodes[1].z = 140.0
            gv.nodes[2].z = -140.0
            self.assertEqual(gv._node_at(sx, sy), 2)

            # Toggle back to 2D cleanly without recreating canvas items and hide 3D nav dock
            gv.toggle_3d_mode()
            self.assertFalse(gv.mode_3d)
            self.assertFalse(bool(gv.nav_3d_frame.place_info()))
            self.assertEqual(gv._node_items, initial_node_items)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
