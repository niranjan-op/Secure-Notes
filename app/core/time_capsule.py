"""Self-contained Time Capsule sealing, countdown, and unsealing for Secure Notes.

A Time Capsule wraps a note's Markdown content in an authenticated encrypted
envelope stored directly inside the note body.  Because no database schema
changes are required, sealed capsules work identically in encrypted SQLCipher
vaults, local-folder vaults, ``.zip`` exports, and vault merges — while keeping
the sealed text unreadable on disk and hidden from search/backlinks until the
chosen unlock date arrives.
"""

from __future__ import annotations

import base64
import binascii
import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import hmac
import secrets

CAPSULE_HEADER = "<!-- SECURE_NOTES_TIME_CAPSULE_V1"
CAPSULE_FOOTER = "-->"
_KDF_DOMAIN = b"SecureNotes-TimeCapsule-v1"
_PBKDF2_ITERS = 60_000

CAPSULE_PROMPTS: tuple[tuple[str, str, str], ...] = (
    (
        "Letter to Future Me",
        "A personal letter capturing who you are today and what you hope to remember.",
        (
            "# Dear Future Me\n\n"
            "Right now, life feels like...\n\n"
            "## What I'm proud of today\n"
            "- \n\n"
            "## What I hope you never forget\n"
            "- \n\n"
            "## One question for you when this opens\n"
            "> Did we end up doing the thing we were nervous about?\n"
        ),
    ),
    (
        "Predictions & Goals",
        "Make bold predictions and lock in goals to score yourself later.",
        (
            "# Predictions & Goals\n\n"
            "## Predictions for when this capsule opens\n"
            "1. \n"
            "2. \n"
            "3. \n\n"
            "## Commitments I'm making right now\n"
            "- [ ] \n"
            "- [ ] \n"
            "- [ ] \n"
        ),
    ),
    (
        "Gratitude Snapshot",
        "Freeze a moment of gratitude, favorite memories, and the people who matter.",
        (
            "# Gratitude Snapshot\n\n"
            "## Three things I'm grateful for today\n"
            "1. \n"
            "2. \n"
            "3. \n\n"
            "## A moment from this week worth keeping\n\n"
        ),
    ),
    (
        "Blank Capsule",
        "Start with a blank page and write whatever you want to seal away.",
        "",
    ),
)


class CapsuleLockedError(PermissionError):
    """Raised when attempting to unseal a capsule before its unlock timestamp without force=True."""


@dataclass(frozen=True)
class TimeCapsuleMetadata:
    """Parsed header and ciphertext fields of a sealed Time Capsule note."""

    sealed_at: datetime
    unlock_at: datetime
    hint: str
    prompt_name: str
    salt: bytes
    nonce: bytes
    mac: bytes
    payload_b64: str

    def is_ready(self, now: datetime | None = None) -> bool:
        current = now or datetime.now()
        return current >= self.unlock_at


def _derive_keys(salt: bytes, sealed_iso: str, unlock_iso: str) -> tuple[bytes, bytes]:
    material = _KDF_DOMAIN + b"|" + sealed_iso.encode("utf-8") + b"|" + unlock_iso.encode("utf-8")
    derived = hashlib.pbkdf2_hmac("sha256", material, salt, _PBKDF2_ITERS, dklen=64)
    return derived[:32], derived[32:]


def _ctr_xor(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    """Apply a SHA-256-CTR keystream XOR over ``data``."""
    out = bytearray(len(data))
    block_count = (len(data) + 31) // 32
    for counter in range(block_count):
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(8, "big")).digest()
        start = counter * 32
        chunk = data[start:start + 32]
        for idx, b in enumerate(chunk):
            out[start + idx] = b ^ block[idx]
    return bytes(out)


def _compute_mac(
    mac_key: bytes,
    sealed_iso: str,
    unlock_iso: str,
    hint: str,
    prompt_name: str,
    nonce: bytes,
    ciphertext: bytes,
) -> bytes:
    auth_blob = (
        sealed_iso.encode("utf-8")
        + b"\x00"
        + unlock_iso.encode("utf-8")
        + b"\x00"
        + hint.encode("utf-8")
        + b"\x00"
        + prompt_name.encode("utf-8")
        + b"\x00"
        + nonce
        + ciphertext
    )
    return hmac.new(mac_key, auth_blob, hashlib.sha256).digest()


def _clean_header_value(text: str) -> str:
    return " ".join((text or "").replace("\r", " ").replace("\n", " ").split())[:180]


def is_time_capsule(content: str) -> bool:
    """Fast check for whether ``content`` is a sealed Secure Notes Time Capsule."""
    return bool(content) and content.lstrip().startswith(CAPSULE_HEADER)


def seal_capsule(
    plaintext: str,
    unlock_at: datetime,
    *,
    hint: str = "",
    prompt_name: str = "",
    sealed_at: datetime | None = None,
) -> str:
    """Encrypt and seal ``plaintext`` into a self-contained Time Capsule envelope."""
    now = (sealed_at or datetime.now()).replace(microsecond=0)
    target = unlock_at.replace(microsecond=0)
    if target <= now:
        raise ValueError("Choose a future unlock date and time.")

    clean_hint = _clean_header_value(hint)
    clean_prompt = _clean_header_value(prompt_name)
    sealed_iso = now.isoformat(timespec="seconds")
    unlock_iso = target.isoformat(timespec="seconds")

    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(salt, sealed_iso, unlock_iso)

    clean_plain = plaintext.replace("\r\n", "\n").replace("\r", "\n")
    ciphertext = _ctr_xor(clean_plain.encode("utf-8"), enc_key, nonce)
    mac = _compute_mac(mac_key, sealed_iso, unlock_iso, clean_hint, clean_prompt, nonce, ciphertext)
    payload_b64 = base64.b64encode(ciphertext).decode("ascii")

    lines = [
        CAPSULE_HEADER,
        f"sealed_at: {sealed_iso}",
        f"unlock_at: {unlock_iso}",
        f"hint: {clean_hint}",
        f"prompt: {clean_prompt}",
        f"salt: {salt.hex()}",
        f"nonce: {nonce.hex()}",
        f"mac: {mac.hex()}",
        f"payload: {payload_b64}",
        CAPSULE_FOOTER,
    ]
    return "\n".join(lines) + "\n"


def parse_capsule(content: str) -> TimeCapsuleMetadata | None:
    """Parse a sealed Time Capsule envelope, or return ``None`` if not a valid capsule."""
    if not is_time_capsule(content):
        return None
    stripped = content.strip()
    lines = stripped.splitlines()
    if len(lines) < 7 or lines[0].strip() != CAPSULE_HEADER or lines[-1].strip() != CAPSULE_FOOTER:
        return None

    fields: dict[str, str] = {}
    for line in lines[1:-1]:
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fields[k.strip().lower()] = v.strip()

    try:
        sealed_at = datetime.fromisoformat(fields["sealed_at"])
        unlock_at = datetime.fromisoformat(fields["unlock_at"])
        salt = bytes.fromhex(fields["salt"])
        nonce = bytes.fromhex(fields["nonce"])
        mac = bytes.fromhex(fields["mac"])
        payload_b64 = fields["payload"]
    except (KeyError, ValueError):
        return None

    if len(salt) != 16 or len(nonce) != 16 or len(mac) != 32:
        return None

    return TimeCapsuleMetadata(
        sealed_at=sealed_at,
        unlock_at=unlock_at,
        hint=fields.get("hint", ""),
        prompt_name=fields.get("prompt", ""),
        salt=salt,
        nonce=nonce,
        mac=mac,
        payload_b64=payload_b64,
    )


def unseal_capsule(content: str, *, now: datetime | None = None, force: bool = False) -> str:
    """Verify and decrypt a sealed Time Capsule back into its original Markdown plaintext.

    Raises ``CapsuleLockedError`` if the unlock date has not arrived and ``force`` is False,
    and ``ValueError`` if the envelope is malformed or fails integrity verification.
    """
    meta = parse_capsule(content)
    if meta is None:
        raise ValueError("Not a valid Time Capsule.")
    current = now or datetime.now()
    if not force and current < meta.unlock_at:
        raise CapsuleLockedError("This Time Capsule is still locked until its unlock date.")

    try:
        ciphertext = base64.b64decode(meta.payload_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Time Capsule payload is corrupted.") from exc

    sealed_iso = meta.sealed_at.isoformat(timespec="seconds")
    unlock_iso = meta.unlock_at.isoformat(timespec="seconds")
    enc_key, mac_key = _derive_keys(meta.salt, sealed_iso, unlock_iso)
    expected_mac = _compute_mac(mac_key, sealed_iso, unlock_iso, meta.hint, meta.prompt_name, meta.nonce, ciphertext)
    if not hmac.compare_digest(meta.mac, expected_mac):
        raise ValueError("Time Capsule integrity check failed.")

    try:
        return _ctr_xor(ciphertext, enc_key, meta.nonce).decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise ValueError("Time Capsule contents could not be decoded.") from exc


def add_months(dt: datetime, months: int) -> datetime:
    """Return ``dt`` shifted forward by ``months`` calendar months (clamping end-of-month days)."""
    total_months = (dt.year * 12 + (dt.month - 1)) + months
    year, zero_month = divmod(total_months, 12)
    month = zero_month + 1
    last_day = calendar.monthrange(year, month)[1]
    return dt.replace(year=year, month=month, day=min(dt.day, last_day))


def preset_unlock_dates(now: datetime | None = None) -> list[tuple[str, datetime]]:
    """Return quick-pick ``(label, unlock_datetime)`` presets for the Seal dialog."""
    base = (now or datetime.now()).replace(second=0, microsecond=0)
    new_year = datetime(base.year + 1, 1, 1, 9, 0, 0)
    return [
        ("1 Week", base + timedelta(days=7)),
        ("1 Month", add_months(base, 1)),
        ("6 Months", add_months(base, 6)),
        ("1 Year", add_months(base, 12)),
        ("New Year", new_year),
    ]


def format_countdown(unlock_at: datetime, now: datetime | None = None) -> tuple[str, bool]:
    """Return ``(human_countdown, is_ready)`` for ``unlock_at``."""
    current = now or datetime.now()
    remaining = int((unlock_at - current).total_seconds())
    if remaining <= 0:
        return "Ready to open!", True
    days, rem = divmod(remaining, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    if days > 0:
        return f"{days}d  {hours:02d}h  {minutes:02d}m  {seconds:02d}s", False
    if hours > 0:
        return f"{hours}h  {minutes:02d}m  {seconds:02d}s", False
    return f"{minutes}m  {seconds:02d}s", False


def short_capsule_badge(unlock_at: datetime, now: datetime | None = None) -> str:
    """Compact sidebar badge such as ``'Ready!'``, ``'182d'``, ``'4h'``, or ``'12m'``."""
    current = now or datetime.now()
    remaining = int((unlock_at - current).total_seconds())
    if remaining <= 0:
        return "Ready!"
    if remaining >= 86400:
        days = (remaining + 86399) // 86400
        return f"{days}d"
    if remaining >= 3600:
        return f"{(remaining + 3599) // 3600}h"
    return f"{max(1, (remaining + 59) // 60)}m"


def capsule_progress(sealed_at: datetime, unlock_at: datetime, now: datetime | None = None) -> float:
    """Return elapsed progress in ``[0.0, 1.0]`` from ``sealed_at`` to ``unlock_at``."""
    current = now or datetime.now()
    total = (unlock_at - sealed_at).total_seconds()
    if total <= 0:
        return 1.0
    elapsed = (current - sealed_at).total_seconds()
    return max(0.0, min(1.0, elapsed / total))
