# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Production-readiness preflight checks.

Run at startup (and after the data-source settings change), surfaced in
/readyz. Each check warns and records state; none blocks startup:

  1. SSO / user table posture — without either there is one account and
     per-user state collapses to the shared bucket.
  2. 提示词里的时区没设 → 模型按 UTC 切日界，「今天下午」「昨天」这类问题查出来
     是空的或错的一天。
  3. PostgreSQL — audit, server-side UI state, archives and accounts live there.
  4. Prometheus / Alertmanager reachability.
"""

from __future__ import annotations

import asyncio
import logging
import os

from . import alertmanager_client, db, prom_client
from .auth import sso_enabled

logger = logging.getLogger("rst.preflight")

_results: dict[str, str] = {
    "sso": "unknown", "timezone": "unknown", "db": "unknown",
    "prometheus": "unknown", "alertmanager": "unknown",
}


def results() -> dict[str, str]:
    return dict(_results)


async def check_db() -> str:
    """'ok' | 'unconfigured' | 'unreachable'."""
    if not db.enabled():
        return "unconfigured"
    return "ok" if await asyncio.to_thread(db.ping) else "unreachable"


async def check_datasources() -> None:
    for name, mod in (("prometheus", prom_client), ("alertmanager", alertmanager_client)):
        if not mod.config().url:
            _results[name] = "unconfigured"
            continue
        res = await mod.test_connection(mod.config().with_overrides(retries=0, timeout_s=5.0))
        _results[name] = "ok" if res.get("ok") else "unreachable"


_probe_task: asyncio.Task | None = None


async def probe() -> dict[str, str]:
    """Data sources and database, probed now. Callers that arrive while a probe is
    running share it: /readyz needs no login, and a probe can take seconds."""
    global _probe_task

    async def _probe() -> dict[str, str]:
        await check_datasources()
        return {**results(), "db": await check_db()}

    loop = asyncio.get_running_loop()
    if _probe_task is None or _probe_task.done() or _probe_task.get_loop() is not loop:
        _probe_task = loop.create_task(_probe())
    return dict(await asyncio.shield(_probe_task))


async def run() -> None:
    """Best-effort startup checks. Never raises."""
    if sso_enabled():
        _results["sso"] = "enabled"
    else:
        _results["sso"] = "disabled"
        if db.enabled():
            logger.info("sso_disabled — accounts come from the local user table (RST_DB_URL).")
        else:
            logger.warning(
                "sso_disabled — RST_SSO_ENABLED is off and RST_DB_URL is unset: only the "
                "single admin account exists and per-user state collapses to the shared bucket."
            )

    tz = (os.environ.get("RST_TIMEZONE") or "").strip()
    _results["timezone"] = tz or "utc-default"
    if not tz:
        logger.warning(
            "timezone_unset — RST_TIMEZONE is not set, so the model reads 「今天」"
            "「昨天」against UTC. Set RST_TIMEZONE=+08:00 for a UTC+8 deployment."
        )

    try:
        _results["db"] = await check_db()
    except Exception:  # noqa: BLE001
        _results["db"] = "unreachable"
    if _results["db"] != "ok":
        logger.warning(f"db_{_results['db']} — audit, server-side state, archives and "
                       "accounts need PostgreSQL (RST_DB_URL).")

    try:
        await check_datasources()
    except Exception:  # noqa: BLE001
        logger.warning("datasource_preflight_failed", exc_info=True)
    for name in ("prometheus", "alertmanager"):
        if _results[name] != "ok":
            logger.warning(f"{name}_{_results[name]}")
