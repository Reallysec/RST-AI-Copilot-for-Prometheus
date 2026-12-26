# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert-rules page + network rule pack API. Every write is audited, failures too.

    POST   /api/detection-rule/generate        NL → one rule (paid, LLM)
    POST   /api/alert-rules/validate           structure + PromQL check
    GET    /api/alert-rules                    rules, versions, rules-dir status
    POST   /api/alert-rules                    submit → pending
    POST   /api/alert-rules/{id}/approve       write file + reload → active
    POST   /api/alert-rules/{id}/reject
    DELETE /api/alert-rules/{id}               active → removed (rewrite + reload)
    POST   /api/alert-rules/rollback           {version} → that version's active set
    GET    /api/rule-pack
    POST   /api/rule-pack/install | /uninstall
    POST   /api/rule-pack/toggle               {key, enabled}

Writes are POST/DELETE, so the read-only role gate already restricts them to
operator and admin.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field


from . import alert_rules, audit, db, llm_cost, rule_pack
from . import audit_actions as A
from . import license_state as ls
from .api_errors import ApiError
from .auth import current_user
from .detection_rule import generate_detection_rule
from .schemas import Reasoning

router = APIRouter(tags=["alert-rules"])
llm_post = llm_cost.marker(router)


class GenerateRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    # Optional metric the rule is about (was the ES index upstream).
    index: str | None = Field(default=None, max_length=300)
    rule_type_hint: str | None = Field(default=None, max_length=50)
    reasoning: Reasoning = None


class RuleBody(BaseModel):
    rule: dict
    question: str | None = Field(default=None, max_length=2000)
    source: str = Field(default="manual", pattern="^(generated|manual)$")


class RollbackBody(BaseModel):
    version: int = Field(..., ge=1)


class ToggleBody(BaseModel):
    key: str = Field(..., min_length=1, max_length=300)
    enabled: bool


def _actor(request: Request) -> str | None:
    return (current_user(request) or {}).get("username")


def _audit(action: str, request: Request, *, target: str | None = None, outcome: str = "success",
           error: str | None = None, extra: dict | None = None, started: float | None = None) -> None:
    audit.fire_and_forget(audit.write_event(
        action, index=target, user=current_user(request), outcome=outcome, error=error,
        duration_ms=int((time.perf_counter() - started) * 1000) if started else None, extra=extra))


def _need_db() -> None:
    if not db.enabled():
        raise ApiError("db_not_configured", 503)


def _write_error(e: Exception) -> ApiError:
    if isinstance(e, alert_rules.RulesDirMissing):
        return ApiError("rules_dir_not_configured", 503)
    if isinstance(e, alert_rules.ReloadFailed):
        return ApiError("prom_reload_failed", 502, reason=str(e)[:300])
    return ApiError("rules_write_failed", 500, reason=str(e)[:300])


# ───────────────────────────── generate ─────────────────────────────


@llm_post("/api/detection-rule/generate", rpm_env="RST_RATELIMIT_DETECTION_RULE", rpm=20.0)
async def generate(req: GenerateRequest, request: Request) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        result = await generate_detection_rule(req.question, req.index, req.rule_type_hint,
                                               req.reasoning)
    except ValueError as e:
        _audit(A.RULE_GENERATE, request, outcome="error", error=str(e), started=started)
        raise ApiError("detection_rule_rejected", 422, reason=e) from e
    except Exception as e:  # noqa: BLE001
        _audit(A.RULE_GENERATE, request, outcome="error", error=str(e), started=started)
        raise ApiError("detection_rule_failed", 500, reason=e) from e
    audit.fire_and_forget(audit.write_event(
        A.RULE_GENERATE, user=current_user(request), license_status=ls.get_state()["status"],
        duration_ms=int((time.perf_counter() - started) * 1000),
        extra={"question": req.question[:300], "rule_type": result.get("rule_type"),
               "confidence": result.get("confidence"),
               "valid": (result.get("validation") or {}).get("ok")}))
    return result


# ───────────────────────────── rules ─────────────────────────────


@router.post("/api/alert-rules/validate")
async def validate(body: RuleBody) -> dict[str, Any]:
    return await alert_rules.validate(body.rule)


@router.get("/api/alert-rules")
async def list_rules() -> dict[str, Any]:
    _need_db()
    rules, versions = await asyncio.gather(asyncio.to_thread(alert_rules.list_rules),
                                           asyncio.to_thread(alert_rules.versions))
    return {"rules": rules, "versions": versions, "dir": alert_rules.dir_status(),
            "file": alert_rules.GENERATED_FILE}


@router.post("/api/alert-rules")
async def submit(body: RuleBody, request: Request) -> dict[str, Any]:
    _need_db()
    v = await alert_rules.validate(body.rule)
    if not v["ok"]:
        _audit(A.RULE_SUBMIT, request, outcome="error", error="; ".join(v["errors"]),
               extra={"rule": body.rule})
        raise ApiError("rule_invalid", 422, reason="; ".join(v["errors"]))
    row = await asyncio.to_thread(alert_rules.insert, body.rule, source=body.source,
                                  question=body.question, actor=_actor(request))
    _audit(A.RULE_SUBMIT, request, target=row["id"],
           extra={"name": row["name"], "kind": row["kind"], "rule": body.rule,
                  "unverified": v["unverified"]})
    return {"rule": row, "validation": v}


async def _get(rid: str) -> dict[str, Any]:
    row = await asyncio.to_thread(alert_rules.get, rid)
    if row is None:
        raise ApiError("rule_not_found", 404)
    return row


@router.post("/api/alert-rules/{rid}/approve")
async def approve(rid: str, request: Request) -> dict[str, Any]:
    _need_db()
    started, actor = time.perf_counter(), _actor(request)
    async with alert_rules.write_lock:
        row = await _get(rid)
        if row["status"] != "pending":
            raise ApiError("rule_not_pending", 409, status=row["status"])
        v = await alert_rules.validate(row["rule"])
        if not v["ok"] or v["unverified"]:
            reason = "; ".join(v["errors"]) or "Prometheus unreachable: expression not verified"
            _audit(A.RULE_DEPLOY, request, target=rid, outcome="error", error=reason)
            raise ApiError("rule_invalid", 422, reason=reason)
        active = await asyncio.to_thread(alert_rules.active)
        ids = [r["id"] for r in active] + [rid]
        content = alert_rules.render([r["rule"] for r in active] + [row["rule"]])
        try:
            await alert_rules.write_and_reload(alert_rules.GENERATED_FILE, content)
        except Exception as e:  # noqa: BLE001
            _audit(A.RULE_DEPLOY, request, target=rid, outcome="error", error=str(e),
                   started=started, extra={"name": row["name"]})
            raise _write_error(e) from e
        await asyncio.to_thread(alert_rules.set_status, rid, "active", actor)
        version = await asyncio.to_thread(alert_rules.record_version, "approve", ids, content, actor,
                                          row["name"])
    _audit(A.RULE_DEPLOY, request, target=rid, started=started,
           extra={"name": row["name"], "version": version, "submitted_by": row["created_by"]})
    return {"ok": True, "status": "active", "version": version, "reloaded": True}


@router.post("/api/alert-rules/{rid}/reject")
async def reject(rid: str, request: Request) -> dict[str, Any]:
    _need_db()
    async with alert_rules.write_lock:  # or a running approve deploys what we just rejected
        row = await _get(rid)
        if row["status"] != "pending":
            raise ApiError("rule_not_pending", 409, status=row["status"])
        await asyncio.to_thread(alert_rules.set_status, rid, "rejected", _actor(request))
    _audit(A.RULE_REJECT, request, target=rid, extra={"name": row["name"]})
    return {"ok": True, "status": "rejected"}


@router.delete("/api/alert-rules/{rid}")
async def remove(rid: str, request: Request) -> dict[str, Any]:
    _need_db()
    started, actor = time.perf_counter(), _actor(request)
    async with alert_rules.write_lock:
        row = await _get(rid)
        if row["status"] != "active":
            raise ApiError("rule_not_active", 409, status=row["status"])
        rest = [r for r in await asyncio.to_thread(alert_rules.active) if r["id"] != rid]
        content = alert_rules.render([r["rule"] for r in rest])
        try:
            await alert_rules.write_and_reload(alert_rules.GENERATED_FILE, content)
        except Exception as e:  # noqa: BLE001
            _audit(A.RULE_REMOVE, request, target=rid, outcome="error", error=str(e))
            raise _write_error(e) from e
        await asyncio.to_thread(alert_rules.set_status, rid, "removed", actor)
        version = await asyncio.to_thread(alert_rules.record_version, "remove",
                                          [r["id"] for r in rest], content, actor, row["name"])
    _audit(A.RULE_REMOVE, request, target=rid, started=started,
           extra={"name": row["name"], "version": version})
    return {"ok": True, "status": "removed", "version": version}


@router.post("/api/alert-rules/rollback")
async def rollback(body: RollbackBody, request: Request) -> dict[str, Any]:
    _need_db()
    started, actor = time.perf_counter(), _actor(request)
    async with alert_rules.write_lock:
        target = await asyncio.to_thread(alert_rules.get_version, body.version)
        if target is None:
            raise ApiError("rule_version_not_found", 404, version=body.version)
        try:
            await alert_rules.write_and_reload(alert_rules.GENERATED_FILE, target["content"])
        except Exception as e:  # noqa: BLE001
            _audit(A.RULE_ROLLBACK, request, target=f"v{body.version}", outcome="error",
                   error=str(e))
            raise _write_error(e) from e
        ids = list(target["rule_ids"])
        await asyncio.to_thread(alert_rules.apply_active_set, ids, actor)
        version = await asyncio.to_thread(alert_rules.record_version, "rollback", ids,
                                          target["content"], actor, f"v{body.version}")
    _audit(A.RULE_ROLLBACK, request, target=f"v{body.version}", started=started,
           extra={"to_version": body.version, "new_version": version, "rule_ids": ids})
    return {"ok": True, "version": version, "active": ids}


# ───────────────────────────── rule pack ─────────────────────────────


@router.get("/api/rule-pack")
async def pack_status() -> dict[str, Any]:
    return await asyncio.to_thread(rule_pack.status)


@router.post("/api/rule-pack/install")
async def pack_install(request: Request) -> dict[str, Any]:
    started = time.perf_counter()
    async with alert_rules.write_lock:
        try:
            out = await rule_pack.install(_actor(request))
        except Exception as e:  # noqa: BLE001
            _audit(A.RULE_PACK_INSTALL, request, target=rule_pack.PACK, outcome="error", error=str(e))
            raise _write_error(e) from e
    _audit(A.RULE_PACK_INSTALL, request, target=rule_pack.PACK, started=started, extra=out)
    return out


@router.post("/api/rule-pack/uninstall")
async def pack_uninstall(request: Request) -> dict[str, Any]:
    async with alert_rules.write_lock:
        try:
            await rule_pack.uninstall()
        except Exception as e:  # noqa: BLE001
            _audit(A.RULE_PACK_UNINSTALL, request, target=rule_pack.PACK, outcome="error", error=str(e))
            raise _write_error(e) from e
    _audit(A.RULE_PACK_UNINSTALL, request, target=rule_pack.PACK)
    return {"installed": False}


@router.post("/api/rule-pack/toggle")
async def pack_toggle(body: ToggleBody, request: Request) -> dict[str, Any]:
    _need_db()
    async with alert_rules.write_lock:
        try:
            out = await rule_pack.toggle(body.key, body.enabled, _actor(request))
        except KeyError as e:
            raise ApiError("rule_pack_rule_not_found", 404, key=body.key) from e
        except Exception as e:  # noqa: BLE001
            _audit(A.RULE_PACK_TOGGLE, request, target=body.key, outcome="error", error=str(e),
                   extra={"enabled": body.enabled})
            raise _write_error(e) from e
    _audit(A.RULE_PACK_TOGGLE, request, target=body.key, extra={"enabled": body.enabled})
    return out
