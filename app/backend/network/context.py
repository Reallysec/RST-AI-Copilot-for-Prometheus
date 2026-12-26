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
from typing import Any, Iterable

from .. import db
from ..field_masking import LabelMasker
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


async def label_masker() -> LabelMasker:
    """A LabelMasker that also knows the device names in the inventory. Never raises."""
    names: list[str] = []
    if db.enabled():
        try:
            names = await asyncio.to_thread(store.device_names)
        except Exception:  # noqa: BLE001 — labels are still masked without it
            logger.warning("inventory_names_failed", exc_info=True)
    return LabelMasker(inventory=names)


async def device_context(instance: str) -> dict[str, Any] | None:
    return (await device_contexts([instance])).get(instance)
