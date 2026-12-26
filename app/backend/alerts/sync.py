# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alertmanager poll loop: mirror the active alerts into `rst_alerts` and push
every change (new, state change, resolved) to the SSE broker.

Interval: RST_ALERTS_POLL_S (default 15 s, 0 = off). Change detection is kept
in memory, so the first tick after a restart re-announces what is firing —
harmless, the page de-duplicates by fingerprint.

Without a database the loop still runs and streams; there is just no history.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

from .. import alertmanager_client as am
from .. import db
from . import broker, store

logger = logging.getLogger("rst.alerts.sync")

_task: asyncio.Task | None = None
_seen: dict[str, str] = {}  # fingerprint -> state last published
_status: dict[str, Any] = {"last_ok": None, "last_error": None, "active": 0}


def interval() -> float:
    try:
        return max(0.0, float(os.environ.get("RST_ALERTS_POLL_S", "15")))
    except ValueError:
        return 15.0


async def tick() -> dict[str, Any]:
    """One poll. Returns {"active", "changed", "resolved"} counts."""
    current = [store.normalize(a) for a in await am.alerts()]
    resolved: list[str] = []
    if db.enabled():
        resolved = await asyncio.to_thread(store.sync, current)
    changed = [a for a in current if _seen.get(a["fingerprint"]) != a["state"]]
    gone = set(_seen) - {a["fingerprint"] for a in current}
    for a in changed:
        broker.publish(a)
    for fp in gone | set(resolved):
        broker.publish({"alert_id": fp, "fingerprint": fp, "state": "resolved"})
    _seen.clear()
    _seen.update({a["fingerprint"]: a["state"] for a in current})
    _status.update(last_ok=time.time(), last_error=None, active=len(current))
    return {"active": len(current), "changed": len(changed), "resolved": len(gone | set(resolved))}


async def _loop() -> None:
    while True:
        try:
            await tick()
        except Exception as e:  # noqa: BLE001 — keep polling through outages
            _status["last_error"] = str(e)[:300]
            logger.warning("alerts_sync_failed", extra={"error": str(e)[:300]})
        await asyncio.sleep(interval())


def start() -> None:
    global _task
    if interval() <= 0 or not am.config().url or (_task and not _task.done()):
        return
    _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task:
        _task.cancel()
        try:
            await _task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        _task = None


def status() -> dict[str, Any]:
    return {**_status, "interval_s": interval(), "running": bool(_task and not _task.done()),
            "configured": bool(am.config().url), "history": db.enabled()}
