"""Small UI-facing adapter over the encrypted C++ vault."""
from __future__ import annotations

import base64
import binascii
from datetime import datetime
import hashlib
import os
import re
import shutil
import urllib.parse
import zipfile
from dataclasses import dataclass
from pathlib import Path

import secure_storage

from .config import get_vault_dir, is_filesystem_vault, vault_path
from .time_capsule import is_time_capsule


LINK_PATTERN = re.compile(
    r"(?<!\!)\[\[([^\]#|]+)(?:#[^\]]+)?(?:\|[^\]]+)?\]\]|(?<!\!)\[[^\]]*\]\(([^)#]+)(?:#[^)]+)?\)"
)
_UNSAFE_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_FILENAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                       *(f"LPT{i}" for i in range(1, 10))}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
BINARY_EXTENSIONS = {
    *IMAGE_EXTENSIONS,
    ".pdf", ".zip", ".tar", ".gz", ".7z", ".rar", ".bz2", ".xz",
    ".exe", ".dll", ".so", ".dylib", ".pyd", ".pyc", ".pyo", ".o", ".obj", ".lib", ".a",
    ".db", ".sqlite", ".sqlite3", ".wal", ".shm",
    ".mp3", ".mp4", ".wav", ".ogg", ".flac", ".avi", ".mov", ".mkv", ".webm",
    ".ttf", ".otf", ".woff", ".woff2", ".eot", ".ico", ".icns",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
}
_MAX_TEXT_FILE_BYTES = 10 * 1024 * 1024
ATTACHMENT_HISTORY_PREFIX = ".history/"
MAX_ATTACHMENT_HISTORY = 25
_REV_NAME_RE = re.compile(r"^(\d{4})_(\d{8}T\d{6})")


@dataclass(frozen=True)
class AttachmentRevision:
    """One saved historical snapshot of a vault image attachment."""

    revision_id: str
    index: int
    timestamp: str
    size_bytes: int


def read_text_file(path: Path) -> str | None:
    """Return text content if ``path`` is a readable text file, or ``None`` if binary/unreadable."""
    try:
        st = path.stat()
    except OSError:
        return None
    if st.st_size > _MAX_TEXT_FILE_BYTES:
        return None
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            if "\x00" in text:
                continue
            return text
        except UnicodeDecodeError:
            continue
    return None


def _normalize_asset_key(target: str) -> str:
    cleaned = urllib.parse.unquote(target.strip()).replace("\\", "/")
    while cleaned.startswith("./") or cleaned.startswith("/"):
        cleaned = cleaned[2:] if cleaned.startswith("./") else cleaned[1:]
    return cleaned.casefold()


def safe_filename(name: str) -> str:
    """Return a cross-platform file or folder name for ``name``."""
    cleaned = _UNSAFE_FILENAME.sub("-", name).strip().rstrip(". ")[:120] or "Untitled"
    if cleaned.split(".")[0].upper() in _RESERVED_FILENAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def _unique(name: str, used: set[str], suffix: str = "") -> str:
    candidate, number = f"{name}{suffix}", 2
    while candidate.casefold() in used:
        candidate = f"{name} ({number}){suffix}"
        number += 1
    used.add(candidate.casefold())
    return candidate


@dataclass(frozen=True)
class Note:
    id: int
    folder_id: int
    title: str
    content: str
    is_markdown: bool
    created_at: str
    updated_at: str
    extension: str = ".md"


@dataclass(frozen=True)
class FolderItem:
    id: int
    name: str
    parent_id: int
    created_at: str = ""
    updated_at: str = ""


_IGNORED_FS_DIRS = {".git", ".obsidian", ".trash", "assets", "__pycache__", "node_modules", ".venv", "venv"}
_MARKDOWN_EXTENSIONS = {".md", ".markdown"}


def _entry_extension(entry: Path) -> str:
    """Return the normalized lowercase extension for ``entry`` (including dotfiles like ``.env``)."""
    if entry.suffix:
        return entry.suffix.lower()
    if entry.name.startswith(".") and len(entry.name) > 1:
        return entry.name.lower()
    return ""


def _entry_title(entry: Path) -> str:
    ext = _entry_extension(entry)
    if ext in _MARKDOWN_EXTENSIONS:
        return entry.stem
    return entry.name


class DuplicateNameError(ValueError):
    """Raised when a folder name already exists under the same parent."""


class Vault:
    def __init__(self, name: str, password: str = ""):
        self.name = name
        self.is_encrypted = not is_filesystem_vault(name)
        self._attachment_cache: dict[str, bytes] | None = None
        self._attachment_paths: dict[str, str] = {}
        self._fs_folder_ids: dict[str, int] = {}
        self._fs_folder_paths: dict[int, Path] = {}
        self._fs_note_ids: dict[str, int] = {}
        self._fs_note_paths: dict[int, Path] = {}
        self._next_fid = 1
        self._next_nid = 1
        if self.is_encrypted:
            self.root_dir = vault_path(name)
            self._db = secure_storage.DbOperations(str(self.root_dir))
            if not self._db.connect(password, name):
                raise ValueError("Could not unlock vault")
        else:
            self._db = None
            self.root_dir = get_vault_dir(name)
            os.makedirs(self.root_dir / "assets", exist_ok=True)
            self._scan_filesystem()

    def close(self) -> None:
        if self._attachment_cache is not None:
            self._attachment_cache.clear()
            self._attachment_cache = None
        self._attachment_paths.clear()
        self._fs_folder_ids.clear()
        self._fs_folder_paths.clear()
        self._fs_note_ids.clear()
        self._fs_note_paths.clear()
        if self._db is not None:
            self._db.close()

    # ------------------------------------------------- filesystem mode helpers
    @staticmethod
    def _fmt_ts(ts: float) -> str:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")

    def _rel_key(self, path: Path) -> str:
        return path.resolve().relative_to(self.root_dir.resolve()).as_posix().casefold()

    def _assign_folder_id(self, folder_path: Path) -> int:
        key = self._rel_key(folder_path)
        fid = self._fs_folder_ids.get(key)
        if fid is None:
            fid = self._next_fid
            self._next_fid += 1
            self._fs_folder_ids[key] = fid
        self._fs_folder_paths[fid] = folder_path
        return fid

    def _assign_note_id(self, file_path: Path) -> int:
        key = self._rel_key(file_path)
        nid = self._fs_note_ids.get(key)
        if nid is None:
            nid = self._next_nid
            self._next_nid += 1
            self._fs_note_ids[key] = nid
        self._fs_note_paths[nid] = file_path
        return nid

    def _scan_filesystem(self) -> tuple[list[FolderItem], list[Note]]:
        root = self.root_dir.resolve()
        if not root.exists():
            os.makedirs(root / "assets", exist_ok=True)
        folders_out: list[FolderItem] = []
        notes_out: list[Note] = []
        active_fids: dict[int, Path] = {}
        active_nids: dict[int, Path] = {}

        def walk_dir(current_dir: Path, parent_id: int) -> None:
            try:
                entries = sorted(current_dir.iterdir(), key=lambda p: p.name.casefold())
            except OSError:
                return
            for entry in entries:
                if entry.is_dir():
                    if entry.name.startswith(".") or entry.name.casefold() in _IGNORED_FS_DIRS:
                        continue
                    fid = self._assign_folder_id(entry)
                    active_fids[fid] = entry
                    try:
                        st = entry.stat()
                        cts, uts = self._fmt_ts(st.st_ctime), self._fmt_ts(st.st_mtime)
                    except OSError:
                        cts = uts = ""
                    folders_out.append(FolderItem(fid, entry.name, parent_id, cts, uts))
                    walk_dir(entry, fid)
                elif entry.is_file():
                    if entry.name.casefold() in {".ds_store", "thumbs.db", "desktop.ini"}:
                        continue
                    content = read_text_file(entry)
                    if content is None:
                        continue
                    nid = self._assign_note_id(entry)
                    active_nids[nid] = entry
                    try:
                        st = entry.stat()
                        cts, uts = self._fmt_ts(st.st_ctime), self._fmt_ts(st.st_mtime)
                    except OSError:
                        cts = uts = ""
                    ext = _entry_extension(entry)
                    title = _entry_title(entry)
                    notes_out.append(Note(nid, parent_id, title, content, True, cts, uts, ext))

        walk_dir(root, 0)
        self._fs_folder_paths = active_fids
        self._fs_note_paths = active_nids
        notes_out.sort(key=lambda n: (n.updated_at, n.id), reverse=True)
        return folders_out, notes_out

    def notes(self) -> list[Note]:
        if not self.is_encrypted:
            _, notes_out = self._scan_filesystem()
            return notes_out
        return [
            Note(n.id, n.folder_id, n.title, n.content, n.is_markdown, n.created_at, n.updated_at)
            for n in self._db.get_all_notes()
            if n.is_markdown
        ]

    def _ensure_attachments_loaded(self) -> dict[str, bytes]:
        if self._attachment_cache is not None:
            return self._attachment_cache
        cache: dict[str, bytes] = {}
        paths: dict[str, str] = {}
        if not self.is_encrypted:
            assets_dir = self.root_dir / "assets"
            if assets_dir.is_dir():
                for entry in sorted(assets_dir.iterdir(), key=lambda p: p.name.casefold()):
                    if not entry.is_file() or entry.suffix.lower() not in IMAGE_EXTENSIONS:
                        continue
                    try:
                        raw = entry.read_bytes()
                    except OSError:
                        continue
                    if not raw:
                        continue
                    canonical = f"assets/{entry.name}"
                    key = _normalize_asset_key(canonical)
                    base_key = _normalize_asset_key(entry.name)
                    cache[key] = raw
                    cache.setdefault(base_key, raw)
                    paths[key] = canonical
                    paths.setdefault(base_key, canonical)
                    digest = hashlib.sha256(raw).hexdigest()[:16]
                    paths.setdefault(f"sha256:{digest}{entry.suffix.lower()}", canonical)
            self._attachment_cache = cache
            self._attachment_paths = paths
            return cache

        for rec in self._db.get_all_notes():
            if rec.is_markdown or not rec.title or not rec.content:
                continue
            canonical = rec.title.replace("\\", "/").lstrip("/")
            if canonical.startswith(ATTACHMENT_HISTORY_PREFIX):
                continue
            try:
                raw = base64.b64decode(rec.content, validate=False)
            except (binascii.Error, ValueError):
                continue
            if not raw:
                continue
            key = _normalize_asset_key(canonical)
            base_key = _normalize_asset_key(canonical.rsplit("/", 1)[-1])
            cache[key] = raw
            cache.setdefault(base_key, raw)
            paths[key] = canonical
            paths.setdefault(base_key, canonical)
            digest = hashlib.sha256(raw).hexdigest()[:16]
            ext = Path(canonical).suffix.lower()
            paths.setdefault(f"sha256:{digest}{ext}", canonical)
        self._attachment_cache = cache
        self._attachment_paths = paths
        return cache

    def attachments(self) -> dict[str, bytes]:
        """Return a mapping of canonical attachment path -> raw bytes."""
        cache = self._ensure_attachments_loaded()
        result: dict[str, bytes] = {}
        for key, canonical in self._attachment_paths.items():
            if not key.startswith("sha256:") and key == _normalize_asset_key(canonical) and key in cache:
                result[canonical] = cache[key]
        return result

    def save_attachment(self, data: bytes, extension: str = ".png", name_hint: str = "pasted-image") -> str:
        """Store an image or GIF attachment in the vault and return its Markdown path."""
        if not data:
            raise ValueError("Attachment data is empty.")
        ext = (extension if extension.startswith(".") else f".{extension}").lower()
        if ext == ".jpeg":
            ext = ".jpg"
        if ext not in IMAGE_EXTENSIONS:
            ext = ".png"
        cache = self._ensure_attachments_loaded()
        digest = hashlib.sha256(data).hexdigest()[:16]
        dedup_key = f"sha256:{digest}{ext}"
        if dedup_key in self._attachment_paths:
            return self._attachment_paths[dedup_key]

        raw_stem = Path(name_hint).stem if name_hint else "pasted-image"
        stem = safe_filename(raw_stem)[:40].strip("-_ ") or "pasted-image"
        canonical = f"assets/{stem}-{digest[:10]}{ext}"
        if self.is_encrypted:
            b64 = base64.b64encode(data).decode("ascii")
            self._db.add_note(canonical, b64, False, -1)
        else:
            assets_dir = self.root_dir / "assets"
            os.makedirs(assets_dir, exist_ok=True)
            (self.root_dir / canonical).write_bytes(data)

        norm_key = _normalize_asset_key(canonical)
        base_key = _normalize_asset_key(canonical.rsplit("/", 1)[-1])
        cache[norm_key] = data
        cache[base_key] = data
        self._attachment_paths[norm_key] = canonical
        self._attachment_paths.setdefault(base_key, canonical)
        self._attachment_paths[dedup_key] = canonical
        return canonical

    def get_attachment(self, target: str) -> bytes | None:
        """Resolve an attachment path or inline data URI to raw image/GIF bytes."""
        if not target:
            return None
        stripped = target.strip()
        if stripped.startswith("data:image/") and ";base64," in stripped:
            _, b64_part = stripped.split(";base64,", 1)
            try:
                return base64.b64decode(b64_part, validate=False)
            except (binascii.Error, ValueError):
                return None
        cache = self._ensure_attachments_loaded()
        key = _normalize_asset_key(stripped)
        if key in cache:
            return cache[key]
        base_key = _normalize_asset_key(stripped.rsplit("/", 1)[-1])
        if base_key in cache:
            return cache[base_key]
        if not self.is_encrypted:
            clean_rel = urllib.parse.unquote(stripped).replace("\\", "/").lstrip("/")
            root_resolved = self.root_dir.resolve()
            for candidate in (root_resolved / clean_rel, root_resolved / "assets" / Path(clean_rel).name):
                try:
                    resolved = candidate.resolve()
                    resolved.relative_to(root_resolved)
                    if resolved.is_file():
                        raw = resolved.read_bytes()
                        cache[key] = raw
                        return raw
                except (OSError, ValueError):
                    continue
        return None

    def _canonical_attachment_path(self, target: str) -> str | None:
        stripped = (target or "").strip()
        if not stripped or stripped.startswith("data:image/"):
            return None
        self._ensure_attachments_loaded()
        key = _normalize_asset_key(stripped)
        base_key = _normalize_asset_key(stripped.rsplit("/", 1)[-1])
        canonical = self._attachment_paths.get(key) or self._attachment_paths.get(base_key)
        if canonical:
            return canonical
        if not self.is_encrypted:
            root_resolved = self.root_dir.resolve()
            clean_rel = urllib.parse.unquote(stripped).replace("\\", "/").lstrip("/")
            for candidate in (root_resolved / clean_rel, root_resolved / "assets" / Path(clean_rel).name):
                try:
                    resolved = candidate.resolve()
                    resolved.relative_to(root_resolved)
                    if resolved.is_file():
                        return resolved.relative_to(root_resolved).as_posix()
                except (OSError, ValueError):
                    continue
        return None

    @staticmethod
    def _parse_revision_meta(filename: str, fallback_index: int) -> tuple[int, str]:
        m = _REV_NAME_RE.match(filename)
        if not m:
            return fallback_index, ""
        idx = int(m.group(1))
        raw_ts = m.group(2)
        try:
            dt = datetime.strptime(raw_ts, "%Y%m%dT%H%M%S")
            ts_label = dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            ts_label = raw_ts
        return idx, ts_label

    def _history_prefix_for(self, canonical: str) -> str:
        clean = canonical.replace("\\", "/").lstrip("/")
        return f"{ATTACHMENT_HISTORY_PREFIX}{clean}/"

    def _history_dir_for(self, canonical: str) -> Path:
        safe_name = safe_filename(Path(canonical).name) or "image"
        return self.root_dir / "assets" / ".history" / safe_name

    def _record_attachment_revision(self, canonical: str, previous_bytes: bytes) -> None:
        """Snapshot ``previous_bytes`` into persistent vault history before overwriting an attachment."""
        if not previous_bytes:
            return
        ext = Path(canonical).suffix.lower()
        if ext not in IMAGE_EXTENSIONS:
            ext = ".png"
        existing = self.attachment_history(canonical)
        next_idx = (existing[-1].index + 1) if existing else 1
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
        rev_filename = f"{next_idx:04d}_{stamp}{ext}"

        if self.is_encrypted:
            rev_title = f"{self._history_prefix_for(canonical)}{rev_filename}"
            b64 = base64.b64encode(previous_bytes).decode("ascii")
            self._db.add_note(rev_title, b64, False, -1)
            # Prune oldest intermediate revisions (always preserving index 1 = original)
            all_revs = self.attachment_history(canonical)
            if len(all_revs) > MAX_ATTACHMENT_HISTORY:
                to_drop = {r.revision_id for r in all_revs[1:len(all_revs) - MAX_ATTACHMENT_HISTORY + 1]}
                for rec in self._db.get_all_notes():
                    if not rec.is_markdown and rec.title.replace("\\", "/").lstrip("/") in to_drop:
                        self._db.delete_note(rec.id)
        else:
            hist_dir = self._history_dir_for(canonical)
            os.makedirs(hist_dir, exist_ok=True)
            (hist_dir / rev_filename).write_bytes(previous_bytes)
            all_revs = self.attachment_history(canonical)
            if len(all_revs) > MAX_ATTACHMENT_HISTORY:
                for rev in all_revs[1:len(all_revs) - MAX_ATTACHMENT_HISTORY + 1]:
                    try:
                        (hist_dir / Path(rev.revision_id).name).unlink(missing_ok=True)
                    except OSError:
                        pass

    def attachment_history(self, target: str) -> list[AttachmentRevision]:
        """Return all saved previous revisions for ``target`` ordered oldest-first (index 1 = original)."""
        canonical = self._canonical_attachment_path(target)
        if not canonical:
            return []
        revisions: list[AttachmentRevision] = []
        if self.is_encrypted:
            prefix = self._history_prefix_for(canonical)
            prefix_fold = prefix.casefold()
            for rec in self._db.get_all_notes():
                if rec.is_markdown or not rec.title or not rec.content:
                    continue
                rec_canon = rec.title.replace("\\", "/").lstrip("/")
                if not rec_canon.casefold().startswith(prefix_fold):
                    continue
                fname = rec_canon[len(prefix):]
                idx, ts_label = self._parse_revision_meta(fname, len(revisions) + 1)
                approx_bytes = (len(rec.content) * 3) // 4
                revisions.append(AttachmentRevision(
                    revision_id=rec_canon,
                    index=idx,
                    timestamp=ts_label,
                    size_bytes=approx_bytes,
                ))
        else:
            hist_dir = self._history_dir_for(canonical)
            if hist_dir.is_dir():
                for entry in sorted(hist_dir.iterdir(), key=lambda p: p.name.casefold()):
                    if not entry.is_file() or entry.suffix.lower() not in IMAGE_EXTENSIONS:
                        continue
                    idx, ts_label = self._parse_revision_meta(entry.name, len(revisions) + 1)
                    try:
                        size_bytes = entry.stat().st_size
                    except OSError:
                        size_bytes = 0
                    revisions.append(AttachmentRevision(
                        revision_id=f"{self._history_prefix_for(canonical)}{entry.name}",
                        index=idx,
                        timestamp=ts_label,
                        size_bytes=size_bytes,
                    ))
        revisions.sort(key=lambda r: (r.index, r.revision_id))
        return revisions

    def get_attachment_revision(self, target: str, revision_id: str) -> bytes | None:
        """Load the raw image bytes of one historical revision belonging to ``target``."""
        canonical = self._canonical_attachment_path(target)
        if not canonical or not revision_id:
            return None
        prefix = self._history_prefix_for(canonical)
        clean_id = revision_id.replace("\\", "/").lstrip("/")
        if not clean_id.casefold().startswith(prefix.casefold()):
            return None

        if self.is_encrypted:
            for rec in self._db.get_all_notes():
                if rec.is_markdown or not rec.title or not rec.content:
                    continue
                if rec.title.replace("\\", "/").lstrip("/").casefold() == clean_id.casefold():
                    try:
                        return base64.b64decode(rec.content, validate=False)
                    except (binascii.Error, ValueError):
                        return None
            return None

        hist_dir = self._history_dir_for(canonical).resolve()
        fname = clean_id[len(prefix):]
        try:
            candidate = (hist_dir / fname).resolve()
            candidate.relative_to(hist_dir)
            if candidate.is_file():
                return candidate.read_bytes()
        except (OSError, ValueError):
            return None
        return None

    def restore_attachment_revision(self, target: str, revision_id: str) -> bytes | None:
        """Restore a historical revision as the active attachment (snapshotting current state first)."""
        raw = self.get_attachment_revision(target, revision_id)
        if not raw:
            return None
        self.update_attachment(target, raw, extension=Path(revision_id).suffix or None, record_history=True)
        return raw

    def update_attachment(
        self,
        target: str,
        data: bytes,
        extension: str | None = None,
        *,
        record_history: bool = True,
    ) -> str:
        """Overwrite an existing vault attachment with ``data`` (snapshotting previous version first)."""
        if not data:
            raise ValueError("Attachment data is empty.")
        stripped = (target or "").strip()
        if not stripped or stripped.startswith("data:image/"):
            return self.save_attachment(data, extension or ".png", "edited-image")

        cache = self._ensure_attachments_loaded()
        key = _normalize_asset_key(stripped)
        base_key = _normalize_asset_key(stripped.rsplit("/", 1)[-1])
        canonical = self._attachment_paths.get(key) or self._attachment_paths.get(base_key)
        previous_bytes: bytes | None = None

        if self.is_encrypted:
            matched_rec = None
            for rec in self._db.get_all_notes():
                if rec.is_markdown or not rec.title:
                    continue
                rec_canon = rec.title.replace("\\", "/").lstrip("/")
                if rec_canon.startswith(ATTACHMENT_HISTORY_PREFIX):
                    continue
                rec_key = _normalize_asset_key(rec_canon)
                rec_base = _normalize_asset_key(rec_canon.rsplit("/", 1)[-1])
                if rec_key == key or rec_base == base_key or (canonical and rec_canon == canonical):
                    matched_rec = rec
                    canonical = rec_canon
                    break
            if matched_rec is None:
                return self.save_attachment(data, extension or Path(stripped).suffix or ".png", Path(stripped).stem)
            if record_history and matched_rec.content:
                try:
                    previous_bytes = base64.b64decode(matched_rec.content, validate=False)
                except (binascii.Error, ValueError):
                    previous_bytes = None
            if record_history and previous_bytes and previous_bytes != data:
                self._record_attachment_revision(canonical, previous_bytes)
            b64 = base64.b64encode(data).decode("ascii")
            self._db.update_note(matched_rec.id, canonical, b64, False, -1)
        else:
            root_resolved = self.root_dir.resolve()
            dest: Path | None = None
            candidates = []
            if canonical:
                candidates.append(root_resolved / canonical)
            clean_rel = urllib.parse.unquote(stripped).replace("\\", "/").lstrip("/")
            candidates.append(root_resolved / clean_rel)
            candidates.append(root_resolved / "assets" / Path(clean_rel).name)
            for candidate in candidates:
                try:
                    resolved = candidate.resolve()
                    resolved.relative_to(root_resolved)
                    if resolved.is_file():
                        dest = resolved
                        canonical = resolved.relative_to(root_resolved).as_posix()
                        break
                except (OSError, ValueError):
                    continue
            if dest is None:
                return self.save_attachment(data, extension or Path(stripped).suffix or ".png", Path(stripped).stem)
            if record_history:
                try:
                    previous_bytes = dest.read_bytes()
                except OSError:
                    previous_bytes = None
                if previous_bytes and previous_bytes != data and canonical:
                    self._record_attachment_revision(canonical, previous_bytes)
            dest.write_bytes(data)

        assert canonical is not None
        norm_key = _normalize_asset_key(canonical)
        c_base_key = _normalize_asset_key(canonical.rsplit("/", 1)[-1])
        cache[norm_key] = data
        cache[c_base_key] = data
        cache[key] = data
        self._attachment_paths[norm_key] = canonical
        self._attachment_paths[c_base_key] = canonical
        digest = hashlib.sha256(data).hexdigest()[:16]
        ext = (extension or Path(canonical).suffix or ".png").lower()
        self._attachment_paths[f"sha256:{digest}{ext}"] = canonical
        return canonical

    def folders(self):
        if not self.is_encrypted:
            folders_out, _ = self._scan_filesystem()
            return folders_out
        return self._db.get_all_folders()

    def create_note(self, title: str, content: str = "", folder_id: int = 0) -> int:
        """Create a note and return its id."""
        if not self.is_encrypted:
            self._scan_filesystem()
            folder_dir = self._fs_folder_paths.get(folder_id, self.root_dir)
            os.makedirs(folder_dir, exist_ok=True)
            base_stem = safe_filename(title)
            candidate = folder_dir / f"{base_stem}.md"
            n = 2
            while candidate.exists():
                candidate = folder_dir / f"{base_stem} ({n}).md"
                n += 1
            candidate.write_text(content, encoding="utf-8")
            return self._assign_note_id(candidate)
        self._db.add_note(title, content, True, folder_id)
        return max((note.note_id for note in self._db.get_all_mini_notes()), default=0)

    def save_note(self, note_id: int, title: str, content: str, folder_id: int = 0) -> None:
        if not self.is_encrypted:
            old_path = self._fs_note_paths.get(note_id)
            folder_dir = self._fs_folder_paths.get(folder_id, self.root_dir)
            os.makedirs(folder_dir, exist_ok=True)
            old_ext = _entry_extension(old_path) if old_path is not None else ".md"
            is_md = old_ext in _MARKDOWN_EXTENSIONS or not old_ext
            if is_md:
                ext_suffix = old_ext if old_ext in _MARKDOWN_EXTENSIONS else ".md"
                base_stem = safe_filename(title)
                desired = folder_dir / f"{base_stem}{ext_suffix}"
            else:
                cleaned = safe_filename(title)
                if old_path is not None and old_path.name.startswith(".") and not old_path.suffix:
                    if not cleaned.startswith("."):
                        cleaned = f".{cleaned}"
                    base_stem, ext_suffix = cleaned, ""
                else:
                    if not cleaned.lower().endswith(old_ext):
                        cleaned = f"{cleaned}{old_ext}"
                    p = Path(cleaned)
                    base_stem, ext_suffix = p.stem or cleaned, p.suffix
                desired = folder_dir / f"{base_stem}{ext_suffix}"
            if old_path is not None and old_path.exists():
                same_file = desired.resolve() == old_path.resolve()
                if not same_file and desired.exists():
                    n = 2
                    while desired.exists() and desired.resolve() != old_path.resolve():
                        desired = folder_dir / f"{base_stem} ({n}){ext_suffix}"
                        n += 1
                if same_file and old_path.name != desired.name:
                    old_path = old_path.rename(desired)
                elif not same_file:
                    old_key = self._rel_key(old_path)
                    self._fs_note_ids.pop(old_key, None)
                    desired.write_text(content, encoding="utf-8")
                    try:
                        old_path.unlink()
                    except OSError:
                        pass
                    self._fs_note_ids[self._rel_key(desired)] = note_id
                    self._fs_note_paths[note_id] = desired
                    return
            elif desired.exists():
                n = 2
                while desired.exists():
                    desired = folder_dir / f"{base_stem} ({n}){ext_suffix}"
                    n += 1
            desired.write_text(content, encoding="utf-8")
            self._fs_note_ids[self._rel_key(desired)] = note_id
            self._fs_note_paths[note_id] = desired
            return
        self._db.update_note(note_id, title, content, True, folder_id)

    def delete_note(self, note_id: int) -> None:
        if not self.is_encrypted:
            old_path = self._fs_note_paths.pop(note_id, None)
            if old_path is not None:
                self._fs_note_ids.pop(self._rel_key(old_path), None)
                try:
                    old_path.unlink(missing_ok=True)
                except OSError:
                    pass
            return
        self._db.delete_note(note_id)

    def folder_name_exists(self, name: str, parent_id: int = 0, exclude_id: int | None = None) -> bool:
        """Return True when a sibling folder already uses ``name`` (case-insensitive)."""
        wanted = name.strip().casefold()
        if not self.is_encrypted and parent_id == 0 and wanted in _IGNORED_FS_DIRS:
            return True
        return any(
            folder.parent_id == parent_id and folder.name.casefold() == wanted and folder.id != exclude_id
            for folder in self.folders()
        )

    def create_folder(self, name: str, parent_id: int = 0) -> int:
        """Create a folder and return its id.

        Raises ValueError for empty names and DuplicateNameError when a sibling
        folder already has the same name.
        """
        name = name.strip()
        if not name:
            raise ValueError("Enter a folder name.")
        if self.folder_name_exists(name, parent_id):
            raise DuplicateNameError(f"A folder named “{name}” already exists here.")
        if not self.is_encrypted:
            self._scan_filesystem()
            parent_dir = self._fs_folder_paths.get(parent_id, self.root_dir)
            new_dir = parent_dir / safe_filename(name)
            os.makedirs(new_dir, exist_ok=True)
            return self._assign_folder_id(new_dir)
        self._db.add_folder(name, parent_id)
        return max((folder.id for folder in self.folders()), default=0)

    def descendant_folder_ids(self, folder_id: int) -> list[int]:
        """Return ``folder_id`` and every nested folder id, deepest first."""
        children: dict[int, list[int]] = {}
        for folder in self.folders():
            children.setdefault(folder.parent_id, []).append(folder.id)
        ordered, stack = [], [folder_id]
        while stack:
            current = stack.pop()
            ordered.append(current)
            stack.extend(children.get(current, []))
        return list(reversed(ordered))

    def delete_folder(self, folder_id: int) -> None:
        """Delete a folder, its sub-folders and every note inside them."""
        if folder_id == 0:
            raise ValueError("The vault root cannot be deleted.")
        if not self.is_encrypted:
            self._scan_filesystem()
            target_dir = self._fs_folder_paths.get(folder_id)
            if target_dir is not None and target_dir.exists():
                root_resolved = self.root_dir.resolve()
                resolved = target_dir.resolve()
                resolved.relative_to(root_resolved)
                if resolved != root_resolved:
                    shutil.rmtree(resolved)
            self._scan_filesystem()
            return
        for current in self.descendant_folder_ids(folder_id):
            self._db.delete_folder(current)

    def export_zip(self, destination: Path, folder_id: int = 0) -> int:
        """Write notes as Markdown files in a .zip that mirrors the folder tree.

        Exported files are NOT encrypted. The archive is written to a temporary
        file first and moved into place, so a failure never leaves a partial zip.
        Returns the number of notes exported.
        """
        destination = Path(destination)
        folders = {folder.id: folder for folder in self.folders()}
        if folder_id and folder_id not in folders:
            raise ValueError("That folder no longer exists.")
        children: dict[int, list] = {}
        for folder in folders.values():
            children.setdefault(folder.parent_id if folder.parent_id in folders else 0, []).append(folder)
        notes_by_folder: dict[int, list[Note]] = {}
        for note in self.notes():
            notes_by_folder.setdefault(note.folder_id if note.folder_id in folders else 0, []).append(note)

        root_name = safe_filename(folders[folder_id].name if folder_id else self.name)
        temporary = destination.with_name(destination.name + ".partial")
        exported = 0
        try:
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                def write_folder(current: int, path: str) -> None:
                    nonlocal exported
                    used: set[str] = set()
                    archive.writestr(zipfile.ZipInfo(path + "/"), "")
                    for folder in sorted(children.get(current, []), key=lambda item: item.name.casefold()):
                        write_folder(folder.id, f"{path}/{_unique(safe_filename(folder.name), used)}")
                    for note in sorted(notes_by_folder.get(current, []), key=lambda item: item.title.casefold()):
                        ext = note.extension if note.extension in _MARKDOWN_EXTENSIONS else ""
                        if ext:
                            name = _unique(safe_filename(note.title), used, ".md")
                        else:
                            raw_title = safe_filename(note.title)
                            p = Path(raw_title)
                            stem = p.stem if p.suffix else raw_title
                            suffix = p.suffix if p.suffix else ""
                            name = _unique(stem, used, suffix)
                        archive.writestr(f"{path}/{name}", note.content.encode("utf-8"))
                        exported += 1

                write_folder(folder_id, root_name)
                for rel_path, raw_bytes in sorted(self.attachments().items()):
                    clean_rel = rel_path.replace("\\", "/").lstrip("/")
                    archive.writestr(f"{root_name}/{clean_rel}", raw_bytes)
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                temporary.unlink()
        return exported

    def export_note(self, note_id: int, destination: Path) -> Path:
        """Write a single note's content to ``destination`` on disk."""
        destination = Path(destination)
        note = next((item for item in self.notes() if item.id == note_id), None)
        if note is None:
            raise ValueError("That note no longer exists.")
        os.makedirs(destination.parent, exist_ok=True)
        temporary = destination.with_name(destination.name + ".partial")
        try:
            temporary.write_text(note.content, encoding="utf-8")
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                temporary.unlink()
        return destination

    def merge_database(self, source_path: Path, password: str) -> tuple[int, int]:
        """Merge a compatible Secure Notes SQLCipher database without modifying it.

        Folder names are reused only within the same parent.  Notes with identical
        folder, title and content are skipped, so a retry is safe after interruption.
        """
        source_path = Path(source_path)
        if source_path.suffix.lower() != ".db":
            raise ValueError("Choose a Secure Notes .db file.")

        source = secure_storage.DbOperations(str(source_path.parent))
        if not hasattr(source, "connect_readonly"):
            raise ValueError("This build of Secure Notes cannot merge vaults. Rebuild the storage extension.")
        if not source.connect_readonly(password, source_path.stem):
            raise ValueError("Could not unlock that database with this password.")
        try:
            source_folders = list(source.get_all_folders())
            source_notes = list(source.get_all_notes())
            folder_map = {0: 0}
            target_folders = self.folders()
            existing_folders = {
                (folder.parent_id, folder.name.casefold()): folder.id
                for folder in target_folders
            }
            pending = {folder.id: folder for folder in source_folders}
            while pending:
                progressed = False
                for old_id, folder in list(pending.items()):
                    if folder.parent_id not in folder_map:
                        continue
                    parent_id = folder_map[folder.parent_id]
                    key = (parent_id, folder.name.casefold())
                    if key not in existing_folders:
                        existing_folders[key] = self.create_folder(folder.name, parent_id)
                    folder_map[old_id] = existing_folders[key]
                    del pending[old_id]
                    progressed = True
                if not progressed:
                    raise ValueError("The source vault contains an invalid folder hierarchy.")

            existing_notes = {
                (note.folder_id, note.title, note.content)
                for note in self.notes()
            }
            existing_assets = {_normalize_asset_key(path) for path in self.attachments()}
            imported = skipped = 0
            for note in source_notes:
                if not note.is_markdown:
                    raw_title = (note.title or "").replace("\\", "/").lstrip("/")
                    if raw_title.startswith(ATTACHMENT_HISTORY_PREFIX):
                        continue
                    norm_title = _normalize_asset_key(note.title)
                    if norm_title and norm_title not in existing_assets and note.content:
                        if self.is_encrypted:
                            self._db.add_note(note.title, note.content, False, -1)
                        else:
                            try:
                                raw = base64.b64decode(note.content, validate=False)
                                assets_dir = self.root_dir / "assets"
                                os.makedirs(assets_dir, exist_ok=True)
                                (assets_dir / safe_filename(Path(note.title).name)).write_bytes(raw)
                            except (binascii.Error, OSError, ValueError):
                                pass
                        existing_assets.add(norm_title)
                        self._attachment_cache = None
                    continue
                key = (folder_map.get(note.folder_id, 0), note.title, note.content)
                if key in existing_notes:
                    skipped += 1
                    continue
                self.create_note(note.title, note.content, key[0])
                existing_notes.add(key)
                imported += 1
            return imported, skipped
        finally:
            source.close()

    @staticmethod
    def links(content: str) -> set[str]:
        if is_time_capsule(content):
            return set()
        if "[[" not in content and "](" not in content:
            return set()
        links = set()
        for wiki, markdown in LINK_PATTERN.findall(content):
            target = (wiki or markdown).strip()
            if not target or "://" in target:
                continue
            links.add(target.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".md").strip())
        return links

    def backlinks(self, title: str) -> list[Note]:
        wanted = title.casefold()
        return [note for note in self.notes() if wanted in {link.casefold() for link in self.links(note.content)}]
