# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Delivery outbox: durable, retrying, deduped delivery of AI output.

One row per (kind × ref × target) in ``rst_notify_deliveries`` (PostgreSQL).
Producers — the report scheduler and the "push this finding" actions — enqueue;
an in-process worker claims due rows (``FOR UPDATE SKIP LOCKED``, so replicas
never take the same row), sends through ``channels``, and retries with
exponential backoff, dead-lettering after ``max_attempts``. Enqueue is
idempotent on the deterministic id, so a restart or duplicate fire never
double-delivers.

Every claim stamps a fresh ``claim_token``; the terminal write only lands while
the token still matches. A sender that overran its lease (another worker took
the row back) cannot overwrite the new owner's outcome. The lease is renewed right
before each send, and a row that is no longer ours is skipped: a batch of slow
sends can outlive the lease it was claimed with.

There is no alert routing here — alerts go out through Alertmanager.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import random
import re
import secrets
from datetime import datetime
from typing import Any

from .. import db, output_lang
from ..api_errors import ApiError
from . import channels, config, payload as payload_mod, secret_box
from .errors import ChannelError

logger = logging.getLogger("rst.notify.outbox")

TABLE = "rst_notify_deliveries"
MAX_ATTEMPTS = 6
_BASE_BACKOFF = 30.0   # seconds
_MAX_BACKOFF = 3600.0
_BATCH = 20
# How long a claim is honoured before another tick may take the row back.
_CLAIM_LEASE_S = float(os.environ.get("RST_NOTIFY_CLAIM_LEASE_S", "").strip() or 120)

_task: asyncio.Task | None = None


def _interval() -> float:
    try:
        v = float(os.environ.get("RST_NOTIFY_WORKER_INTERVAL_SECONDS", "15"))
        return v if v >= 5 else 15.0
    except (TypeError, ValueError):
        return 15.0


def _backoff_seconds(attempts: int) -> float:
    # 30s, 60, 120, ... capped; ±15% real jitter so a batch that failed together
    # doesn't retry together.
    raw = min(_BASE_BACKOFF * (2 ** max(0, attempts - 1)), _MAX_BACKOFF)
    return max(5.0, raw + raw * random.uniform(-0.15, 0.15))


async def enqueue(kind: str, ref: str, target: dict[str, Any], body: dict[str, Any]) -> bool:
    """Queue one delivery (id ``{kind}:{ref}:{target_id}``). Stores encrypted
    secrets only. True if newly queued."""
    if not db.enabled():
        return False
    tid = target.get("id") or "?"
    doc_id = f"{kind}:{ref}:{tid}"
    try:
        n = await db.arowcount(
            f"INSERT INTO {TABLE} (id, kind, channel, ref, target_id, target_name, webhook_url_enc,"
            " secret_enc, recipients, body, max_attempts) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            " ON CONFLICT (id) DO NOTHING",
            (doc_id, kind, channels.normalize(target.get("channel")), ref, tid, target.get("name"),
             secret_box.encrypt(str(target.get("webhook_url") or "")), target.get("secret_enc", ""),
             db.Json(target.get("recipients") or []), db.Json(body), MAX_ATTEMPTS))
    except Exception as e:  # noqa: BLE001
        logger.warning("enqueue_failed", extra={"id": doc_id, "error": str(e)[:200]})
        return False
    return bool(n)


async def _fan_out(kind: str, ref: str, targets: list[dict[str, Any]], event: payload_mod.Payload) -> int:
    n = 0
    for t in targets:
        if await enqueue(kind, ref, t, channels.render(t.get("channel"), event)):
            n += 1
    return n


def _base_url() -> str:
    return (os.environ.get("RST_PUBLIC_BASE_URL") or "").strip()


async def dispatch_report(report: dict[str, Any], boundary_key: str) -> int:
    """Render + enqueue a report to every target bound to its period. Masked on
    egress like everything else that leaves the product."""
    from ..field_masking import mask_text

    targets = await config.targets_for_period(report.get("period", ""))
    if not targets:
        return 0
    safe = {**report, "markdown": mask_text(str(report.get("markdown") or ""))}
    return await _fan_out("report", f"{report.get('period')}-{boundary_key}", targets,
                          payload_mod.from_report(safe, base_url=_base_url()))


async def dispatch_finding(finding: dict[str, Any], ref: str, *, escalation: bool = False) -> int:
    """Render + enqueue one AI finding. An investigation conclusion goes to
    targets subscribed to findings at its severity; an escalated triage cluster
    (``escalation``) to targets with escalation pushes on — two independent
    switches (D32). Masked first: every target is outside the product."""
    from ..field_masking import mask_doc

    targets = await config.targets_for_finding(str(finding.get("severity") or "warning"),
                                               escalation=escalation)
    if not targets:
        return 0
    return await _fan_out("finding", ref, targets,
                          payload_mod.from_finding(mask_doc(finding), base_url=_base_url()))


# ---- worker --------------------------------------------------------------

async def _claim_due() -> list[dict[str, Any]]:
    """Atomically take up to _BATCH due rows: queued/failed whose time has come,
    or `sending` whose lease expired (the worker died mid-send)."""
    token = secrets.token_hex(8)
    return await db.arows(
        f"UPDATE {TABLE} SET status = 'sending', claimed_at = now(), claim_token = %s, updated_at = now()"
        f" WHERE id IN (SELECT id FROM {TABLE} WHERE"
        "   (status IN ('queued', 'failed') AND next_attempt_at <= now())"
        "   OR (status = 'sending' AND claimed_at < now() - make_interval(secs => %s))"
        "  ORDER BY next_attempt_at LIMIT %s FOR UPDATE SKIP LOCKED)"
        " RETURNING *", (token, _CLAIM_LEASE_S, _BATCH))


async def _still_ours(row: dict[str, Any]) -> bool:
    """Restart the lease of a claimed row; False when another worker has it now."""
    if await db.arowcount(f"UPDATE {TABLE} SET claimed_at = now(), updated_at = now()"
                          " WHERE id = %s AND claim_token = %s AND status = 'sending'",
                          (row["id"], row["claim_token"])):
        return True
    logger.warning("send_lost_claim", extra={"id": row["id"]})
    return False


_URL_TAIL = re.compile(r"(https?://[^/\s]+)\S*")


def _scrub(text: object, limit: int = 200) -> str:
    """Strip webhook paths / query strings from error text before it is stored
    and shown — for several channels the path IS the credential."""
    return _URL_TAIL.sub(r"\1/…", str(text))[:limit]


def _error_pair(e: BaseException) -> dict[str, str]:
    """Error text in both languages so the list follows the viewer's language."""
    msg = e.args[0] if e.args else None
    if isinstance(msg, output_lang.Text):
        return {"error": _scrub(msg.zh), "error_en": _scrub(msg.en)}
    return {"error": _scrub(e), "error_en": ""}


async def _finish(row: dict[str, Any], *, ok: bool, error: str = "", error_en: str = "",
                  retryable: bool = False) -> None:
    """Terminal write, guarded by our claim token."""
    key = (row["id"], row["claim_token"])
    if ok:
        sql = (f"UPDATE {TABLE} SET status = 'sent', sent_at = now(), updated_at = now(),"
               " last_error = '', last_error_en = '' WHERE id = %s AND claim_token = %s")
        params: tuple = key
    else:
        attempts = int(row.get("attempts") or 0) + 1
        dead = not retryable or attempts >= int(row.get("max_attempts") or MAX_ATTEMPTS)
        sql = (f"UPDATE {TABLE} SET status = %s, attempts = %s, last_error = %s, last_error_en = %s,"
               " next_attempt_at = now() + make_interval(secs => %s), updated_at = now()"
               " WHERE id = %s AND claim_token = %s")
        params = ("dead" if dead else "failed", attempts, error[:400], error_en[:400],
                  0 if dead else _backoff_seconds(attempts), *key)
    try:
        if not await db.arowcount(sql, params):
            logger.warning("finish_lost_claim", extra={"id": row["id"]})
    except Exception as e:  # noqa: BLE001
        logger.warning("finish_write_failed", extra={"id": row["id"], "error": str(e)[:200]})


async def _deliver(row: dict[str, Any]) -> None:
    target = {**row, "secret": secret_box.decrypt(row.get("secret_enc") or ""),
              "webhook_url": secret_box.decrypt(row.get("webhook_url_enc") or "")}
    try:
        await channels.send(row.get("channel"), target, row["body"])
        await _finish(row, ok=True)
        logger.info("delivery_sent", extra={"id": row["id"], "channel": row.get("channel")})
    except ChannelError as e:
        await _finish(row, ok=False, **_error_pair(e), retryable=e.retryable)
        logger.warning("delivery_failed", extra={"id": row["id"], "retryable": e.retryable, "error": _scrub(e)})
    except ApiError as e:
        # Target validation (bad URL, missing key): retrying won't fix config.
        await _finish(row, ok=False, **_error_pair(e), retryable=False)
        logger.warning("delivery_rejected", extra={"id": row["id"], "error": _scrub(e)})
    except Exception as e:  # noqa: BLE001 — unexpected → retry
        await _finish(row, ok=False, **_error_pair(e), retryable=True)
        logger.exception("delivery_error", extra={"id": row["id"]})
    except BaseException:
        # Shutdown cancels mid-send: hand the row back promptly, then propagate.
        with contextlib.suppress(Exception):
            await _finish(row, ok=False, error="gateway shutdown mid-send", retryable=True)
        raise


async def tick() -> int:
    """One worker pass: claim + deliver all due rows. Returns how many."""
    if not db.enabled():
        return 0
    rows = await _claim_due()
    for row in rows:
        if await _still_ours(row):
            await _deliver(row)
    return len(rows)


_LIST_COLS = ("id, kind, channel, ref, target_id, target_name, status, attempts, max_attempts,"
              " next_attempt_at, created_at, updated_at, sent_at, last_error, last_error_en")


async def list_deliveries(kind: str | None = None, status: str | None = None,
                          ref: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    if not db.enabled():
        return []
    where, params = [], []
    for col, v in (("kind", kind), ("status", status), ("ref", ref)):
        if v:
            where.append(f"{col} = %s")
            params.append(v)
    sql = f"SELECT {_LIST_COLS} FROM {TABLE}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    try:
        rows = await db.arows(sql + " ORDER BY updated_at DESC LIMIT %s",
                              (*params, max(1, min(int(limit), 200))))
    except Exception:  # noqa: BLE001
        return []
    en = output_lang.current() == "en"
    out = []
    for r in rows:
        d = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in r.items()}
        err_en = d.pop("last_error_en", "")
        if en and err_en:
            d["last_error"] = err_en
        out.append(d)
    return out


async def requeue(doc_id: str) -> bool:
    """Put a finished delivery (dead / failed / sent) back in the queue — the
    "retry" button. Dead letters are why it exists: once the webhook or SMTP
    password is fixed, those reports shouldn't need re-sending by hand.
    queued / sending rows are left alone (sending is owned by a worker)."""
    if not db.enabled():
        return False
    n = await db.arowcount(
        f"UPDATE {TABLE} SET status = 'queued', attempts = 0, last_error = '', last_error_en = '',"
        " next_attempt_at = now(), updated_at = now(), claim_token = NULL"
        " WHERE id = %s AND status IN ('dead', 'failed', 'sent')", (doc_id,))
    if n:
        logger.info("delivery_requeued", extra={"id": doc_id})
    return bool(n)


async def _loop() -> None:
    logger.info("notify_worker_started", extra={"interval_s": _interval()})
    while True:
        try:
            await tick()
            await asyncio.sleep(_interval())
        except asyncio.CancelledError:
            break
        except Exception:  # noqa: BLE001
            logger.exception("notify_worker_loop_error")
            await asyncio.sleep(_interval())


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
