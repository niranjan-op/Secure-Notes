"""Generate a polished local-folder demo vault in ``demo/Showcase Vault`` for README screenshots."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
VAULT_DIR = ROOT / "demo" / "Showcase Vault"
ASSETS_DIR = VAULT_DIR / "assets"


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _make_architecture_diagram(dest: Path) -> None:
    """Create a crisp dark-mode architecture diagram card for the landing screenshot."""
    w, h = 1120, 520
    img = Image.new("RGBA", (w, h), (22, 22, 26, 255))
    draw = ImageDraw.Draw(img)

    # Subtle dot grid background
    for x in range(28, w, 28):
        for y in range(28, h, 28):
            draw.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(46, 48, 60, 255))

    # Outer border frame
    draw.rounded_rectangle((16, 16, w - 16, h - 16), radius=18, outline=(56, 58, 74, 255), width=2)

    title_f = _font(26, bold=True)
    sub_f = _font(16)
    node_title_f = _font(19, bold=True)
    node_sub_f = _font(14)

    draw.text((48, 42), "Secure Notes — Local-First Encryption Pipeline", fill=(236, 238, 245, 255), font=title_f)
    draw.text((48, 78), "Zero accounts · AES-256 SQLCipher · Instant lock & memory wipe", fill=(142, 146, 164, 255), font=sub_f)

    boxes = [
        (56, 168, 276, 336, (79, 70, 229, 255), "Master Password", "User secret only\nNever stored on disk"),
        (332, 168, 552, 336, (14, 165, 233, 255), "OpenSSL 3 PBKDF2", "Per-vault random salt\nKey derivation in C++"),
        (608, 168, 828, 336, (16, 185, 129, 255), "SQLCipher Vault", "AES-256 encrypted .db\nNotes & image assets"),
        (884, 168, 1064, 336, (245, 158, 11, 255), "Zero-Knowledge", "Optional E2EE sync\nSyncthing / Cloud"),
    ]
    for idx, (x0, y0, x1, y1, accent, heading, desc) in enumerate(boxes):
        draw.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=(30, 32, 40, 255), outline=accent, width=2)
        draw.rounded_rectangle((x0 + 18, y0 + 18, x0 + 54, y0 + 24), radius=3, fill=accent)
        draw.text((x0 + 18, y0 + 42), heading, fill=(242, 244, 250, 255), font=node_title_f)
        draw.multiline_text((x0 + 18, y0 + 82), desc, fill=(160, 166, 184, 255), font=node_sub_f, spacing=6)
        if idx < len(boxes) - 1:
            ax0, ay = x1 + 6, (y0 + y1) // 2
            ax1 = boxes[idx + 1][0] - 8
            draw.line((ax0, ay, ax1, ay), fill=(112, 118, 142, 255), width=3)
            draw.polygon([(ax1, ay), (ax1 - 10, ay - 6), (ax1 - 10, ay + 6)], fill=(112, 118, 142, 255))

    # Footer pills
    pills = ["Native Python + C++", "Offline First", "Cross-Platform", "Editable History"]
    px = 56
    for label in pills:
        tw = int(draw.textlength(label, font=node_sub_f)) + 28
        draw.rounded_rectangle((px, 404, px + tw, 438), radius=17, fill=(36, 38, 50, 255), outline=(66, 70, 92, 255), width=1)
        draw.text((px + 14, 412), label, fill=(210, 214, 230, 255), font=node_sub_f)
        px += tw + 14

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, format="PNG")


def _make_landscape_photo(dest: Path) -> None:
    """Generate a vibrant sunset mountain landscape ideal for demonstrating Zoom, Rotate & Crop."""
    w, h = 1200, 750
    img = Image.new("RGBA", (w, h), (18, 22, 42, 255))
    draw = ImageDraw.Draw(img)

    # Sky gradient (deep twilight indigo -> rose -> warm amber horizon)
    stops = [
        (0.0, (19, 24, 54)),
        (0.38, (54, 44, 102)),
        (0.62, (158, 72, 112)),
        (0.80, (238, 134, 88)),
        (1.0, (252, 200, 122)),
    ]
    for y in range(h):
        t = y / max(h - 1, 1)
        for i in range(len(stops) - 1):
            t0, c0 = stops[i]
            t1, c1 = stops[i + 1]
            if t0 <= t <= t1:
                u = (t - t0) / max(t1 - t0, 1e-6)
                r = int(c0[0] + (c1[0] - c0[0]) * u)
                g = int(c0[1] + (c1[1] - c0[1]) * u)
                b = int(c0[2] + (c1[2] - c0[2]) * u)
                draw.line((0, y, w, y), fill=(r, g, b, 255))
                break

    # Stars in upper sky
    for i in range(42):
        sx = (i * 197 + 43) % (w - 40) + 20
        sy = (i * 89 + 21) % 250 + 18
        sr = 1 if i % 3 else 2
        draw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 250, 240, 210))

    # Glowing sun near golden-ratio intersection (great target for crop demos!)
    sun_x, sun_y = int(w * 0.66), int(h * 0.48)
    for r, alpha in ((145, 28), (110, 48), (82, 95)):
        halo = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(halo).ellipse((sun_x - r, sun_y - r, sun_x + r, sun_y + r), fill=(255, 214, 148, alpha))
        img = Image.alpha_composite(img, halo)
    draw = ImageDraw.Draw(img)
    draw.ellipse((sun_x - 58, sun_y - 58, sun_x + 58, sun_y + 58), fill=(255, 238, 194, 255))

    # Distant mountain range
    far_ridge = [(0, h)]
    for x in range(0, w + 40, 40):
        y = int(420 + 65 * math.sin(x / 180.0) + 32 * math.cos(x / 75.0))
        far_ridge.append((x, y))
    far_ridge.append((w, h))
    draw.polygon(far_ridge, fill=(76, 52, 96, 255))

    # Mid mountain peaks
    mid_peaks = [
        (0, h), (0, 520), (190, 390), (370, 495), (560, 365),
        (760, 485), (960, 340), (1120, 455), (w, 420), (w, h),
    ]
    draw.polygon(mid_peaks, fill=(46, 36, 72, 255))

    # Foreground dark silhouette ridge + lake reflection band
    fg_ridge = [
        (0, h), (0, 575), (240, 490), (470, 585), (720, 515), (980, 585), (w, 535), (w, h),
    ]
    draw.polygon(fg_ridge, fill=(22, 22, 42, 255))

    # Lake reflection water
    draw.rectangle((0, 610, w, h), fill=(26, 28, 52, 255))
    for k in range(9):
        ry = 624 + k * 13
        rw = max(24, 130 - k * 11)
        draw.rounded_rectangle((sun_x - rw, ry, sun_x + rw, ry + 4), radius=2, fill=(255, 206, 134, 180))

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, format="PNG")


def _make_sync_blueprint(dest: Path) -> None:
    """Create a clean multi-device sync diagram card for the highlights/sync note."""
    w, h = 980, 400
    img = Image.new("RGBA", (w, h), (20, 22, 28, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((12, 12, w - 12, h - 12), radius=16, outline=(58, 62, 78, 255), width=2)

    title_f = _font(22, bold=True)
    body_f = _font(15)
    card_f = _font(18, bold=True)
    draw.text((38, 34), "Cross-Device Sync Architecture (Zero-Knowledge)", fill=(238, 240, 248, 255), font=title_f)
    draw.text((38, 66), "Client-side encryption before any byte leaves your device", fill=(144, 148, 166, 255), font=body_f)

    nodes = [
        (46, 136, 286, 330, (99, 102, 241, 255), "Desktop App", "Windows · macOS · Linux\nSQLCipher + Local Folder\nOffline-first editor"),
        (370, 136, 610, 330, (20, 184, 166, 255), "Encrypted Sync", "Syncthing (P2P)\nDropbox / S3 (BYO)\nOptional E2EE Cloud"),
        (694, 136, 934, 330, (244, 114, 182, 255), "Android App", "Kotlin + Jetpack Compose\nSQLCipher Android\nBiometric unlock"),
    ]
    for i, (x0, y0, x1, y1, col, head, txt) in enumerate(nodes):
        draw.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=(28, 31, 40, 255), outline=col, width=2)
        draw.text((x0 + 20, y0 + 24), head, fill=(242, 244, 250, 255), font=card_f)
        draw.multiline_text((x0 + 20, y0 + 64), txt, fill=(166, 172, 190, 255), font=body_f, spacing=8)
        if i < len(nodes) - 1:
            ax0, ay = x1 + 8, (y0 + y1) // 2
            ax1 = nodes[i + 1][0] - 8
            draw.line((ax0, ay, ax1, ay), fill=(130, 136, 162, 255), width=3)
            draw.polygon([(ax1, ay), (ax1 - 9, ay - 6), (ax1 - 9, ay + 6)], fill=(130, 136, 162, 255))
            draw.polygon([(ax0, ay), (ax0 + 9, ay - 6), (ax0 + 9, ay + 6)], fill=(130, 136, 162, 255))

    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, format="PNG")


NOTES: dict[str, str] = {
    "01 - Workspace Overview.md": """# Secure Notes — Workspace Overview

Welcome to your local-first knowledge base. Everything here is ==encrypted at rest with SQLCipher==, fast to search, and connected through `[[Wiki Links]]`.

> Start from [[Secure Notes Roadmap]], inspect the [[SQLCipher Encryption]] design, or open [[03 - Image Editor Studio]] to test the built-in image editor.

## Release v1.5.3 Snapshot

| Feature | Status | Shortcut / Access |
| :--- | :---: | :--- |
| **Rich Text & Image Copy** | Done | `Ctrl+C` or toolbar Copy |
| **Browser-Style Note Zoom** | Done | `Pinch` / `Ctrl+Scroll` / `Ctrl+0` |
| **Image Viewer, Crop & Rotate** | Done | Click any image in a note |
| **Persistent Edit History** | Done | `H` inside Image Viewer |
| **Knowledge Graph Forces** | Done | `Ctrl+G` |

## Today's Checklist

- [x] Verify AES-256 [[SQLCipher Encryption]] & [[Memory Wipe on Lock]]
- [x] Capture landing screenshot for README
- [x] Test [[03 - Image Editor Studio]] crop + history rewind
- [ ] Draft architecture spec for [[Android Companion App]]
- [ ] Prototype [[Dropbox & Syncthing]] sync adapter

## Architecture Overview

![Secure Notes Encryption Pipeline](assets/vault-architecture.png)

```python
# Every note and attachment stays local & encrypted until you unlock
vault = Vault("Personal", master_password)
vault.update_attachment("assets/diagram.png", edited_bytes)  # auto-snapshots history
```

Related notes: [[02 - Markdown & Highlights Showcase]] · [[Design System & Themes]] · [[2026-12-12 Daily Note]]
""",

    "02 - Markdown & Highlights Showcase.md": """# Markdown & Live Preview Highlights

Write plain Markdown — headings, **bold**, *italic*, ~~strikethrough~~, ==key highlights==, and `inline code` render cleanly as you move off the active line.

## Why It Feels Effortless

1. **Zero mode-switching friction** — click any line to edit raw syntax, or press `Ctrl+E` for Source mode.
2. **Copy anywhere (`Ctrl+C`)** — copies real images (`PNG`/`DIB`/`GIF`), rich HTML, and clean text without exposing internal `assets/` paths.
3. **Smooth Touchpad Zoom** — pinch on your trackpad or press `Ctrl++` / `Ctrl+-` / `Ctrl+0` to scale text, tables, and images together (see [[Typography & Note Zoom]]).

## Vault Mode Comparison

| Capability | Encrypted Vault | Local Folder Vault |
| :--- | :---: | :---: |
| AES-256 at rest | Yes | Plain `.md` on disk |
| Image edit history | Encrypted `.history/` | `assets/.history/` |
| Syncthing friendly | Conflict-safe sync needed | Ready out of the box |
| Zero cloud lock-in | Yes | Yes |

![Cross-Device Sync Blueprint](assets/sync-blueprint.png)

> Tip: Press `Ctrl+Shift+S` to collapse into a floating **Sticky Note** while reading [[Markdown Live Preview]] or [[Zero-Knowledge Sync]].
""",

    "03 - Image Editor Studio.md": """# Image Editor Studio

Click the image below (in **Editing** or **Reading** mode) to open the built-in **Image Viewer & Editor**:

- **Zoom & Pan**: Scroll wheel, touchpad pinch, `+` / `-`, `0` to fit, drag to pan.
- **Rotate & Crop**: `R` / `Shift+R` to rotate 90°, `C` to open the rule-of-thirds crop overlay.
- **Rewind Anytime**: Press `H` (clock icon) to inspect or restore **Original** or any previous saved edit.

![Sunset Mountain Landscape](assets/mountain-landscape.png)

### Diagram Cropping Sample

Click the diagram below to crop out a single module and press `Ctrl+C` to copy it straight to your clipboard:

![Encryption Pipeline Diagram](assets/vault-architecture.png)

Linked from [[01 - Workspace Overview]] and [[Secure Notes Roadmap]].
""",

    "Engineering/SQLCipher Encryption.md": """# SQLCipher Encryption

All encrypted vaults use **SQLCipher AES-256** compiled natively via `pybind11` against OpenSSL 3.

- Key derivation is handled in [[PBKDF2 Key Derivation]] with a per-vault random salt.
- Attachments and edit history snapshots live inside [[Vault Storage Engine]].
- Locking (`Ctrl+L`) triggers [[Memory Wipe on Lock]].
- Future remote sync builds directly on [[Zero-Knowledge Sync]].
""",

    "Engineering/PBKDF2 Key Derivation.md": """# PBKDF2 Key Derivation

Master passwords are never written to disk or logs.

- Uses OpenSSL 3 PBKDF2-HMAC-SHA256 with a unique per-vault salt.
- Feeds directly into [[SQLCipher Encryption]] and [[Vault Storage Engine]].
""",

    "Engineering/Vault Storage Engine.md": """# Vault Storage Engine

Dual-mode storage adapter supporting both encrypted `.db` files and Obsidian-compatible folders.

- Encrypted vaults store notes, images, and `.history/` snapshots in SQLCipher ([[SQLCipher Encryption]]).
- Local folders store `.md` files and `assets/.history/` directly on disk for [[Dropbox & Syncthing]].
- See also [[PBKDF2 Key Derivation]] and [[Memory Wipe on Lock]].
""",

    "Engineering/Memory Wipe on Lock.md": """# Memory Wipe on Lock

Pressing `Ctrl+L` immediately:
1. Flushes pending autosaves.
2. Closes the SQLCipher database handle.
3. Clears editor text, undo stacks, and cached image frames.
4. Trims process working-set memory on Windows.

Part of [[SQLCipher Encryption]] and [[Vault Storage Engine]].
""",

    "Engineering/Zero-Knowledge Sync.md": """# Zero-Knowledge Sync

==Client-side encryption before upload== ensures even third-party cloud providers only ever see opaque ciphertext blobs.

- Desktop + [[Android Companion App]] share the exact same key derivation ([[PBKDF2 Key Derivation]]).
- Supports peer-to-peer [[Dropbox & Syncthing]] as well as optional managed E2EE cloud sync.
- Discussed in [[Meeting Notes - Mobile Sync]] and [[02 - Markdown & Highlights Showcase]].
""",

    "Product/Secure Notes Roadmap.md": """# Secure Notes Roadmap

Core vision: **fast, private, cross-device Markdown notes** without forcing users into a proprietary cloud.

## Shipped
- [[01 - Workspace Overview]] — v1.5.3 desktop release
- [[03 - Image Editor Studio]] — zoom, rotate, crop & persistent rewind
- [[Design System & Themes]] — 8 themes + custom palette studio

## Up Next
- [[Android Companion App]] — native Kotlin + Compose + SQLCipher
- [[Dropbox & Syncthing]] — flexible sync adapters
- [[Zero-Knowledge Sync]] — optional E2EE cloud sync
- [[Release v1.5.3 Checklist]]
""",

    "Product/Android Companion App.md": """# Android Companion App

Native mobile companion sharing full vault compatibility with the desktop app.

- Stack: **Kotlin + Jetpack Compose + SQLCipher for Android**.
- Biometric unlock backed by Android Keystore.
- Syncs via [[Dropbox & Syncthing]] or [[Zero-Knowledge Sync]].
- Tracked on [[Secure Notes Roadmap]] and [[2026-12-12 Daily Note]].
""",

    "Product/Dropbox & Syncthing.md": """# Dropbox & Syncthing

Flexible sync choices so every user picks their own threat model:

- **Syncthing**: Zero-server peer-to-peer sync ideal for Local Folder vaults.
- **Dropbox / S3 / WebDAV**: Bring-your-own-cloud with client-side encrypted blobs ([[Zero-Knowledge Sync]]).
- Pairs with [[Android Companion App]] and [[Vault Storage Engine]].
""",

    "Product/Release v1.5.3 Checklist.md": """# Release v1.5.3 Checklist

- [x] Rich clipboard copy (text, images, and mixed content)
- [x] Touchpad pinch & shortcut note zoom (`50%`–`250%`)
- [x] Built-in [[03 - Image Editor Studio]] with persistent edit history
- [x] Updated README, onboarding tour, and GitHub Release notes
- [ ] Capture fresh README screenshots from [[01 - Workspace Overview]]

See [[Secure Notes Roadmap]] and [[2026-12-12 Daily Note]].
""",

    "Research/Design System & Themes.md": """# Design System & Themes

Centralized `[light, dark]` design tokens power 8 curated themes (*Default, Monochrome, Nord, Catppuccin, Rosé Pine, Gruvbox, Solarized, Forest*) plus a live Custom Color Palette Editor.

- Supersampled vector icons adapt automatically to every palette.
- Connected to [[Typography & Note Zoom]], [[Markdown Live Preview]], and [[Barnes-Hut Graph Physics]].
""",

    "Research/Typography & Note Zoom.md": """# Typography & Note Zoom

Proportional scaling (`50%`–`250%`) keeps visual hierarchy crisp across headings, body copy, inline code, tables, and embedded images.

- Responds to Windows Precision Touchpad pinch (`Ctrl+MouseWheel`) with fractional delta smoothing.
- Part of [[Design System & Themes]] and [[02 - Markdown & Highlights Showcase]].
""",

    "Research/Barnes-Hut Graph Physics.md": """# Barnes-Hut Graph Physics

The Knowledge Graph uses a Velocity-Verlet `d3-force` simulation accelerated with a 2D Barnes-Hut quadtree (`O(N log N)`).

- Connected components receive distinct cluster colors from [[Design System & Themes]].
- Isolated notes settle cleanly in an outer halo.
- Visualized alongside [[Markdown Live Preview]].
""",

    "Research/Markdown Live Preview.md": """# Markdown Live Preview

Hybrid live-preview renderer using differential line updates and Tk `elide` tags so large documents stay responsive while typing.

- Embedded widgets (images, animated GIFs, GFM tables) are reused across keystrokes.
- Connected to [[Design System & Themes]], [[Typography & Note Zoom]], and [[02 - Markdown & Highlights Showcase]].
""",

    "Daily/2026-12-12 Daily Note.md": """# 2026-12-12 Daily Note

- Finalized [[Release v1.5.3 Checklist]] and reviewed [[01 - Workspace Overview]].
- Sketched architecture for [[Android Companion App]] and [[Dropbox & Syncthing]].
- Next focus: prepare README showcase captures and E2EE sync spec.
""",

    "Daily/Meeting Notes - Mobile Sync.md": """# Meeting Notes — Mobile Sync

Key decisions:
1. Keep encrypted vaults 100% zero-knowledge when adding cloud sync ([[Zero-Knowledge Sync]]).
2. Support Syncthing first for zero-config P2P sync, then Dropbox OAuth ([[Dropbox & Syncthing]]).
3. Avoid syncing raw monolithic SQLite `.db` files directly across cloud drives — sync encrypted per-note delta objects instead ([[Android Companion App]]).
""",

    "Quick Scratchpad.md": """# Quick Scratchpad

Unlinked scratch note — intentionally left isolated so the Knowledge Graph demonstrates the outer orphan halo cleanly.
""",

    "Reading List 2026.md": """# Reading List 2026

- *Designing Data-Intensive Applications* — Martin Kleppmann
- *Local-First Software: You Own Your Data, in spite of the Cloud* — Ink & Switch
- *Applied Cryptography* — Bruce Schneier
""",
}


def build_demo_vault() -> Path:
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    arch_path = ASSETS_DIR / "vault-architecture.png"
    land_path = ASSETS_DIR / "mountain-landscape.png"
    sync_path = ASSETS_DIR / "sync-blueprint.png"

    _make_architecture_diagram(arch_path)
    _make_landscape_photo(land_path)
    _make_sync_blueprint(sync_path)

    # Seed one historical revision for mountain-landscape.png so the History (H) rewind button
    # is immediately active and demonstrable in README screenshots.
    hist_dir = ASSETS_DIR / ".history" / land_path.name
    hist_dir.mkdir(parents=True, exist_ok=True)
    orig_rev = hist_dir / "0001_20261212T113000.png"
    if not orig_rev.exists():
        orig_rev.write_bytes(land_path.read_bytes())

    for rel_path, content in NOTES.items():
        dest = VAULT_DIR / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    return VAULT_DIR


if __name__ == "__main__":
    out = build_demo_vault()
    print(f"Created showcase vault at: {out}")
