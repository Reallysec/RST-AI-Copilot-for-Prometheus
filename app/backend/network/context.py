# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Device context for the alert streams (triage, investigation).

    from backend.network.context import device_context, device_contexts
    await device_context("core-01")   -> {instance, owner, site, role, ha_configured, ...} | None
    await device_contexts([...])      -> {instance: context}

Never raises: no database or an unknown device just means no context. Also
served at GET /api/network/devices/{instance}/context.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Iterable

from .. import db, prom_client
from ..field_masking import MODE_AIRGAPPED, LabelMasker, current_mode
from . import store

logger = logging.getLogger("rst.network.context")

_FIELDS = ("instance", "hostname", "mgmt_ip", "vendor", "model", "role", "site", "rack",
           "owner", "ha_configured", "monitored")


def _shape(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row.get(k) for k in _FIELDS}


async def device_contexts(instances: Iterable[str]) -> dict[str, dict[str, Any]]:
    if not db.enabled():
        return {}
    try:
        rows = await asyncio.to_thread(store.get_devices, list(instances))
    except Exception:  # noqa: BLE001 — context is garnish, never a failure
        logger.warning("device_context_failed", exc_info=True)
        return {}
    return {k: _shape(v) for k, v in rows.items()}


_LIVE_TTL_S = 60.0
_LIVE_RETRY_S = 15.0
_LIVE_WAIT_S = 5.0
_LIVE_WINDOW = 7 * 86400  # devices seen this week; the inventory knows the others
_LIVE_LIMIT = 20_000      # values per label
_NAME_LABELS = ("instance", "sysName", "lldpRemSysName")
_OTHER_LABELS = ("vendor", "role", "site", "model", "job")
_live: dict[str, list[str]] = {}  # label → its values when it last answered
_live_until = 0.0
_live_refresh: asyncio.Task | None = None


async def _refresh_live() -> None:
    """Ask Prometheus for each label; one that fails or is slow keeps its last values."""
    global _live_until
    start = time.time() - _LIVE_WINDOW
    tasks = {n: asyncio.create_task(prom_client.label_values(n, start=start, limit=_LIVE_LIMIT))
             for n in (*_NAME_LABELS, *_OTHER_LABELS, "__name__")}
    try:
        await asyncio.wait(tasks.values(), timeout=_LIVE_WAIT_S)
    finally:
        for t in tasks.values():
            t.cancel()
    failed = {}
    for name, t in tasks.items():
        if not t.done():
            failed[name] = "timeout"
        elif t.cancelled() or t.exception():
            failed[name] = "cancelled" if t.cancelled() else str(t.exception())[:200]
        else:
            _live[name] = [str(v) for v in t.result() or []]
    if failed:
        logger.warning("live_names_incomplete — device names only Prometheus knows may reach the model",
                       extra={"labels": sorted(failed), "error": next(iter(failed.values()))})
    if cut := [n for n in _NAME_LABELS if len(_live.get(n, ())) >= _LIVE_LIMIT]:
        logger.warning("live_names_truncated", extra={"labels": cut, "limit": _LIVE_LIMIT})
    _live_until = time.monotonic() + (_LIVE_RETRY_S if failed else _LIVE_TTL_S)


async def _live_values() -> tuple[list[str], list[str]]:
    """What Prometheus has right now: (device names, target label values that are not
    devices but may look like one, e.g. a model "S5700-28C"). Cached; one request
    refreshes it while the others wait for the same answer."""
    global _live_refresh
    if time.monotonic() >= _live_until:
        # A task of a closed loop (tests) never finishes.
        if _live_refresh is None or _live_refresh.done() or _live_refresh.get_loop() is not asyncio.get_running_loop():
            _live_refresh = asyncio.create_task(_refresh_live())
        try:
            await asyncio.shield(_live_refresh)  # a client that leaves must not cancel it for the rest
        except Exception:  # noqa: BLE001 — inventory and label names still mask
            logger.warning("live_names_failed", exc_info=True)
    names = [n for label in _NAME_LABELS for n in _live.get(label, ())
             if len(n) > 1 and any(c.isalpha() for c in n) and not n.lower().startswith("localhost")]
    # A job is sometimes named after its only device; that one stays a device name.
    other = [v for label in _OTHER_LABELS for v in _live.get(label, ())
             if label != "job" or not any(c.isdigit() for c in v)]
    return names, other


def reset_live_values() -> None:
    global _live_until, _live_refresh
    _live.clear()
    _live_until, _live_refresh = 0.0, None


async def label_masker(*, reversible: bool = False) -> LabelMasker:
    """A LabelMasker that also knows the device names in the inventory and in
    Prometheus. `reversible`: see LabelMasker. Never raises."""
    if current_mode() == MODE_AIRGAPPED:
        return LabelMasker()
    names: list[str] = []
    if db.enabled():
        try:
            names = await asyncio.to_thread(store.device_names)
        except Exception:  # noqa: BLE001 — labels are still masked without it
            logger.warning("inventory_names_failed", exc_info=True)
    live, other = await _live_values()
    return LabelMasker(inventory=[*names, *live], reversible=reversible, not_hosts=other,
                       metrics=_live.get("__name__", ()))


async def device_context(instance: str) -> dict[str, Any] | None:
    return (await device_contexts([instance])).get(instance)
