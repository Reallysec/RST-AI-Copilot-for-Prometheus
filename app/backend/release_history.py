# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Update history and the "updated from X to Y" notice.

Who writes what:

  * The host (rst-update.sh, and deploy.sh through it) writes one record per update
    into ``.updater/public/history/``: ``<id>.json`` plus ``<id>.md``, the notes of
    the release it was installing. Root-owned and mounted here READ-ONLY, so the
    gateway cannot forge an outcome.
  * This module keeps one small file in the state volume: the version that ran last
    time and when the notice was dismissed. A version change the host left no record
    of (deploy.sh without root, a tag edited by hand) is noticed at startup and listed
    as a command-line update, without an operator.

A gateway that starts with neither shows no history and no notice: nothing is made up.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import release_notes, release_store

logger = logging.getLogger("rst.release_history")

SHOWN = 3
_MAX_RECORDS = 50
_MAX_RECORD_BYTES = 16 * 1024
_KEEP_DETECTED = 10
_METHODS = {"online", "offline", "cli"}
_ID = re.compile(r"[0-9A-Za-z-]{1,64}")
# The host's clock is ours (same kernel); this covers the seconds between a start
# and the first write.
_SLACK_S = 10
_STATES = {"succeeded", "failed", "rolled_back"}
_STR = re.compile(r"[\w .:;!?%@+/,()'=<>\-\[\]]{0,500}")
_NOT_TEXT = re.compile(r"[^\w .:;!?%@+/,()'=<>\-\[\]]")


def _history_dir() -> Path:
    """What the host wrote, mounted read-only."""
    return Path(os.environ.get("RST_UPDATER_STATUS_DIR", "").strip() or "/app/update-status") / "history"


def _parse_iso(value: Any) -> float | None:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


# ── the gateway's own file ───────────────────────────────────────────────────

def _state_file() -> Path:
    # Next to settings.yml: the state volume in the shipped image.
    settings = os.environ.get("RST_SETTINGS_FILE", "").strip()
    d = Path(settings).parent if settings else Path(__file__).resolve().parent.parent / "state"
    return d / "release_history.json"


def _load() -> dict[str, Any]:
    try:
        raw = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _save(state: dict[str, Any]) -> None:
    f = _state_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    os.replace(tmp, f)


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def note_start(now: float | None = None) -> None:
    """At startup: remember the running version; if it changed, note that. The first
    start with this file missing records no change, because none is known."""
    running = release_store.APP_VERSION
    if not release_notes.is_version(running):
        return
    state = _load()
    last = state.get("last_version")
    if last == running:
        return
    if release_notes.is_version(last):
        found = [d for d in state.get("detected") or [] if isinstance(d, dict)]
        found.append({"from": last, "to": running, "at": _iso(now if now is not None else time.time())})
        state["detected"] = found[-_KEEP_DETECTED:]
    state["last_version"] = running
    try:
        _save(state)
    except OSError:
        logger.warning("release_history_write_failed", exc_info=True)


def dismiss(now: float | None = None) -> None:
    """An administrator read the notice: hide it for all of them."""
    state = _load()
    seen = _iso(now if now is not None else time.time())
    # Not only by the clock: it may have been set back since the update.
    latest = next(iter(records()), None)
    state["dismissed_at"] = max(seen, latest["started_at"]) if latest else seen
    _save(state)


# ── records ──────────────────────────────────────────────────────────────────

def _host_records() -> list[dict[str, Any]]:
    """Newest first; damaged files are skipped."""
    try:
        files = sorted((p for p in _history_dir().glob("*.json") if _ID.fullmatch(p.stem)), reverse=True)
    except OSError:
        return []
    out = []
    for p in files[:_MAX_RECORDS]:
        try:
            with p.open("rb") as f:
                rec = _record(json.loads(f.read(_MAX_RECORD_BYTES)), p.stem)
        except (OSError, ValueError):
            continue
        if rec:
            out.append(rec)
    return out


def _record(data: Any, rid: str) -> dict[str, Any] | None:
    """Root wrote it, but through a file: known fields of the expected shape only."""
    if not isinstance(data, dict) or data.get("state") not in _STATES \
            or not release_notes.is_version(data.get("version_to")):
        return None

    def text(key: str) -> str:
        v = data.get(key)
        return v if isinstance(v, str) and _STR.fullmatch(v) else ""

    frm = data.get("version_from") if release_notes.is_version(data.get("version_from")) else ""
    now_v = data.get("version_now")
    if not release_notes.is_version(now_v):
        now_v = data["version_to"] if data["state"] == "succeeded" else frm
    message = data.get("message")
    return {
        "id": rid,
        "action": "rollback" if data.get("action") == "rollback" else "install",
        "state": data["state"],
        "version_from": frm,
        "version_to": data["version_to"],
        "version_now": now_v,
        "started_at": text("started_at"),
        "finished_at": text("finished_at"),
        "operator": text("requested_by"),
        "method": data["method"] if data.get("method") in _METHODS else "cli",
        "message": _NOT_TEXT.sub(" ", message)[:500] if isinstance(message, str) else "",
    }


def _covers(rec: dict[str, Any], at: float) -> bool:
    start = _parse_iso(rec["started_at"])
    end = _parse_iso(rec["finished_at"])
    if start is None:
        return False
    return start - _SLACK_S <= at <= (end if end is not None else time.time()) + _SLACK_S


def _fold_rollbacks(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Going back after an update is that update's outcome, not another update: mark
    it "rolled back" instead of listing a second entry. A rollback that failed, or
    that undoes something with no record, stays as its own entry."""
    out: list[dict[str, Any]] = []
    undos: list[int] = []                # places in `out` of rollbacks still to be matched
    for r in recs:                       # newest first: a rollback comes before its update
        done = r["state"] == "succeeded"
        if undos and done and r["action"] == "install" \
                and r["version_to"] == out[undos[-1]]["version_from"]:
            i = undos.pop()
            undo = out[i]
            out[i] = {
                **r, "state": "rolled_back", "version_now": undo["version_now"],
                "rolled_back_by": undo["operator"], "rolled_back_at": undo["finished_at"]}
            continue
        if done and r["action"] == "rollback":
            undos.append(len(out))
        elif r["version_now"] != r["version_from"]:
            undos.clear()                # something else changed the version in between
        out.append(r)
    return out


def records() -> list[dict[str, Any]]:
    """Every known update, newest first."""
    recs = _host_records()
    for d in _load().get("detected") or []:
        if not (isinstance(d, dict) and release_notes.is_version(d.get("from"))
                and release_notes.is_version(d.get("to"))):
            continue
        at = _parse_iso(d.get("at"))
        if at is None or any(_covers(r, at) for r in recs):
            continue
        recs.append({
            "id": f"start-{int(at)}", "action": "install", "state": "succeeded",
            "version_from": d["from"], "version_to": d["to"], "version_now": d["to"],
            "started_at": d["at"], "finished_at": d["at"], "operator": "", "method": "cli",
            "message": "",
        })
    recs.sort(key=lambda r: r["finished_at"] or r["started_at"], reverse=True)
    return _fold_rollbacks(recs)


def _notes_for(rec: dict[str, Any]) -> list[dict[str, str]]:
    """What the update brought: from the notes this gateway ships with, else from the
    copy the host kept (a failed update to a version this gateway never saw)."""
    if not rec["version_from"]:
        return []
    want = release_notes.between(release_notes.installed(), rec["version_from"], rec["version_to"])
    if any(n["version"] == rec["version_to"] for n in want):
        return want
    if _ID.fullmatch(rec["id"]):
        kept = release_notes.between(
            release_notes.read(_history_dir() / f"{rec['id']}.md"),
            rec["version_from"], rec["version_to"])
        return kept or want
    return want


def _pending() -> dict[str, Any] | None:
    """The version an administrator is about to install, with everything it brings."""
    from . import license_state as ls

    staged = release_store.staged_manifest()
    offer = ls.get_available_release()
    manifest = staged
    if offer and (not staged or release_notes.ver_key(offer["version"])
                  > release_notes.ver_key(staged["release_version"])):
        manifest = {"release_version": offer["version"], "release_notes": offer.get("release_notes")}
    if not manifest:
        return None
    target = manifest["release_version"]
    return {
        "version_from": release_store.APP_VERSION,
        "version_to": target,
        "notes": release_notes.between(
            release_notes.clean(manifest.get("release_notes")), release_store.APP_VERSION, target),
    }


def overview() -> dict[str, Any]:
    """Everything the update page shows about versions."""
    recs = records()
    shown = [{**r, "notes": _notes_for(r)} for r in recs[:SHOWN]]
    running = release_store.APP_VERSION
    recent = [n for n in release_notes.installed()
              if release_notes.ver_key(n["version"]) <= release_notes.ver_key(running)][:SHOWN]
    return {
        "running_version": running,
        "pending": _pending(),
        "history": shown,
        # Only without a history: the notes of the running and earlier versions.
        "recent": [] if shown else recent,
    }


def notice() -> dict[str, Any] | None:
    """The one-time "updated from X to Y", or None. Only successful changes count: a
    failed one may name the new version while the old one still runs."""
    latest = next((r for r in records() if r["state"] == "succeeded"), None)
    if (latest is None or latest["action"] != "install" or not latest["version_from"]
            or latest["version_now"] != latest["version_to"]
            or latest["version_to"] != release_store.APP_VERSION
            or release_notes.ver_key(latest["version_to"]) <= release_notes.ver_key(latest["version_from"])):
        return None
    seen = _parse_iso(_load().get("dismissed_at"))
    started = _parse_iso(latest["started_at"])
    if seen is not None and started is not None and started <= seen:
        return None
    return {"version_from": latest["version_from"], "version_to": latest["version_to"],
            "notes": _notes_for(latest)}
