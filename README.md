<div align="center">
  <img src="assets/notes.png" alt="Secure Notes Logo" width="88" height="88" />

  <h1>Secure Notes</h1>

  <p><strong>Your thoughts. Your machine. Your control.</strong></p>

  <p>An encrypted, local-first Markdown workspace for writing, organizing, and connecting your knowledge.</p>

  <p>
    <a href="https://github.com/niranjan-op/Secure-Notes/releases/latest">
      <img src="https://img.shields.io/badge/Download-Windows%20%7C%20macOS%20%7C%20Linux%20(v1.5.2)-4F46E5?style=for-the-badge" alt="Download Latest Release" />
    </a>
  </p>

  <p>
    <a href="#installation"><img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-18181B?style=flat-square" alt="Platform: Windows, macOS, Linux" /></a>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.13-3776AB?style=flat-square" alt="Python 3.13" /></a>
    <a href="#security-and-privacy"><img src="https://img.shields.io/badge/storage-SQLCipher%20%2B%20OpenSSL-15803D?style=flat-square" alt="Storage: SQLCipher + OpenSSL" /></a>
    <a href="https://github.com/niranjan-op/Secure-Notes/releases"><img src="https://img.shields.io/badge/release-v1.5.2-52525B?style=flat-square" alt="Release v1.5.2" /></a>
  </p>

  <p>
    <a href="#core-features">Features</a> &middot;
    <a href="#application-showcase">Showcase</a> &middot;
    <a href="#how-it-works">How It Works</a> &middot;
    <a href="#security-and-privacy">Security</a> &middot;
    <a href="#installation">Installation</a> &middot;
    <a href="#roadmap">Roadmap</a>
  </p>

  <br />

  <img src="assets/hero-preview.gif.gif" alt="Secure Notes Workspace Preview" width="900" />
</div>

---

## Core Features

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>Privacy &amp; Vault Flexibility</h3>
      <p>Store notes, attachments, and folder trees inside password-protected <strong>SQLCipher</strong> vaults, or open <strong>Obsidian-style local folder vaults</strong> on disk with file-type filtering (<code>.md</code>, <code>.txt</code>, <code>.ini</code>, <code>.env</code>). Lock anytime with <code>Ctrl+L</code>.</p>
    </td>
    <td width="33%" valign="top">
      <h3>Rich Live Preview &amp; Media</h3>
      <p>Write in hybrid Live Preview with interactive GFM tables, clickable task lists, Source and Reading modes, and embedded images or animated GIFs (paste via <code>Ctrl+V</code>, upload via <code>Ctrl+Shift+I</code>, or right-click to copy).</p>
    </td>
    <td width="33%" valign="top">
      <h3>Knowledge Graph</h3>
      <p>Visualize <code>[[Wiki Links]]</code> and Markdown links in an Obsidian-style constellation graph (<code>Ctrl+G</code>) powered by Barnes-Hut physics, anti-aliased nodes, smart label culling, live <strong>Forces</strong> tuning, <strong>Local graph</strong> / <strong>Hide orphans</strong> filters, and <strong>Refresh</strong> re-layout.</p>
    </td>
  </tr>
  <tr>
    <td width="33%" valign="top">
      <h3>Sticky Note &amp; Navigation</h3>
      <p>Shrink any window — even maximized or fullscreen — into a compact always-on-top <strong>Sticky Note</strong> (<code>Ctrl+Shift+S</code>), pin above other windows (<code>Ctrl+Shift+P</code>), and move through note history with <code>Alt+Left / Right</code>.</p>
    </td>
    <td width="33%" valign="top">
      <h3>Data Ownership</h3>
      <p>Import individual Markdown files or entire directory trees, merge external encrypted vaults read-only, download individual notes from encrypted vaults, and export any vault or folder to a standard Markdown <code>.zip</code> archive.</p>
    </td>
    <td width="33%" valign="top">
      <h3>Themes &amp; Custom Palettes</h3>
      <p>Choose from 8 built-in themes (<em>Default</em>, <em>Monochrome</em>, <em>Nord</em>, <em>Catppuccin</em>, <em>Rosé Pine</em>, <em>Gruvbox</em>, <em>Solarized</em>, <em>Forest</em>) or craft and save your own with the <strong>Custom Color Palette</strong> editor — each supporting Light, Dark, and System modes.</p>
    </td>
  </tr>
</table>

---

## Application Showcase

<div align="center">
  <img src="assets/live-preview.gif" alt="Hybrid Live-Preview Markdown and Interactive Tables" width="900" />
  <p><em>Hybrid Live-Preview Markdown, interactive GFM tables, embedded media, connected <code>[[Wiki Links]]</code>, and automatic backlinks.</em></p>
</div>

| View | Highlights |
| :--- | :--- |
| **Main Workspace** | Three-pane desktop layout with collapsible folder tree, file-type filter bar, distraction-free editor, Back/Forward history, and automatic backlinks panel. |
| **Knowledge Graph** | Smooth force-directed constellation (`Ctrl+G`) with 4× supersampled anti-aliased nodes, screen-space label occlusion culling, **Forces** sliders, **Local graph**, **Hide orphans**, and **Refresh**. |
| **Live Preview & Media** | Inline syntax hiding off the cursor line, interactive GFM tables, task checkboxes, `[[Wiki Links]]`, and inline images / animated GIFs stored encrypted or in `assets/`. |
| **Sticky Note & Tour** | Compact floating sticky mode (`Ctrl+Shift+S`), window pinning (`Ctrl+Shift+P`), an interactive onboarding walkthrough, and GitHub Releases update notifications. |
| **Themes & Palettes** | 8 curated built-in themes + a **Custom Color Palette** editor with starter presets, Light/Dark color pickers & hex inputs, auto-match opposite mode, live preview, saved palettes, and selectable fonts (`Segoe UI`, `Cascadia Mono`, `Georgia`). |
| **Vault Management** | Dedicated views for creating encrypted or local-folder vaults, unlocking with clipboard-protected password fields, merging databases, and confirming vault deletion. |

---

## How It Works

<table>
  <tr>
    <td width="33%" valign="top">
      <strong>01. Create or open a vault</strong>
      <p>Create a password-protected SQLCipher database vault or open a local folder on disk. Secure Notes initializes isolated storage and indexes your notes locally.</p>
    </td>
    <td width="33%" valign="top">
      <strong>02. Write and connect ideas</strong>
      <p>Draft notes in Markdown with embedded images/GIFs, organize nested folders, explore backlinks, and navigate relationships in the Knowledge Graph.</p>
    </td>
    <td width="33%" valign="top">
      <strong>03. Lock your vault</strong>
      <p>Press <code>Ctrl+L</code> when finished. Pending edits are saved, database handles close, and decrypted UI buffers and image caches are cleared from memory.</p>
    </td>
  </tr>
</table>

---

## Security and Privacy

Secure Notes protects encrypted vaults at rest using a compiled C++ storage extension (`secure_storage`) built with `pybind11`, **SQLCipher**, and **OpenSSL 3**:

- **SQLCipher Encrypted Storage**: For encrypted vaults, note titles, note bodies, attachments, and folder hierarchies are stored inside an encrypted SQLite database (`<vault>.db`) rather than plaintext files on disk.
- **OpenSSL Password-Derived Keys**: Database keys are derived from your master password through SQLCipher's OpenSSL-backed PBKDF2 key derivation when unlocking a vault.
- **Per-Vault Cryptographic Salts**: Each vault database uses its own random cryptographic salt generated by SQLCipher. Master passwords and derived keys are never written to disk.
- **At-Rest vs. In-Memory Boundary**: Encrypted vault data remains encrypted on disk while locked. While a vault is unlocked, active note content resides in process memory for editing and rendering.

<details>
<summary><strong>Cryptographic implementation and security boundaries</strong></summary>
<br />

- **Native Extension (`extensions/secure_storage.cpp`)**: All encrypted database reads and writes pass through `DbOperations`, which opens the vault file with `sqlite3_open` (or `sqlite3_open_v2` in read-only mode during vault merges) and applies the master password via `sqlite3_key`.
- **Vault Isolation & Path Safety**: Encrypted vaults are stored in your platform's user data directory (while local-folder vaults live in your chosen directory, defaulting to `Documents/Secure Notes`):
  - **Windows**: `%LOCALAPPDATA%\Secure Notes\<vault>`
  - **macOS**: `~/Library/Application Support/Secure Notes/<vault>`
  - **Linux**: `${XDG_DATA_HOME:-~/.local/share}/Secure Notes/<vault>`
  Vault names are validated against path-traversal sequences and reserved filenames.
- **Locking Behavior (`Ctrl+L`)**: Locking flushes unsaved changes, cancels pending UI timers, closes the SQLCipher handle, resets editor, undo, and media caches, runs Python garbage collection, and requests OS working-set trimming on Windows.
- **Operating System Scope**: Process memory while unlocked, OS pagefiles/swap, and crash dumps remain subject to operating-system memory management. Full-disk encryption (BitLocker, FileVault, or LUKS) is recommended for system-level protection.
- **Unencrypted Exports**: Exporting a vault or folder to a `.zip` archive (or downloading an individual note) produces standard, unencrypted files after an explicit confirmation or save prompt.
- **Network Scope**: Note content never leaves your device. The only network activity is checking `api.github.com` over HTTPS (with strict host validation) for application release updates on startup or when clicking **Check for updates** in Settings.

</details>

---

## Installation

Download the latest release for your operating system from [**GitHub Releases**](https://github.com/niranjan-op/Secure-Notes/releases/latest):

| Platform | Package | Instructions |
| :--- | :--- | :--- |
| **Windows 10 / 11 (x64)** | `SecureNotes-Setup-1.5.2-x64.exe` <br /> `NotesApp-windows-x64.zip` | Run the setup installer, or extract the portable `.zip` and launch `NotesApp.exe`. |
| **macOS (Apple Silicon / arm64)** | `SecureNotes-1.5.2-macos-arm64.dmg` | Open the `.dmg` disk image and drag **Secure Notes.app** to **Applications**. |
| **Linux (x86_64 / amd64)** | `SecureNotes-1.5.2-linux-x86_64.AppImage` <br /> `SecureNotes-1.5.2-linux-amd64.deb` | Make the AppImage executable (`chmod +x SecureNotes-*.AppImage`) and run it, or install the `.deb` package with `sudo apt install ./SecureNotes-*-linux-amd64.deb`. |

<details>
<summary><strong>Run from source (Windows, macOS &amp; Linux)</strong></summary>
<br />

**1. Clone the repository and create a Python 3.13 virtual environment:**

```bash
git clone https://github.com/niranjan-op/Secure-Notes.git
cd Secure-Notes
python -m venv .venv
```

**2. Install dependencies and build/install the native storage extension:**

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  pip install wheelhouse\secure_storage-0.1-cp313-cp313-win_amd64.whl
  ```

- **macOS:**
  ```bash
  source .venv/bin/activate
  brew install sqlcipher openssl@3
  pip install -r requirements.txt
  python setup.py build_ext --inplace
  ```

- **Linux (Ubuntu / Debian):**
  ```bash
  source .venv/bin/activate
  sudo apt-get update && sudo apt-get install -y libsqlcipher-dev libssl-dev
  pip install -r requirements.txt
  python setup.py build_ext --inplace
  ```

**3. Launch Secure Notes:**

```bash
python main.py
```

</details>

---

## Roadmap

- [ ] **Encrypted Backups & Recovery** — Automated encrypted vault snapshots, integrity checks, and one-click restore workflows.
- [ ] **Search & Navigation** — In-document find and replace, heading outline panel, and keyboard command palette.
- [x] **Knowledge Graph Visualization** — Interactive Obsidian-style constellation graph with live physics controls, clustering, and local graph view.
- [x] **Custom Themes & Palettes** — 8 curated themes plus a live Custom Color Palette customizer with saved presets.
- [ ] **Templates & Daily Notes** — Reusable note templates, frontmatter properties, and daily journaling shortcuts.
- [ ] **Optional User-Controlled Sync** — Encrypted snapshot synchronization across devices without mandatory cloud accounts.

---

## Technical Reference

<details>
<summary><strong>Keyboard shortcuts</strong></summary>
<br />

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+N` | Create a new note in the current folder |
| `Ctrl+Shift+N` | Create a new folder |
| `Ctrl+F` | Focus sidebar search |
| `Ctrl+G` | Toggle **Knowledge Graph** view |
| `Alt+Left` / `Alt+Right` | Navigate back / forward through note history |
| `Ctrl+V` | Paste text, images, or animated GIFs |
| `Ctrl+Shift+I` | Insert image or animated GIF from disk |
| `Ctrl+S` | Save current note immediately (autosaves after 650 ms) |
| `Ctrl+E` | Toggle between **Live Preview** and **Source** mode |
| `Ctrl+R` | Toggle **Reading** and **Editing** mode |
| `Ctrl+Shift+S` | Toggle compact **Sticky Note** mode |
| `Ctrl+Shift+P` | Toggle **Pin above other windows** |
| `Ctrl+,` | Open **Settings** |
| `Ctrl+L` | Save and **Lock** the active vault |
| `Escape` | Clear search/graph filter or close the active dialog |

</details>

<details>
<summary><strong>Architecture overview</strong></summary>
<br />

```text
Secure-Notes/
├── main.py                      # Application entry point, window lifecycle & auto-update prompt
├── app/
│   ├── core/
│   │   ├── config.py            # Vault paths, config.ini & JSON/UI preferences
│   │   ├── vault.py             # Encrypted & local-folder Vault adapter, attachments, links, merge & .zip export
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
│       ├── markdown_editor.py   # Live-preview controller, embedded media & interactive GFM tables
│       ├── graph_view.py        # Force-directed Knowledge Graph (Barnes-Hut, anti-aliased sprites, Forces)
│       └── tutorial.py          # Interactive comic-cloud onboarding walkthrough
├── extensions/
│   └── secure_storage.cpp       # C++ pybind11 + SQLCipher + OpenSSL storage extension
├── packaging/                   # Inno Setup script & installer build pipeline
└── tests/                       # Unit, GUI & encrypted storage integration test suite
```

</details>

<details>
<summary><strong>Running tests and building installers</strong></summary>
<br />

**Run the test suite:**

```bash
python -m unittest discover -s tests -v
```

**Package desktop builds with PyInstaller:**

```bash
python -m PyInstaller --noconfirm --clean NotesApp.spec
```

- **Windows installer** (requires [Inno Setup 6](https://jrsoftware.org/isinfo.php)):
  ```powershell
  powershell -ExecutionPolicy Bypass -File packaging\build_installer.ps1
  ```
- **macOS `.dmg` and Linux `.AppImage` / `.deb`**: Automated via [`.github/workflows/release.yml`](.github/workflows/release.yml) on `v*` tags.

</details>
