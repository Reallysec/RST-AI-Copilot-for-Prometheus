# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Platform check-up API — are the customer's Prometheus and Alertmanager healthy?

  GET  /api/platform/checkup    run every check, return 检查项 → 结论 → 建议
  POST /api/platform/interpret  the same plus an AI reading of it

Read-only: every finding hands back advice to paste or apply by hand; the
gateway never changes the customer's monitoring stack. Checks are deterministic
(`platform_ops/prom_checks.py`), so the page can run them on every visit; the
model only explains them (`interpret.py`).

The guardrail: prom_checks only calls named read-only functions of
prom_client / alertmanager_client (buildinfo, tsdb status, rules, targets,
AM status), never a generic request builder.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, Request

from . import audit, license_state as ls, llm_cost
from .auth import current_user
from .platform_ops import interpret as interpret_mod, prom_checks as checks
from .api_errors import ApiError

logger = logging.getLogger("rst.platform_ops.api")

router = APIRouter(tags=["platform-ops"])
llm_post = llm_cost.marker(router)  # 见 llm_cost.py


@router.get("/api/platform/checkup")
async def platform_checkup(request: Request) -> dict[str, Any]:
    user = current_user(request)
    start = time.perf_counter()
    try:
        report = await checks.run_all()
    except Exception as e:  # noqa: BLE001 — a check-up that 500s is useless
        logger.exception("platform_checkup_failed")
        raise ApiError("platform_checkup_failed", 500, reason=e)

    duration_ms = int((time.perf_counter() - start) * 1000)
    logger.info(
        "platform_checkup",
        extra={
            "verdict": report.get("verdict"),
            "counts": report.get("counts"),
            "duration_ms": duration_ms,
            "user": user,
        },
    )
    # These calls reach past every guardrail the search path has, so they get
    # their own audit trail — nothing else in the product would record that
    # this gateway read the customer's cluster topology.
    audit.fire_and_forget(audit.write_event(
        "platform_checkup",
        index=None,
        user=user,
        license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={
            "verdict": report.get("verdict"),
            "counts": report.get("counts"),
            "checks": [c.get("id") for c in report.get("checks", [])],
        },
    ))
    return report


@llm_post("/api/platform/interpret",
          rpm_env="RST_RATELIMIT_PLATFORM_INTERPRET", rpm=30.0)
async def platform_interpret(request: Request) -> dict[str, Any]:
    """Check-up plus a plain-language reading of it.

    Separate from /checkup on purpose. The check-up is rules-only and must stay
    instant enough to run on every page load; folding an LLM call into it would
    cost that. What a model adds here is what rules cannot: tying findings
    together into one story (a full disk flips indices read-only, writes fail,
    a data stream goes quiet — three findings, one cause), reading the
    customer's own knowledge base for what a given stream is supposed to do,
    and saying which thing to fix first.

    It re-runs the checks rather than accepting a report from the client: the
    report would otherwise be caller-controlled text going straight into a
    prompt, and the checks are cheap Prometheus API reads. The caller gets both back, so
    the reading it sees always matches the findings it sees.
    """
    user = current_user(request)
    start = time.perf_counter()

    try:
        report = await checks.run_all()
    except Exception as e:  # noqa: BLE001
        logger.exception("platform_interpret_checks_failed")
        raise ApiError("platform_checkup_failed", 500, reason=e)

    reading = await interpret_mod.interpret(report)

    duration_ms = int((time.perf_counter() - start) * 1000)
    logger.info(
        "platform_interpret",
        extra={
            "verdict": report.get("verdict"),
            "degraded": reading.get("degraded"),
            "rag_chunks_used": reading.get("rag_chunks_used"),
            "actions": len(reading.get("actions") or []),
            "duration_ms": duration_ms,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "platform_interpret",
        index=None,
        user=user,
        license_status=ls.get_state()["status"],
        duration_ms=duration_ms,
        extra={
            "verdict": report.get("verdict"),
            "degraded": reading.get("degraded"),
            "rag_chunks_used": reading.get("rag_chunks_used"),
        },
    ))
    return {"report": report, "interpretation": reading}
