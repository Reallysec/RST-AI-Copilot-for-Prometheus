# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Release notes: one file (docs/RELEASE-NOTES.md), read the same way everywhere.

The signed update manifest, the delivery bundle, the GitHub Release body and the
console all show the text of that file. Each version is a ``## 1.3.0 — 2026-12-24``
section: English first, Chinese after a ``<!-- zh -->`` line. ``parse`` turns it
into the manifest's ``release_notes`` shape::

    [{"version", "published_at", "notes_zh", "notes_en"}]   # newest first

Standard library only: scripts/release_notes.py imports this at release time.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

ZH_MARK = "<!-- zh -->"
# A release note is a few KB; the whole file is about 100 KB.
MAX_FILE_BYTES = 512 * 1024
_MAX_TEXT = 20_000
_MAX_ENTRIES = 200
_VERSION = re.compile(r"[0-9]+(\.[0-9]+)*")
_HEAD = re.compile(r"^## ([0-9]+(?:\.[0-9]+)*)\b(.*)$", re.M)
_STOP = re.compile(r"^(---\s*$|## )", re.M)
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def ver_key(version: str) -> tuple[int, ...]:
    """1.2.10 > 1.2.9; anything that is not a dotted number sorts lowest."""
    return tuple(int(p) for p in version.split(".")) if is_version(version) else ()


def is_version(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= 40 and _VERSION.fullmatch(value) is not None


def parse(text: str) -> list[dict[str, str]]:
    """Every version section of RELEASE-NOTES.md, newest first. A version with no
    date yet ("unreleased") gets an empty published_at."""
    text = text.replace("\r\n", "\n")
    out: list[dict[str, str]] = []
    for m in _HEAD.finditer(text):
        rest = text[m.end():]
        stop = _STOP.search(rest)
        en, _, zh = (rest[: stop.start()] if stop else rest).partition(ZH_MARK)
        date = _DATE.search(m.group(2))
        out.append({
            "version": m.group(1),
            "published_at": f"{date.group(1)}T00:00:00Z" if date else "",
            "notes_zh": zh.strip(),
            "notes_en": en.strip(),
        })
    return sorted(out, key=lambda n: ver_key(n["version"]), reverse=True)


def clean(raw: Any) -> list[dict[str, str]]:
    """The manifest's ``release_notes`` as far as it has the expected shape. The
    signature vouches for the origin, not for the format, and older releases have
    no such field."""
    out: list[dict[str, str]] = []
    for item in (raw if isinstance(raw, list) else [])[:_MAX_ENTRIES]:
        if not isinstance(item, dict) or not is_version(item.get("version")):
            continue
        note = {"version": item["version"]}
        for k in ("published_at", "notes_zh", "notes_en"):
            v = item.get(k)
            note[k] = v[:_MAX_TEXT] if isinstance(v, str) else ""
        out.append(note)
    return sorted(out, key=lambda n: ver_key(n["version"]), reverse=True)


def between(notes: list[dict[str, str]], after: str, up_to: str) -> list[dict[str, str]]:
    """Versions newer than ``after`` up to and including ``up_to``."""
    lo, hi = ver_key(after), ver_key(up_to)
    return [n for n in notes if lo < ver_key(n["version"]) <= hi]


def read(path: Path) -> list[dict[str, str]]:
    try:
        with path.open("rb") as f:
            return parse(f.read(MAX_FILE_BYTES).decode("utf-8", errors="replace"))
    except OSError:
        return []


def _installed_file() -> Path:
    raw = os.environ.get("RST_RELEASE_NOTES_FILE", "").strip()
    if raw:
        return Path(raw)
    root = Path(__file__).resolve().parent.parent   # /app in the image, app/ in a checkout
    shipped = root / "RELEASE-NOTES.md"
    return shipped if shipped.is_file() else root.parent / "docs" / "RELEASE-NOTES.md"


def installed() -> list[dict[str, str]]:
    """The notes shipped with this gateway: available without a network."""
    return read(_installed_file())
