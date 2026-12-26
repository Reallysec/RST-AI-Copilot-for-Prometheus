# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Token usage per day / provider / model — the AI settings cost statistics.

llm_router calls `track()` after every successful completion (streamed or
not). Best-effort and off the request path: no database, or a failed write,
loses one count, never the answer.
"""
from __future__ import annotations

import logging
from typing import Any

from . import db

logger = logging.getLogger("rst.llm_usage")


def _tokens(usage: Any, name: str) -> int:
    v = getattr(usage, name, None) if usage is not None else None
    if v is None and isinstance(usage, dict):
        v = usage.get(name)
    return v if isinstance(v, int) and v >= 0 else 0


async def record(provider: str, model: str, usage: Any) -> None:
    if not db.enabled():
        return
    try:
        await db.arun(
            "INSERT INTO rst_llm_usage AS u (day, provider, model, calls, prompt_tokens, completion_tokens)"
            " VALUES ((now() AT TIME ZONE 'UTC')::date, %s, %s, 1, %s, %s)"
            " ON CONFLICT (day, provider, model) DO UPDATE SET"
            " calls = u.calls + 1,"
            " prompt_tokens = u.prompt_tokens + EXCLUDED.prompt_tokens,"
            " completion_tokens = u.completion_tokens + EXCLUDED.completion_tokens",
            (provider, model, _tokens(usage, "prompt_tokens"), _tokens(usage, "completion_tokens")),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("llm_usage_write_failed", extra={"error": str(e)[:200]})


def track(provider: str, model: str, usage: Any) -> None:
    """Fire-and-forget `record` from inside the router."""
    from . import audit
    audit.fire_and_forget(record(provider, model, usage))


async def summary(days: int = 30) -> dict[str, Any]:
    """Totals per provider/model and per day over the last `days` days."""
    if not db.enabled():
        return {"days": days, "by_model": [], "by_day": []}
    days = max(1, min(days, 365))
    since = "(now() AT TIME ZONE 'UTC')::date - %s::int + 1"
    by_model = await db.arows(
        "SELECT provider, model, sum(calls)::bigint AS calls,"
        " sum(prompt_tokens)::bigint AS prompt_tokens,"
        " sum(completion_tokens)::bigint AS completion_tokens"
        f" FROM rst_llm_usage WHERE day >= {since}"
        " GROUP BY provider, model ORDER BY sum(prompt_tokens + completion_tokens) DESC",
        (days,),
    )
    by_day = await db.arows(
        "SELECT day::text AS day, sum(calls)::bigint AS calls,"
        " sum(prompt_tokens)::bigint AS prompt_tokens,"
        " sum(completion_tokens)::bigint AS completion_tokens"
        f" FROM rst_llm_usage WHERE day >= {since} GROUP BY day ORDER BY day",
        (days,),
    )
    return {"days": days, "by_model": by_model, "by_day": by_day}
