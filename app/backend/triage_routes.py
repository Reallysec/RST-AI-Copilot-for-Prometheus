# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Triage endpoints.

    POST /api/triage/batch     cluster + score the active Alertmanager alerts
    POST /api/triage/escalate  mark a cluster escalated (audited)

Dispositions (open / handled / fp / escalated) persist through the generic
team-shared state store (`/api/state/triage_status/{cluster_id}`), which audits
its writes for shared kinds.
"""

from __future__ import annotations

import time
from typing import Any

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field


from . import analysis_store, audit, db, llm_cost, output_lang, user_state
from . import audit_actions as A
from .alerts import store as alert_store
from .notify import outbox
from . import license_state as ls
from .api_errors import ApiError
from .auth import current_user
from .schemas import Reasoning
from .triage import triage_alerts

logger = logging.getLogger("rst.triage.routes")
router = APIRouter(tags=["triage"])
llm_post = llm_cost.marker(router)


class TriageBatchRequest(BaseModel):
    # Alertmanager v2 alerts (or normalized ones). Omit to triage what is
    # active in Alertmanager now.
    alerts: list[dict] | None = Field(default=None, max_length=5000)
    include_silenced: bool = False
    max_alerts: int = Field(default=500, ge=1, le=5000)
    max_clusters_to_llm: int = Field(default=30, ge=1, le=100)
    reasoning: Reasoning = None


class EscalateRequest(BaseModel):
    cluster: dict
    note: str = Field(default="", max_length=1000)


@llm_post("/api/triage/batch", rpm_env="RST_RATELIMIT_TRIAGE_BATCH", rpm=6.0)
async def triage_batch(req: TriageBatchRequest, request: Request) -> dict[str, Any]:
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await triage_alerts(req.alerts, max_alerts=req.max_alerts,
                                     max_clusters_to_llm=req.max_clusters_to_llm,
                                     include_silenced=req.include_silenced, reasoning=req.reasoning)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "timed out" in msg.lower() or "timeout" in msg.lower():
            raise ApiError("llm_timeout", 504, reason=msg) from e
        raise ApiError("triage_failed", 500, reason=e) from e
    audit.fire_and_forget(audit.write_event(
        A.TRIAGE_BATCH, user=user, license_status=ls.get_state()["status"],
        duration_ms=int((time.perf_counter() - start) * 1000),
        extra={k: result.get(k) for k in ("source", "total_alerts", "total_clusters",
                                          "scored_clusters", "truncated", "degraded")},
    ))
    owner = user_state.owner_for("history", user)
    audit.fire_and_forget(analysis_store.record("triage", result, owner=owner))
    return result


@router.post("/api/triage/escalate")
async def triage_escalate(req: EscalateRequest, request: Request) -> dict[str, Any]:
    """Escalation is recorded (disposition + first-ack + audit), then the triaged
    cluster — AI output, so allowed by decision 2e — is pushed to the targets
    subscribed to AI findings (`notify.outbox.dispatch_finding`).
    `dispatched` = targets reached."""
    cid = str(req.cluster.get("cluster_id") or "").strip()
    if not cid:
        raise ApiError("cluster_empty")
    user = current_user(request)
    name = (user or {}).get("username")
    try:  # the page already saved the disposition; this is the server-side copy
        await user_state.put(user_state.owner_for("triage_status", user), "triage_status", cid,
                             "escalated", name)
    except Exception as e:  # noqa: BLE001
        logger.warning("triage_escalate_state_failed", extra={"error": str(e)[:200]})
    fps = [str(f) for f in (req.cluster.get("fingerprints") or [])][:500]
    if fps and db.enabled():
        await asyncio.to_thread(alert_store.ack, fps, name)
    audit.fire_and_forget(audit.write_event(
        A.TRIAGE_ESCALATE, index=cid, user=user,
        extra={"alertname": req.cluster.get("alertname") or req.cluster.get("rule_id"),
               "severity": req.cluster.get("severity"), "count": req.cluster.get("count"),
               "subjects": _subjects(req.cluster)[:20], "note": req.note},
    ))
    ref = f"escalate:{cid}:{int(time.time() * 1000)}"  # timestamped: re-escalating is not deduped
    try:
        n = int(await outbox.dispatch_finding(finding(req.cluster), ref, escalation=True))
    except Exception as e:  # noqa: BLE001 — the escalation itself is recorded
        logger.warning("triage_escalate_dispatch_failed", extra={"error": str(e)[:200]})
        n = 0
    audit.fire_and_forget(audit.write_event(A.NOTIFY_SEND, user=user,
                                            extra={"ref": ref, "dispatched": n}))
    return {"ok": True, "status": "escalated", "dispatched": n}


def _subjects(c: dict[str, Any]) -> list[str]:
    return [str(s.get("instance")) for s in (c.get("subjects") or [])
            if isinstance(s, dict) and s.get("instance")]


def finding(c: dict[str, Any]) -> dict[str, Any]:
    """Triage cluster → the delivery stream's finding shape."""
    name = c.get("alertname") or c.get("title") or c.get("rule_id") or output_lang.t("告警聚类", "Alert cluster")
    rank, count, subjects = c.get("priority_rank"), c.get("count"), _subjects(c)
    return {
        "title": (output_lang.t(f"[升级 #{rank}] {name}", f"[Escalated #{rank}] {name}") if rank is not None
                  else output_lang.t(f"[升级] {name}", f"[Escalated] {name}")),
        "severity": c.get("severity") if c.get("severity") in ("critical", "warning") else "warning",
        "instance": ", ".join(subjects[:5]) or c.get("instance") or c.get("subject_value"),
        "summary": c.get("summary") or (
            output_lang.t(f"{count} 条告警，已升级，请值班跟进。", f"{count} alerts escalated. On-call, please follow up.")
            if count else output_lang.t("已升级，请值班跟进。", "Escalated. On-call, please follow up.")),
        "root_cause": c.get("fault_type") or "",
        "recommended_actions": [c["recommendation"]] if c.get("recommendation") else [],
        "affected_assets": subjects[:20],
    }
