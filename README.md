<div align="center">
  <img src="assets/notes.png" alt="Secure Notes Logo" width="88" height="88" />

  <h1>Secure Notes</h1>

  <p>
    <strong>Offline Markdown notes with optional SQLCipher encryption and a 3D knowledge graph. Built as a native desktop app.</strong>
  </p>

  <p>
    <a href="https://github.com/niranjan-op/Secure-Notes/releases/latest">
      <img src="https://img.shields.io/badge/v1.5.4-Download%20Latest-4F46E5?style=for-the-badge" alt="Download v1.5.4" />
    </a>
  </p>

  <p>
    <a href="https://github.com/niranjan-op/Secure-Notes/actions/workflows/release.yml"><img src="https://img.shields.io/github/actions/workflow/status/niranjan-op/Secure-Notes/release.yml?style=flat-square&label=release%20build" alt="Release Build" /></a>
    <a href="#download"><img src="https://img.shields.io/badge/platform-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-18181B?style=flat-square" alt="Windows, macOS, Linux" /></a>
    <a href="#security--architecture"><img src="https://img.shields.io/badge/crypto-SQLCipher%20%2B%20OpenSSL%203-15803D?style=flat-square" alt="SQLCipher + OpenSSL 3" /></a>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.13-3776AB?style=flat-square" alt="Python 3.13" /></a>
  </p>

  <p>
    <a href="#highlights">Highlights</a> &middot;
    <a href="#3d-knowledge-graph">3D Graph</a> &middot;
    <a href="#editor--media">Editor</a> &middot;
    <a href="#themes">Themes</a> &middot;
    <a href="#security--architecture">Security</a> &middot;
    <a href="#download">Download</a> &middot;
    <a href="#keyboard-shortcuts">Shortcuts</a>
  </p>

  <br />

  <img src="assets/hero-preview.gif.gif" alt="Secure Notes Desktop Workspace" width="900" />
</div>

---

## Why Secure Notes?

Most note apps either keep your writing on someone else's server, wrap a heavy browser engine, or store private notes in plain text on disk.

Secure Notes runs natively in Python with a C++ `SQLCipher` + `OpenSSL 3` storage extension. Keep sensitive vaults in a **password-encrypted AES-256 database**, or open a **plain folder on disk** (like Obsidian) for `.md`, `.txt`, `.ini`, and `.env` files. No accounts, no sync lock-in.

| Feature | Secure Notes | Cloud Note Apps | Plain Folder Editors |
| :--- | :---: | :---: | :---: |
| **SQLCipher AES-256 encryption at rest** | Yes | Server-managed | No |
| **Open local folders (`.md`, `.txt`, `.ini`, `.env`)** | Yes | No | Yes |
| **Offline by default, no account** | Yes | No | Yes |
| **2D & 3D Knowledge Graph with Hierarchy** | Yes | Rare | Plugin |
| **Built-in Image Editor with Edit History** | Yes | No | No |
| **Portable multi-vault `.snbak` backups** | Yes | No | Manual |
| **Native desktop runtime (no Electron)** | Yes | No | Rarely |

---

## Highlights

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>3D Knowledge Graph &amp; Hierarchy</strong><br />
      Explore linked notes in 2D or top-down 3D with shaded spheres, depth fog, Hub/Bridge/Leaf tiers, topic clustering, fullscreen view (<code>F11</code>), and chronological Timelapse replay.
    </td>
    <td width="50%" valign="top">
      <strong>Live Markdown &amp; Built-in Image Editor</strong><br />
      Write with live preview, GFM tables, note zoom (<code>50%</code> to <code>250%</code>), and rich text+image clipboard copy. Click any image to crop, rotate, zoom, or rewind saved edit history.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Time Capsule Notes</strong><br />
      Write a note to your future self and seal it until a chosen date (<code>Ctrl+Shift+T</code>). Sealed notes stay encrypted and hidden from search, backlinks, and the graph until unlock day.
    </td>
    <td width="50%" valign="top">
      <strong>Portable Backups &amp; Fast Vault Switching</strong><br />
      Export all encrypted vaults, folders, attachments, and settings into one <code>.snbak</code> file to move cleanly to a new PC. Switch or rename vaults right from the sidebar header.
    </td>
  </tr>
</table>

---

## 3D Knowledge Graph

<div align="center">
  <img src="assets/graph-3d-preview.png" alt="Secure Notes 3D Knowledge Graph with Node Hierarchy" width="880" />
</div>

Press `Ctrl+G` to open the Knowledge Graph, then toggle **3D** or press `F11` for fullscreen:

- **Top-Down 3D with Depth Cues**: Lit 3D spheres with soft offset shadows, atmospheric depth fog, and back-to-front Z-sorting make dense vaults readable at a glance.
- **Node Hierarchy, Folders, and Topics**: Switch coloring from **Forces** or the bottom-left legend:
  - **Hierarchy**: Separates **Hubs** (index and high-link notes), **Bridges**, **Leaves**, and **Orphans**, with optional 3D vertical tier layering.
  - **Folder**: Colors notes by top-level folder so the graph mirrors your sidebar tree.
  - **Topics**: Splits a single connected vault into dense topic sub-clusters automatically.
- **Effortless 3D Controls**: Drag to orbit with smooth flick inertia, `Shift+Scroll` to rotate, `Alt+Scroll` to tilt, plain `Scroll` or pinch to zoom, use the bottom-right **Rotate** / **Tilt** scrubbers (drag or hover-scroll), or toggle **Spin** (`Space`) for calm hands-free orbiting.
- **Timelapse & Filters**: Replay your vault's growth chronologically with **Timelapse**, focus on a note's **Local graph**, hide orphans, or live-tune **Repel**, **Link distance**, and **Center pull**.

---

## Editor & Media

<div align="center">
  <img src="assets/live-preview.gif" alt="Live Preview Markdown, Tables, and Wiki Links" width="880" />
</div>

- **Live Preview & GFM Tables**: Headings, **bold**, *italic*, `==highlights==`, inline `code`, quotes, tables, and `- [ ]` checkboxes render off the active line. Press `Ctrl+E` for raw Markdown or `Ctrl+R` for Reading mode.
- **Built-in Image Viewer & Edit History**: Paste (`Ctrl+V`) or insert (`Ctrl+Shift+I`) images and animated GIFs. Click any image in Editing or Reading mode to zoom, pan, rotate 90°, crop, copy, export, or save back to the vault. Every saved edit keeps a vault snapshot (`H`) so you can rewind to earlier edits or the original image.
- **Copy Text & Images (`Ctrl+C`)**: Writes real images (`CF_DIB`, `PNG`, `GIF`), HTML with embedded media, and clean plain text without internal `assets/` paths. Pastes directly into Word, Google Docs, Gmail, WhatsApp, Discord, Slack, and Paint.
- **Note Zoom & Navigation**: Pinch on a touchpad (`Ctrl+Scroll`) or press `Ctrl++`, `Ctrl+-`, and `Ctrl+0` to scale notes between `50%` and `250%`. Jump between `[[Wiki Links]]` with the Back / Forward buttons or `Alt+Left` / `Alt+Right`.
- **Time Capsule (`Ctrl+Shift+T`)**: Lock a note until a chosen date with an optional teaser hint and countdown overlay.

---

## Themes

<div align="center">
  <img src="assets/themes-showcase.svg" alt="Secure Notes 8 Built-in Themes: Default, Monochrome, Nord, Catppuccin, Rose Pine, Gruvbox, Solarized, Forest" width="880" />
</div>

Switch **Light**, **Dark**, or **System** appearance independently of your color palette:

- **8 Built-in Themes**: Default, Monochrome, Nord, Catppuccin, Rosé Pine, Gruvbox, Solarized, and Forest.
- **Custom Palette Editor**: Start from 8 presets (Tokyo Night, Dracula, Everforest, Oceanic, Amber Espresso, Sakura, Midnight Cobalt, Graphite Mint), adjust hex values with live preview, auto-generate the opposite light/dark pair, and save named palettes locally.

---

## Vaults, Backups & Window Controls

- **Encrypted SQLCipher Vaults**: AES-256 `.db` storage with per-vault salt, OpenSSL 3 PBKDF2 key derivation, read-only vault merge, single-note download, and instant lock (`Ctrl+L`).
- **Local Folder Vaults**: Open any directory of `.md`, `.txt`, `.ini`, or `.env` files on disk, filter by file extension, and export any folder to `.zip`.
- **Portable Backup (`.snbak`)**: Export every vault, folder, attachment, and preference into one portable bundle from the Welcome screen or **Settings**, and restore it cleanly on another PC without overwriting existing vaults.
- **Vault Switcher & Welcome Search**: Click the vault name at the top of the sidebar to switch or rename vaults on the fly. On the Welcome screen, scroll, search, and filter by `All`, `Vault`, or `Folder`.
- **Sticky Note (`Ctrl+Shift+S`) & Pin (`Ctrl+Shift+P`)**: Shrink any window into a `360×420` floating note (restoring your prior window state when toggled off) or pin a note above other apps.

---

## Security & Architecture

> [!IMPORTANT]
> Encrypted vaults are encrypted at rest on disk using SQLCipher + OpenSSL 3. While unlocked, active note text resides in process memory for rendering and editing. Pressing `Ctrl+L` saves pending edits, closes the SQLCipher handle, clears editor/undo/media caches, and trims working-set memory on Windows.

```mermaid
flowchart LR
    U["Master Password"] --> K["OpenSSL 3 PBKDF2<br/>Per-Vault Salt"]
    K --> E["C++ pybind11<br/>secure_storage"]
    E --> DB[("SQLCipher<br/>AES-256 Vault DB")]
    L["Lock Vault (Ctrl+L)"] --> W["Save · Close Handle<br/>Clear UI & Media Caches"]
    W -.-> DB
```

<details>
<summary><strong>Storage paths &amp; network behavior</strong></summary>
<br />

- **Native Extension ([`extensions/secure_storage.cpp`](extensions/secure_storage.cpp))**: Wraps `sqlite3_open` / `sqlite3_open_v2` (read-only for merges) and `sqlite3_key`.
- **On-Disk Locations**:
  - **Encrypted Vaults**:
    - Windows: `%LOCALAPPDATA%\Secure Notes\<vault>`
    - macOS: `~/Library/Application Support/Secure Notes/<vault>`
    - Linux: `${XDG_DATA_HOME:-~/.local/share}/Secure Notes/<vault>`
  - **Local Folder Vaults**: Any folder you pick (defaults to `Documents/Secure Notes`).
- **Exports**: `.zip` exports, `.snbak` backups, and single-note downloads write files only when you explicitly choose a destination.
- **Network**: Notes never leave your machine. The only network request is an optional HTTPS check to `api.github.com` for newer GitHub Releases.

</details>

---

## Download

Grab **`v1.5.4`** from [**GitHub Releases**](https://github.com/niranjan-op/Secure-Notes/releases/latest):

| Platform | Installer / Archive | Notes |
| :--- | :--- | :--- |
| **Windows 10 / 11 (x64)** | `SecureNotes-Setup-1.5.4-x64.exe` <br /> `NotesApp-windows-x64.zip` | Run the installer, or unzip and launch `NotesApp.exe`. |
| **macOS (Apple Silicon)** | `SecureNotes-1.5.4-macos-arm64.dmg` | Open the `.dmg` and drag **Secure Notes.app** to **Applications**. |
| **Linux (x86_64 / amd64)** | `SecureNotes-1.5.4-linux-x86_64.AppImage` <br /> `SecureNotes-1.5.4-linux-amd64.deb` | Run `chmod +x SecureNotes-*.AppImage && ./SecureNotes-*.AppImage` or `sudo apt install ./SecureNotes-*-linux-amd64.deb`. |

<details>
<summary><strong>Build &amp; run from source</strong></summary>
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

```bash
# Run tests
python -m unittest discover -s tests -v

# Package executable
python -m PyInstaller --noconfirm --clean NotesApp.spec
```

</details>

---

## Keyboard Shortcuts

| Shortcut | Action | Shortcut | Action |
| :--- | :--- | :--- | :--- |
| `Ctrl+N` | New note | `Ctrl+G` | Knowledge Graph |
| `Ctrl+Shift+N` | New folder | `F11` / `Esc` | Fullscreen graph on / off |
| `Ctrl+F` | Search sidebar | `Alt+Left` / `Right` | Back / Forward |
| `Ctrl+S` | Save now | `Ctrl+Shift+S` | Sticky Note mode |
| `Ctrl+E` | Live Preview / Source | `Ctrl+Shift+P` | Pin on top |
| `Ctrl+R` | Reading / Editing mode | `Ctrl+Shift+I` | Insert image or GIF |
| `Ctrl+C` | Copy text / images | `Ctrl+Shift+T` | Seal Time Capsule |
| `Ctrl+V` | Paste text / image / GIF | `Ctrl+,` | Settings |
| `Ctrl++` / `Ctrl+-` | Zoom note in / out | `Ctrl+0` | Reset zoom (`100%`) |
| `Ctrl+L` | Save & Lock vault | | |

- **3D Graph**: `Scroll` / `Pinch` zooms, `Drag` orbits with inertia, `Shift+Scroll` rotates, `Alt+Scroll` tilts, `Right-drag` pans, `Arrow keys` nudge view, and `Space` toggles auto-spin.
- **Image Viewer** (click any image): `Scroll` / `Pinch` / `+` / `-` zooms, `0` fits, `R` / `Shift+R` rotates 90°, `C` crops, `Ctrl+Z` undoes, `H` opens edit history, `Ctrl+C` copies, and `Ctrl+S` saves.

---

<div align="center">
  <p>
    <a href="https://github.com/niranjan-op/Secure-Notes/releases/latest">Download v1.5.4</a> &middot;
    <a href="https://github.com/niranjan-op/Secure-Notes/issues">Report an Issue</a>
  </p>
</div>
