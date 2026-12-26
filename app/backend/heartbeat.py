# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""License heartbeat scheduler — periodic phone-home to the license server.

The actual heartbeat protocol (HMAC-signed POST /v1/heartbeat, token refresh,
revocation surfacing, feature_keyring caching, next_heartbeat clamping) lives in
the shared SDK ``rstlic_lifecycle.LicenseLifecycle.heartbeat_if_due``, driven via
``ee/licensing.perform_heartbeat``. This module is only the asyncio scheduler.

Cadence: every 24h on success, every 5min on failure, which includes a due
heartbeat that got no trusted reply (so a license-server recovery — or a
server-side revoke — is picked up promptly). After a confirmed revocation the
5-minute ticks go on, but ``perform_heartbeat`` asks the server only hourly. The lifecycle's
``in_offline_grace`` is what eventually locks generative use after a sustained
outage; see ``ee/licensing._compute_status``.
"""

import asyncio
import logging

from . import license_state as ls

logger = logging.getLogger("rst.heartbeat")

HEARTBEAT_INTERVAL_SECONDS = 24 * 3600
HEARTBEAT_RETRY_SECONDS = 5 * 60

_task: asyncio.Task | None = None
# The failure already warned about: an outage is retried every 5 minutes, so only
# a new kind of failure is worth another WARNING. Kind = the text before the first
# colon; the details behind it can differ on every try.
_last_error: str | None = None


async def heartbeat_once() -> bool:
    """Run one heartbeat cycle. Returns True on success / not-due, False on a
    hard failure (revoked or transport error)."""
    global _last_error
    ok = await ls.perform_heartbeat()
    # Update + content-pack check rides the same loop for every edition (GitHub,
    # not the license server); it throttles itself to once a day.
    await ls.check_for_update(max_age_seconds=HEARTBEAT_INTERVAL_SECONDS)
    if ok:
        _last_error = None
        logger.info("heartbeat_ok", extra={"license_id": ls.get_license_id()})
    elif ls.get_license_id() is None:
        # 没激活就没有心跳可打;每次启动一条 license_id=null error=null 的 WARNING
        # 只会让客户去查一个不存在的问题。
        logger.info("heartbeat_skipped_unactivated")
    else:
        error = ls.get_state().get("last_heartbeat_error")
        kind = str(error).split(":")[0]
        logger.log(
            logging.INFO if kind == _last_error else logging.WARNING,
            "heartbeat_not_ok",
            extra={"license_id": ls.get_license_id(), "error": error},
        )
        _last_error = kind
    return ok


async def _loop() -> None:
    while True:
        try:
            ok = await heartbeat_once()
            await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS if ok else HEARTBEAT_RETRY_SECONDS)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("heartbeat_loop_error")
            await asyncio.sleep(HEARTBEAT_RETRY_SECONDS)


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
