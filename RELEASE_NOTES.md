## What's New in Secure Notes v1.5.3

### Rich Text & Image Clipboard Copy
- **Copy text, real images, or both (`Ctrl+C`)**: Selecting text, a standalone image, or mixed text + images (or clicking the new toolbar **Copy** button / right-click **Copy note**) writes native image formats (`CF_DIB`, `PNG`, and animated `GIF`), formatted `HTML` with embedded images, and clean plain text without leaking raw vault asset paths.
- Works seamlessly across external apps (Word, Google Docs, Gmail, WhatsApp, Discord, Slack, Paint, Notepad) while preserving exact Markdown + image links when pasting inside Secure Notes.
- Copying now works smoothly in **Reading mode** and on embedded tables as well.

### Browser-Style Note Zoom
- **Touchpad Pinch & Shortcut Zoom (`50%`–`250%`)**: Pinch on your touchpad (`Ctrl+Scroll`) or press `Ctrl++`, `Ctrl+-`, and `Ctrl+0` to smoothly scale the note title, headings, body text, code blocks, GFM tables, and embedded images proportionally like a web browser.
- Displays a clickable zoom percentage badge (e.g. `125%`) whenever zoomed so you can reset to `100%` in one click, and remembers your preferred zoom level across sessions.

### Built-In Image Viewer, Editor & Persistent Edit History
- **Click any image** in Editing or Reading mode to open the new interactive **Image Viewer & Editor**:
  - **Zoom & Pan** (`15%`–`800%`) with mouse wheel, touchpad pinch, fit-to-window (`0`), and click-and-drag panning.
  - **Rotate** 90° left (`Shift+R`) or right (`R`) and **interactive Crop** (`C`) with darkened vignette mask, rule-of-thirds guides, and 8 draggable corner/edge handles (supporting both static images and multi-frame animated GIFs).
  - **Undo (`Ctrl+Z`), Copy (`Ctrl+C`), Export to disk, and Save (`Ctrl+S`)** directly back to your vault from both Editing and Reading modes.
- **Persistent Edit History & Rewind (`H`)**: Every saved image edit automatically snapshots the previous version inside your vault (encrypted in SQLCipher vaults, or in `assets/.history/` for local-folder vaults), always preserving the original image so you can rewind to any previous edit or restore the original at any time.
- **Refreshed Toolbar Icons**: Added distinct **History** (clock) and **Reset** (`|◄`) icons so every control in the image editor is immediately recognizable.

### Updated Interactive Tutorial
- Updated the in-app walkthrough (footer `?` button or **Settings → View tutorial**) to highlight rich text/image copy, note zoom, and the built-in Image Editor & History rewind.
