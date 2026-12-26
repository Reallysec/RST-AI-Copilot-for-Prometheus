# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Audit log — best-effort write of every gateway action to PostgreSQL
(`rst_audit_events`, migration core/003).

On by default whenever the database is configured; `RST_AUDIT_ENABLED=false`
turns it off.

Event shape (stored whole in `doc`, returned as-is by `query_events`):
    {
      "@timestamp": "2026-...",
      "action": "generate|execute|...|settings_save|silence_create|...",
      "user": {"username": "...", "roles": [...]} | null,
      "source_ip": "203.0.113.7" | absent,
      "index": "<target>" | absent,     ← what was acted on (kept as "index"
                                          for API compatibility)
      "license_status": "valid|expiring|...",
      "prompt_version": "v3-2026-04-30" | null,
      "duration_ms": 1234,
      "outcome": "success|error",      ← rows up to 0.3.0 may also hold
                                          "fail" / "failure"
      "error": "..."  (if failed),
      "extra": {...}   (action-specific fields)
    }

The writer is a fire-and-forget asyncio task — never raises into the user's
request path. Audit failure is logged at WARN level only. Optional fan-out
sinks (syslog / webhook) are Enterprise and live in `ee/audit_sinks.py`.
"""

import asyncio
import contextvars
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db, feature_unlock

logger = logging.getLogger("rst.audit")

TABLE = "rst_audit_events"

# Request source IP — set per-request by the gateway's outermost middleware and
# read by `write_event`. A ContextVar is task-safe: `asyncio.create_task` (used
# by `fire_and_forget`) copies the current context, so the audit task sees the
# IP of the request that scheduled it.
_request_ip: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "rst_audit_request_ip", default=None
)


def set_request_ip(ip: str | None) -> None:
    """Record the current request's client IP for inclusion in audit events."""
    _request_ip.set(ip or None)

# Lazily-initialized list of optional fan-out sinks (syslog/webhook).
# Built on first ``write_event`` call from env vars. ``reset_sinks()`` clears
# it so config reloads / tests can rebuild from a fresh env.
_sinks: list[Any] | None = None


def _get_sinks() -> list[Any]:
    """Forwarding to an external SIEM is Enterprise; without it there are no sinks
    and the database record is all there is."""
    global _sinks
    if _sinks is None:
        ee = feature_unlock.load_ee("audit_sinks")
        _sinks = ee.load_sinks_from_env() if ee is not None else []
    return _sinks


def reset_sinks() -> None:
    """Clear the cached sink list so the next ``write_event`` rebuilds it."""
    global _sinks
    _sinks = None


def _enabled() -> bool:
    flag = os.environ.get("RST_AUDIT_ENABLED", "").strip().lower()
    if flag in ("0", "false", "no"):
        return False
    return db.enabled()


def is_enabled() -> bool:
    return _enabled()


def index_name() -> str:
    return TABLE


def _store(body: dict[str, Any]) -> int | None:
    user = body.get("user") or {}
    rows = db.run(
        f"INSERT INTO {TABLE} (ts, action, outcome, username, target, duration_ms, doc)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            body["@timestamp"], body["action"], body["outcome"],
            user.get("username") if isinstance(user, dict) else None,
            body.get("index"), body.get("duration_ms"), db.Json(body),
        ),
        fetch=True,
    )
    return rows[0][0] if rows else None


def _store_forward_failed(row_id: int, kinds: list[str]) -> None:
    db.run(
        f"UPDATE {TABLE} SET forward_failed = %s,"
        " doc = doc || jsonb_build_object('forward_failed', %s::jsonb) WHERE id = %s",
        (kinds, db.Json(kinds), row_id),
    )


async def write_event(
    action: str,
    *,
    index: str | None = None,
    user: dict[str, Any] | None = None,
    license_status: str | None = None,
    prompt_version: str | None = None,
    duration_ms: int | None = None,
    outcome: str = "success",
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Best-effort write. Never raises."""
    if not _enabled():
        return
    body: dict[str, Any] = {
        "@timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "outcome": outcome,
    }
    if index is not None:
        body["index"] = index
    if user is not None:
        body["user"] = user
    if license_status is not None:
        body["license_status"] = license_status
    if prompt_version is not None:
        body["prompt_version"] = prompt_version
    if duration_ms is not None:
        body["duration_ms"] = duration_ms
    if error is not None:
        body["error"] = error[:1000]
    if extra:
        body["extra"] = extra
    src_ip = _request_ip.get()
    if src_ip:
        body["source_ip"] = src_ip

    row_id: int | None = None
    try:
        row_id = await asyncio.to_thread(_store, body)
    except Exception as e:  # noqa: BLE001
        logger.warning("audit_write_failed", extra={"action": action, "error": str(e)})

    sinks = _get_sinks()
    if sinks:
        try:
            results = await asyncio.gather(
                *(s.write(body) for s in sinks),
                return_exceptions=True,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "audit_fanout_failed",
                extra={"action": action, "error": str(e)},
            )
        else:
            # The row in the database is the record; a sink that did not get it
            # is a lost *forward*, and it is marked on the row so it can be
            # answered later ("which ones did not reach the SIEM").
            failed = [
                s.kind for s, ok in zip(sinks, results) if isinstance(ok, BaseException) or ok is False
            ]
            if failed:
                await _mark_forward_failed(row_id, failed, action)


# Strong refs to in-flight audit tasks. asyncio keeps only a WEAK ref to a task,
# so without this a fire-and-forget write can be garbage-collected mid-flight
# and silently lost (see the CPython asyncio.create_task docs).
_pending_tasks: set[asyncio.Task] = set()


def fire_and_forget(coro: "asyncio.coroutines.Coroutine") -> None:
    """Schedule an audit write without awaiting. Use inside route handlers."""
    try:
        task = asyncio.create_task(coro)
    except RuntimeError:
        logger.warning("audit_no_running_loop")
        return
    _pending_tasks.add(task)
    task.add_done_callback(_pending_tasks.discard)


async def _mark_forward_failed(row_id: int | None, kinds: list[str], action: str) -> None:
    logger.warning(
        "audit_forward_failed", extra={"action": action, "sinks": ",".join(kinds)}
    )
    if row_id is None:
        return
    try:
        await asyncio.to_thread(_store_forward_failed, row_id, kinds)
    except Exception as e:  # noqa: BLE001
        logger.debug("audit_forward_mark_failed", extra={"error": str(e)})


# ───────────────────────────── reads ─────────────────────────────


def _parse_ts(v: str | None, what: str) -> datetime | None:
    if not v:
        return None
    from .api_errors import ApiError

    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ApiError("invalid_time", what=what, value=v) from None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def histogram_interval(lo: datetime, hi: datetime) -> timedelta:
    """Bucket width: 5m up to 3h, hourly up to 48h, daily beyond."""
    hours = (hi - lo).total_seconds() / 3600
    if 0 < hours <= 3:
        return timedelta(minutes=5)
    if hours <= 0 or hours <= 48:
        return timedelta(hours=1)
    return timedelta(days=1)


def empty_summary() -> dict:
    return {
        "over_time": [], "by_action": [], "by_outcome": [], "by_user": [],
        "duration_p50_ms": None, "duration_p95_ms": None,
    }


def _query_blocking(lo, hi, action, user, target, outcome, size, offset) -> dict:
    where = ["ts >= %(lo)s", "ts <= %(hi)s"]
    p: dict[str, Any] = {"lo": lo, "hi": hi, "size": size, "offset": offset,
                         "step": histogram_interval(lo, hi)}
    for col, val in (("action", action), ("username", user), ("target", target),
                     ("outcome", outcome)):
        if col == "outcome" and val == "failed":  # whatever a failure was called when it was written
            where.append("outcome <> 'success'")
        elif val:
            where.append(f"{col} = %({col})s")
            p[col] = val
    w = " AND ".join(where)
    total = db.run(f"SELECT count(*) FROM {TABLE} WHERE {w}", p, fetch=True)[0][0]
    events = [r[0] for r in db.run(
        f"SELECT doc FROM {TABLE} WHERE {w} ORDER BY ts DESC, id DESC"
        " LIMIT %(size)s OFFSET %(offset)s", p, fetch=True)]

    def top(col: str, n: int) -> list[dict]:
        return [{"key": k, "count": c} for k, c in db.run(
            f"SELECT {col}, count(*) FROM {TABLE} WHERE {w} AND {col} IS NOT NULL"
            f" GROUP BY {col} ORDER BY count(*) DESC, {col} LIMIT {n}", p, fetch=True)]

    # Every bucket in the window, empty ones included: one busy minute in a
    # quiet day must draw as a line across the day, not a single dot.
    over_time = [
        {"ts": b.isoformat(), "count": c, "failed": f}
        for b, c, f in db.run(
            f"WITH e AS (SELECT date_bin(%(step)s, ts, 'epoch'::timestamptz) AS b, outcome"
            f"           FROM {TABLE} WHERE {w})"
            " SELECT g.b, count(e.b), count(e.b) FILTER (WHERE e.outcome <> 'success')"
            " FROM generate_series(date_bin(%(step)s, %(lo)s::timestamptz, 'epoch'::timestamptz),"
            "                      %(hi)s::timestamptz, %(step)s) AS g(b)"
            " LEFT JOIN e ON e.b = g.b GROUP BY g.b ORDER BY g.b",
            p, fetch=True,
        )
    ]
    # Null, not 0, when nothing in the window carried a duration: "no timing
    # recorded" and "took 0 ms" are different answers.
    p50, p95 = db.run(
        "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms),"
        " percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)"
        f" FROM {TABLE} WHERE {w} AND duration_ms IS NOT NULL", p, fetch=True)[0]
    return {
        "total": total,
        "events": events,
        "summary": {
            "over_time": over_time,
            "by_action": top("action", 20),
            "by_outcome": top("outcome", 10),
            "by_user": top("username", 10),
            "duration_p50_ms": p50,
            "duration_p95_ms": p95,
        },
    }


async def query_events(
    *, from_ts: str | None = None, to_ts: str | None = None, action: str | None = None,
    user: str | None = None, target: str | None = None, outcome: str | None = None,
    size: int = 50, offset: int = 0,
) -> dict:
    """Page of events (newest first) + a summary over the WHOLE filtered window.
    `outcome="failed"` means every outcome but success; any other value matches exactly.
    Default window: the last 24h. Raises ApiError on bad times / DB failure."""
    from .api_errors import ApiError

    hi = _parse_ts(to_ts, "to_ts") or datetime.now(timezone.utc)
    lo = _parse_ts(from_ts, "from_ts") or hi - timedelta(hours=24)
    base = {"audit_index": TABLE, "audit_enabled": _enabled()}
    if not db.enabled():
        return {"total": 0, "events": [], "summary": empty_summary(), **base}
    try:
        out = await asyncio.to_thread(
            _query_blocking, lo, hi, action, user, target, outcome, size, offset)
    except Exception as e:  # noqa: BLE001
        raise ApiError("audit_query_failed", 502, reason=str(e)[:200]) from e
    return {**out, **base}
