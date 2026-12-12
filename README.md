<div align="center">
  <img src="assets/notes.png" alt="Secure Notes Logo" width="92" height="92" />

  <h1>Secure Notes</h1>

  <p>
    <strong>Encrypted, local-first Markdown notes with native desktop speed — no accounts, no cloud lock-in, no bloat.</strong>
  </p>

  <p>
    <a href="https://github.com/niranjan-op/Secure-Notes/releases/latest">
      <img src="https://img.shields.io/badge/v1.5.3-Download%20Latest-4F46E5?style=for-the-badge" alt="Download v1.5.3" />
    </a>
  </p>

  <p>
    <a href="https://github.com/niranjan-op/Secure-Notes/actions/workflows/release.yml"><img src="https://img.shields.io/github/actions/workflow/status/niranjan-op/Secure-Notes/release.yml?style=flat-square&label=release%20build" alt="Release Build" /></a>
    <a href="#download"><img src="https://img.shields.io/badge/platform-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-18181B?style=flat-square" alt="Windows, macOS, Linux" /></a>
    <a href="#security--architecture"><img src="https://img.shields.io/badge/crypto-SQLCipher%20%2B%20OpenSSL%203-15803D?style=flat-square" alt="SQLCipher + OpenSSL 3" /></a>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.13-3776AB?style=flat-square" alt="Python 3.13" /></a>
  </p>

  <p>
    <a href="#why-secure-notes">Why Secure Notes</a> &middot;
    <a href="#highlights">Highlights</a> &middot;
    <a href="#8-curated-themes--or-paint-your-own">Themes</a> &middot;
    <a href="#security--architecture">Security</a> &middot;
    <a href="#download">Download</a> &middot;
    <a href="#keyboard-shortcuts">Shortcuts</a>
  </p>

  <br />

  <img src="assets/hero-preview.gif.gif" alt="Secure Notes Desktop Workspace Preview" width="900" />
</div>

---

## Why Secure Notes?

Most note apps force a bad trade-off: **cloud tools** hold your private thoughts on someone else's servers, **Electron apps** burn hundreds of megabytes of RAM just to render text, and **plain folder editors** leave sensitive notes sitting unencrypted on disk.

**Secure Notes** is built natively in Python + C++ (`SQLCipher` & `OpenSSL 3`) so your knowledge base stays fast, offline, and yours — whether you want a **password-encrypted database vault** or an **Obsidian-style local folder on disk**.

| Capability | Secure Notes | Typical Cloud Notes | Plaintext-Only Editors |
| :--- | :---: | :---: | :---: |
| **SQLCipher encrypted vaults at rest** | ✅ | ❌ / Server-held | ❌ |
| **Open local folders (`.md`, `.txt`, `.ini`, `.env`)** | ✅ | ❌ | ✅ |
| **Zero accounts, zero telemetry, 100% offline** | ✅ | ❌ | ✅ |
| **Interactive Knowledge Graph + live Forces** | ✅ | ⚠️ Rare | ⚠️ Plugin-only |
| **8 built-in themes + Custom Palette Editor** | ✅ | ⚠️ Limited | ⚠️ CSS hacks |
| **Always-on-top Sticky Note mode** | ✅ | ❌ | ❌ |
| **Native desktop footprint (no browser runtime)** | ✅ | ❌ | ⚠️ Electron |

---

## Highlights

### ✍️ Write in Markdown. Read Like a Book.

<div align="center">
  <img src="assets/live-preview.gif" alt="Live Preview Markdown, Interactive Tables, and Wiki Links" width="880" />
</div>

- **Hybrid Live Preview**: Headings, **bold**, *italic*, `==highlights==`, inline `code`, blockquotes, and task lists format cleanly off the cursor line while keeping raw Markdown one click away (`Ctrl+E`).
- **Interactive GFM Tables & Tasks**: Edit aligned Markdown tables inside embedded grids and check off `- [ ]` tasks directly.
- **Images, Animated GIFs & Built-in Editor**: Paste from clipboard (`Ctrl+V`) or upload from disk (`Ctrl+Shift+I`), stored encrypted inside your vault or in `assets/`. **Click any image** to open the in-app **Image Viewer & Editor** — zoom, pan, rotate 90°, interactively crop with rule-of-thirds guides, save directly back to your vault, and **rewind to any previous saved edit or the original image** via persistent edit history (`H`).
- **Rich Text & Image Clipboard Copy (`Ctrl+C`)**: Copy selected text, standalone images, or mixed notes (text + images) directly to the OS clipboard as real images (`CF_DIB` / `PNG` / `GIF`), formatted HTML with embedded images, and clean plain text (never leaking raw vault asset paths) — ready to paste into Word, Docs, Gmail, WhatsApp, Discord, Slack, or Paint.
- **Browser-Style Note Zoom**: Pinch on your touchpad (`Ctrl+Scroll`) or press `Ctrl++` / `Ctrl+-` / `Ctrl+0` to smoothly scale headings, body text, tables, and embedded images (`50%`–`250%`) with a quick-reset zoom badge in the toolbar.
- **Distraction-Free Reading & History**: Lock editing into clean Reading mode (`Ctrl+R`) and jump through `[[Wiki Links]]` with browser-style `Alt+Left` / `Alt+Right` history.

---

### 🕸️ A Knowledge Graph That Actually Breathes (`Ctrl+G`)

Explore how your ideas connect without staring at a frozen hairball:

- **Obsidian-Style Constellation Physics**: Powered by a Velocity-Verlet `d3-force` layout and a **Barnes-Hut quadtree** (`O(N log N)`) with 2D $1/r$ repulsion, degree-weighted hub springs, and a gentle outer halo for unlinked notes.
- **Anti-Aliased 4× Supersampled Nodes**: Smooth, crisp spheres rendered as cached Pillow sprites with retained-mode `Canvas` updates (zero full-canvas flicker), viewport culling, hover scale easing, and subtle floating motion.
- **Zero Overlapping Labels**: Screen-space occlusion culling prioritizes hovered, active, matched, and hub notes so titles stay legible at any zoom.
- **Live Controls**: Toggle **Local graph** or **Hide orphans**, tune **Repel force**, **Link distance**, and **Center pull** in real time via the **Forces** popover, or hit **Refresh** to re-space every node cleanly.

---

### 🎨 8 Curated Themes — Or Paint Your Own

<div align="center">
  <img src="assets/themes-showcase.svg" alt="Secure Notes 8 Built-in Themes: Default, Monochrome, Nord, Catppuccin, Rosé Pine, Gruvbox, Solarized, Forest" width="880" />
</div>

Switch themes instantly without losing your place, with independent **Light / Dark / System** appearance modes and adaptive vector icons & brand marks:

- **8 Built-in Themes**: *Default*, *Monochrome*, *Nord*, *Catppuccin*, *Rosé Pine*, *Gruvbox*, *Solarized*, and *Forest*.
- **Custom Color Palette Editor**: Start from 8 curated presets (*Tokyo Night*, *Dracula*, *Everforest*, *Oceanic*, *Amber Espresso*, *Sakura*, *Midnight Cobalt*, *Graphite Mint*), pick or type `#RRGGBB` colors for *Background*, *Sidebar*, *Surface*, *Accent*, *Text*, and *Code* with live preview, **auto-match** the opposite light/dark mode in one click, and save named palettes locally.

---

### 📌 Fullscreen to Sticky Note in One Shortcut

- **Sticky Note Mode (`Ctrl+Shift+S`)**: Shrinks any window — even **maximized or fullscreen** — into a compact `360×420` floating scratchpad, and restores your exact window state and panels when you exit.
- **Pin Above Windows (`Ctrl+Shift+P`)**: Keep a reference note or checklist floating over your IDE, browser, or terminal.
- **Interactive Onboarding Tour**: Launch the step-by-step comic-cloud walkthrough anytime from the footer `?` button or Settings.

---

### 🔐 Two Vault Modes. Zero Lock-In.

<table>
  <tr>
    <td width="50%" valign="top">
      <h4>Encrypted SQLCipher Vaults</h4>
      <ul>
        <li>AES-256 SQLCipher database (<code>&lt;vault&gt;.db</code>) with per-vault random salt and OpenSSL 3 PBKDF2 key derivation.</li>
        <li>Clipboard-protected password entry, read-only database merge, single-note download, and instant lock (<code>Ctrl+L</code>).</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h4>Local Folder Vaults</h4>
      <ul>
        <li>Open any existing folder of Markdown, <code>.txt</code>, <code>.ini</code>, or <code>.env</code> files directly on disk — zero migration required.</li>
        <li>Filter the sidebar tree by file extension chips, import directories, or export any subtree to <code>.zip</code>.</li>
      </ul>
    </td>
  </tr>
</table>

---

## Security & Architecture

> [!IMPORTANT]
> **Security Boundary**: Encrypted vaults are protected at rest on disk using SQLCipher + OpenSSL 3. While unlocked, active note content resides in process memory for editing and rendering. Pressing `Ctrl+L` flushes changes, closes the SQLCipher handle, clears undo/editor/media caches, and trims working-set memory on Windows.

```mermaid
flowchart LR
    U["Master Password"] --> K["OpenSSL 3 PBKDF2<br/>Per-Vault Salt"]
    K --> E["C++ pybind11<br/>secure_storage"]
    E --> DB[("SQLCipher<br/>AES-256 Vault DB")]
    L["Lock Vault (Ctrl+L)"] --> W["Save · Close Handle<br/>Wipe UI & Media Buffers"]
    W -.-> DB
```

<details>
<summary><strong>Deep dive: cryptographic details, on-disk paths &amp; network policy</strong></summary>
<br />

- **Native Extension ([`extensions/secure_storage.cpp`](extensions/secure_storage.cpp))**: Database operations go through `DbOperations`, using `sqlite3_open` (or `sqlite3_open_v2` read-only for merges) and `sqlite3_key`.
- **Vault Storage Locations**:
  - **Encrypted Vaults**:
    - Windows: `%LOCALAPPDATA%\Secure Notes\<vault>`
    - macOS: `~/Library/Application Support/Secure Notes/<vault>`
    - Linux: `${XDG_DATA_HOME:-~/.local/share}/Secure Notes/<vault>`
  - **Local Folder Vaults**: Any folder you choose (defaults to `Documents/Secure Notes`).
- **Unencrypted Exports**: `.zip` exports and single-note downloads write plain files only after explicit user confirmation / save-dialog selection.
- **Zero-Telemetry Network Policy**: Notes never touch the network. The only outbound requests are optional HTTPS checks to `api.github.com` (strictly host-validated) for new GitHub Releases, which notify you in-app when an update is ready.

</details>

---

## Download

Grab the latest **`v1.5.3`** build from [**GitHub Releases**](https://github.com/niranjan-op/Secure-Notes/releases/latest):

| Platform | Installer / Archive | Quick Start |
| :--- | :--- | :--- |
| **Windows 10 / 11 (x64)** | `SecureNotes-Setup-1.5.3-x64.exe` <br /> `NotesApp-windows-x64.zip` | Run the installer, or extract the portable `.zip` and launch `NotesApp.exe`. |
| **macOS (Apple Silicon)** | `SecureNotes-1.5.3-macos-arm64.dmg` | Open the `.dmg` and drag **Secure Notes.app** to **Applications**. |
| **Linux (x86_64 / amd64)** | `SecureNotes-1.5.3-linux-x86_64.AppImage` <br /> `SecureNotes-1.5.3-linux-amd64.deb` | Run `chmod +x SecureNotes-*.AppImage && ./SecureNotes-*.AppImage` or `sudo apt install ./SecureNotes-*-linux-amd64.deb`. |

> [!TIP]
> Secure Notes automatically checks GitHub Releases for new versions in the background (or on demand in **Settings → Check for updates**) and offers one-click update & restart on Windows.

<details>
<summary><strong>Build &amp; run from source (Windows, macOS &amp; Linux)</strong></summary>
<br />

```bash
git clone https://github.com/niranjan-op/Secure-Notes.git
cd Secure-Notes
python -m venv .venv
```

- **Windows (PowerShell)**:
  ```powershell
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  pip install wheelhouse\secure_storage-0.1-cp313-cp313-win_amd64.whl
  python main.py
  ```
- **macOS**:
  ```bash
  source .venv/bin/activate
  brew install sqlcipher openssl@3
  pip install -r requirements.txt
  python setup.py build_ext --inplace && python main.py
  ```
- **Linux (Ubuntu / Debian)**:
  ```bash
  source .venv/bin/activate
  sudo apt-get update && sudo apt-get install -y libsqlcipher-dev libssl-dev
  pip install -r requirements.txt
  python setup.py build_ext --inplace && python main.py
  ```

</details>

---

## Keyboard Shortcuts

| Shortcut | Action | Shortcut | Action |
| :--- | :--- | :--- | :--- |
| `Ctrl+N` | New note | `Ctrl+G` | Toggle Knowledge Graph |
| `Ctrl+Shift+N` | New folder | `Alt+Left` / `Right` | Navigate back / forward |
| `Ctrl+F` | Search sidebar | `Ctrl+Shift+S` | Toggle Sticky Note mode |
| `Ctrl+S` | Save now (650 ms autosave) | `Ctrl+Shift+P` | Pin window above others |
| `Ctrl+E` | Live Preview / Source | `Ctrl+Shift+I` | Insert image or GIF |
| `Ctrl+R` | Reading / Editing mode | `Ctrl+,` | Open Settings |
| `Ctrl+C` | Copy text, images, or both | `Ctrl+L` | Save & Lock vault |
| `Ctrl+V` | Paste text / image / GIF | `Pinch` / `Ctrl+Scroll` | Zoom note (`50%`–`250%`) |
| `Ctrl++` / `Ctrl+-` | Zoom note in / out | `Ctrl+0` | Reset note zoom to `100%` |

> [!NOTE]
> Inside the **Image Viewer & Editor** (click any image in a note): use `Scroll` / `Pinch` / `+` / `-` to zoom, `0` to fit, `R` / `Shift+R` to rotate 90°, `C` to crop, `Ctrl+Z` to undo, `H` to rewind previous saved edits, `Ctrl+C` to copy, and `Ctrl+S` to save back to the vault.

---

## Roadmap & Project Layout

| Area | Status | Notes |
| :--- | :---: | :--- |
| Encrypted SQLCipher + local folder vaults | ✅ Shipped | Multi-vault isolation, read-only DB merge, `.zip` export |
| Live Preview, GFM tables, images & GIFs | ✅ Shipped | Clipboard paste/copy (text + images), note zoom, embedded grids, Reading mode |
| Built-in Image Viewer, Editor & History | ✅ Shipped | Zoom, pan, rotate, interactive crop, persistent edit history & rewind |
| Constellation Knowledge Graph | ✅ Shipped | Barnes-Hut physics, anti-aliased nodes, Forces & Refresh |
| 8 built-in themes + Custom Palette Editor | ✅ Shipped | Live preview, Light/Dark auto-match, saved presets |
| Sticky Note mode & onboarding tour | ✅ Shipped | Works from fullscreen/maximized, in-app update prompt |
| Encrypted backups, find/replace & templates | 🧭 Planned | Automated snapshots, command palette, daily notes |

<details>
<summary><strong>Project structure &amp; developer commands</strong></summary>
<br />

```text
Secure-Notes/
├── main.py                      # Application entry point, window lifecycle & auto-update prompt
├── app/
│   ├── core/
│   │   ├── config.py            # Vault paths, config.ini & JSON/UI preferences
│   │   ├── vault.py             # Encrypted & local-folder Vault adapter, attachments, links & export
│   │   ├── markdown.py          # Block & inline Markdown parser / tokenizer
│   │   └── updater.py           # GitHub Releases update checker & installer runner
│   └── UI/
│       ├── styles.py            # Design tokens, 8 built-in themes & custom palette engine
│       ├── theme_customizer.py  # Custom Color Palette editor dialog & preset manager
│       ├── brand.py             # Vector line-icon renderer & adaptive brand marks
│       ├── components.py        # Dialogs, buttons, tooltips & PasswordField
│       ├── welcome_view.py      # Vault picker & deletion confirmation
│       ├── setup_view.py        # New encrypted or local-folder vault creation view
│       ├── login_view.py        # Master password unlock view
│       ├── main_view.py         # Three-pane workspace (tree, editor, backlinks, sticky mode)
│       ├── markdown_editor.py   # Live-preview controller, note zoom, rich clipboard copy & GFM tables
│       ├── image_viewer.py      # Interactive image viewer/editor (zoom, pan, rotate, crop, edit rewind)
│       ├── graph_view.py        # Force-directed Knowledge Graph (Barnes-Hut, anti-aliased sprites, Forces)
│       └── tutorial.py          # Interactive comic-cloud onboarding walkthrough
├── extensions/
│   └── secure_storage.cpp       # C++ pybind11 + SQLCipher + OpenSSL storage extension
├── packaging/                   # Inno Setup script & PyInstaller build config
├── RELEASE_NOTES.md             # Release notes published with GitHub Releases
└── tests/                       # 39 unit, GUI & encrypted storage integration tests
```

```bash
# Run full test suite
python -m unittest discover -s tests -v

# Package desktop executable
python -m PyInstaller --noconfirm --clean NotesApp.spec
```

- **Windows installer**: `powershell -ExecutionPolicy Bypass -File packaging\build_installer.ps1` (requires Inno Setup 6)
- **Automated cross-platform releases**: [`.github/workflows/release.yml`](.github/workflows/release.yml) builds Windows, macOS, and Linux artifacts on every `v*` tag.

</details>

---

<div align="center">
  <p>
    Built for people who want their notes fast, local, and truly private.<br />
    <a href="https://github.com/niranjan-op/Secure-Notes/releases/latest">Download v1.5.3</a> &middot;
    <a href="https://github.com/niranjan-op/Secure-Notes/issues">Report an Issue</a>
  </p>
</div>
