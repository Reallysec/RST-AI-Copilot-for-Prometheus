# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""AI-core routes: NL→PromQL, execution, explain, investigation, metric dictionary.

Mounted in main.py with `app.include_router(aicore_router)`.

  POST /api/generate               NL → PromQL (validated against Prometheus, self-repaired)
  POST /api/generate/stream        same, SSE
  POST /api/execute                run a PromQL query object (instant / range)
  GET  /api/grafana-link           Grafana Explore URL for a PromQL expression
  POST /api/explain-series         explain one series
  POST /api/explain-result         explain a result set
  POST /api/suggest-angles         「再想几个角度」(SSE)
  POST /api/investigate-alert      root-cause investigation (agentic by default)
  POST /api/investigate-alert/stream
  GET  /api/metric-dictionary      content-pack dictionary (+ live presence with ?live=1)

The query object everywhere is {expr, type: instant|range, start?, end?, step?, time?}.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from . import (
    analysis_store, audit, conversation, corrections, editions, feature_unlock,
    grafana_link, llm_cost, metric_dict, output_lang, prom_client, response_cache, suggest_angles,
    user_state,
)
from . import license_state as ls
from .api_errors import ApiError
from .auth import current_user, is_admin
from .explain import explain_result, explain_series
from .investigate import investigate_alert
from .llm import generate_promql, generate_promql_stream, llm_available
from .prompts import prompt_version
from .schemas import (
    ExecuteRequest, ExplainResultRequest, ExplainSeriesRequest, GenerateRequest, GenerateResponse,
    InvestigateRequest, SuggestAnglesRequest,
)
from .validator import looks_like_write_request, normalize_promql, parse_duration_s, parse_time

logger = logging.getLogger("rst.aicore")

router = APIRouter(tags=["aicore"])
llm_post = llm_cost.marker(router)

_MAX_RESULT_SERIES = 500


def _owner(request: Request) -> str:
    return user_state.owner_for("history", current_user(request))


def _sse(payload: dict) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False, default=str) + "\n\n").encode("utf-8")


_SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
                "Connection": "keep-alive"}


def grafana_url_for(query: dict[str, Any] | None) -> str | None:
    if not query or not query.get("expr"):
        return None
    if query.get("type") == "range":
        try:
            return grafana_link.explore_url(query["expr"], start=parse_time(query.get("start")),
                                            end=parse_time(query.get("end")))
        except ValueError:
            pass
    return grafana_link.explore_url(query["expr"])


def _refusal() -> dict[str, Any]:
    return {"query": None, "confidence": "low", "validation_error": None, "repaired": 0,
            "provider": "guard", "kb_sources": [],
            "explanation": output_lang.t("这里只能查询指标，不能执行删除、修改、重启、静默等变更操作。",
                                         "This assistant only reads metrics; it cannot delete, change, "
                                         "restart or silence anything."),
            "confidence_reason": output_lang.t("问题是变更请求", "The question asks for a change")}


async def _prior_turns(conv_id: str | None, owner: str) -> tuple[list[dict], str | None]:
    if not conv_id:
        return [], None
    existing = await conversation.get(conv_id, owner=owner)
    if not existing:
        return [], None
    return conversation.turns_for_prompt(existing["turns"]), conv_id


def _capture_correction(question: str, prior: list[dict], request: Request) -> None:
    """「不对，上行口要看 ifAlias 含 UP-」mid-conversation → a KB fact (corrections.py).
    Admin only: KB text reaches every prompt. Lexical gate first, so an ordinary
    question costs no model call."""
    if not prior or not is_admin(request) or not corrections.looks_like_correction(question):
        return
    last = prior[-1]
    audit.fire_and_forget(corrections.capture(
        correction=question, owner=_owner(request), question=last.get("question"),
        promql=last.get("promql")))


def _audit_generate(request: Request, out: dict[str, Any], conv_id: str, prior: int,
                    start: float, stream: bool) -> None:
    audit.fire_and_forget(audit.write_event(
        "generate", index="prometheus", user=current_user(request),
        license_status=ls.get_state()["status"], prompt_version=prompt_version(),
        duration_ms=int((time.perf_counter() - start) * 1000),
        outcome="success" if out.get("query") and not out.get("validation_error") else "error",
        error=out.get("validation_error"),
        extra={"confidence": out.get("confidence"), "provider": out.get("provider"),
               "repaired": out.get("repaired"), "query_is_null": out.get("query") is None,
               "conversation_id": conv_id, "prior_turns_count": prior, "stream": stream,
               "usage": out.get("usage")},
    ))


def _cache_key(question: str) -> str | None:
    # Single-turn, model-backed answers only; the prompt version (incl. content
    # pack) and output language are part of the input.
    return response_cache.make_key("promql", question.strip(), prompt_version(), output_lang.current())


# ─────────────────────────── /api/generate ───────────────────────────


@llm_post("/api/generate", rpm_env="RST_RATELIMIT_GENERATE", rpm=30.0,
          response_model=GenerateResponse)
async def generate(req: GenerateRequest, request: Request):
    start = time.perf_counter()
    owner = _owner(request)
    prior, in_conv = await _prior_turns(req.conversation_id, owner)
    conv_id, turn_id = await conversation.open_turn(in_conv, {"question": req.question}, owner=owner)
    _capture_correction(req.question, prior, request)

    key = _cache_key(req.question) if not prior and llm_available() else None
    out = response_cache.get(key) if key else None
    try:
        if looks_like_write_request(req.question):
            out = _refusal()
        elif out is None:
            out = await generate_promql(req.question, prior_turns=prior, reasoning=req.reasoning)
            if key and out.get("query") and not out.get("validation_error"):
                response_cache.set(key, out)
    except Exception as e:  # noqa: BLE001
        await conversation.settle_turn(conv_id, turn_id, conversation.TURN_FAILED,
                                       {"error": {"code": "llm_generation_failed",
                                                  "message": str(e)[:300]}}, owner=owner)
        raise ApiError("llm_generation_failed", 500, reason=e)

    ok = out.get("query") is not None and not out.get("validation_error")
    await conversation.settle_turn(
        conv_id, turn_id, conversation.TURN_DONE if ok else conversation.TURN_FAILED,
        {"promql": out.get("query"), "explanation": out.get("explanation")} if ok else
        {"error": {"code": "promql_invalid" if out.get("validation_error") else "no_query",
                   "message": out.get("validation_error") or out.get("explanation") or ""}},
        owner=owner)
    _audit_generate(request, out, conv_id, len(prior), start, stream=False)
    return GenerateResponse(**{k: v for k, v in out.items() if k in GenerateResponse.model_fields},
                            grafana_url=grafana_url_for(out.get("query")),
                            prompt_version=prompt_version(), conversation_id=conv_id)


@llm_post("/api/generate/stream")
async def generate_stream(req: GenerateRequest, request: Request):
    """SSE frames: meta → (thinking|chunk)* → done | error. `done` carries the
    same fields as /api/generate's response."""
    start = time.perf_counter()
    owner = _owner(request)
    prior, in_conv = await _prior_turns(req.conversation_id, owner)
    conv_id, turn_id = await conversation.open_turn(in_conv, {"question": req.question}, owner=owner)
    _capture_correction(req.question, prior, request)

    async def settle(status: str, fields: dict | None = None) -> None:
        try:
            await asyncio.shield(conversation.settle_turn(conv_id, turn_id, status, fields, owner=owner))
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            logger.warning("conversation_settle_failed", exc_info=True)

    async def events():
        settled = False
        yield _sse({"type": "meta", "conversation_id": conv_id, "turn_id": turn_id,
                    "prompt_version": prompt_version(),
                    "provider": "llm" if llm_available() else "heuristic"})
        try:
            if looks_like_write_request(req.question):
                gen = _single(_refusal())
            else:
                gen = generate_promql_stream(req.question, prior_turns=prior, reasoning=req.reasoning)
            async for ev in gen:
                if ev["type"] == "done":
                    ok = ev.get("query") is not None and not ev.get("validation_error")
                    await settle(conversation.TURN_DONE if ok else conversation.TURN_FAILED,
                                 {"promql": ev.get("query"), "explanation": ev.get("explanation")} if ok else
                                 {"error": {"code": "promql_invalid" if ev.get("validation_error") else "no_query",
                                            "message": ev.get("validation_error") or ev.get("explanation") or ""}})
                    settled = True
                    _audit_generate(request, ev, conv_id, len(prior), start, stream=True)
                    yield _sse({**ev, "grafana_url": grafana_url_for(ev.get("query")),
                                "conversation_id": conv_id, "prompt_version": prompt_version(),
                                "duration_ms": int((time.perf_counter() - start) * 1000)})
                elif ev["type"] == "error":
                    await settle(conversation.TURN_FAILED, {"error": {
                        "code": ev.get("code") or "llm_generation_failed",
                        "message": str(ev.get("message") or "")[:300]}})
                    settled = True
                    yield _sse(ev)
                else:
                    yield _sse(ev)
        except (GeneratorExit, asyncio.CancelledError):
            if not settled:
                await settle(conversation.TURN_ABORTED)
                settled = True
            raise
        except Exception as e:  # noqa: BLE001
            await settle(conversation.TURN_FAILED, {"error": {"code": "llm_generation_failed",
                                                              "message": str(e)[:300]}})
            settled = True
            yield _sse({"type": "error", "message": str(e)})
        finally:
            if not settled:
                await settle(conversation.TURN_ABORTED)

    return StreamingResponse(events(), media_type="text/event-stream", headers=_SSE_HEADERS)


async def _single(done: dict[str, Any]):
    yield {"type": "done", **done}


# ─────────────────────────── /api/execute ───────────────────────────


@llm_post("/api/execute", rpm_env="RST_RATELIMIT_EXECUTE", rpm=60.0)
async def execute(req: ExecuteRequest, request: Request):
    start = time.perf_counter()
    try:
        q = normalize_promql(req.query)
    except ValueError as e:
        raise ApiError("promql_invalid", reason=e)
    try:
        if q["type"] == "range":
            s, e = parse_time(q["start"]), parse_time(q["end"])
            data = await prom_client.query_range(q["expr"], s, e, parse_duration_s(q["step"]))
        else:
            data = await prom_client.query(q["expr"], time=parse_time(q.get("time")) if q.get("time") else None)
    except prom_client.SourceUnreachable as e:
        raise ApiError("prometheus_unreachable", 502, reason=e)
    except prom_client.SourceError as e:
        raise ApiError("prometheus_query_failed", 400, reason=e)
    result = data.get("result")
    rtype = data.get("resultType")
    if rtype in ("scalar", "string"):
        result = [{"metric": {}, "value": result}]
    result = result or []
    duration_ms = int((time.perf_counter() - start) * 1000)
    if req.conversation_id and req.turn_id:
        try:
            await conversation.remember_executed_query(
                req.conversation_id, req.turn_id, q, _owner(request))
        except Exception:  # noqa: BLE001 — the chart already ran; history is best-effort
            logger.warning("remember_executed_query_failed", exc_info=True)
    audit.fire_and_forget(audit.write_event(
        "execute", index="prometheus", user=current_user(request), duration_ms=duration_ms,
        extra={"expr": q["expr"][:500], "type": q["type"], "series": len(result),
               "edited": req.question is None}))
    return {"query": q, "resultType": rtype, "result": result[:_MAX_RESULT_SERIES],
            "series_count": len(result), "truncated": len(result) > _MAX_RESULT_SERIES,
            "took_ms": duration_ms, "grafana_url": grafana_url_for(q)}


@router.get("/api/grafana-link")
async def grafana_link_endpoint(expr: str = Query(..., max_length=4000),
                                type: str = "instant", start: str | None = None,  # noqa: A002
                                end: str | None = None):
    return {"url": grafana_url_for({"expr": expr, "type": type, "start": start, "end": end}),
            "configured": grafana_link.enabled()}


# ─────────────────────────── explain ───────────────────────────


@llm_post("/api/explain-series", rpm_env="RST_RATELIMIT_EXPLAIN_LOG", rpm=30.0)
async def explain_series_endpoint(req: ExplainSeriesRequest, request: Request):
    if not req.series:
        raise ApiError("doc_empty")
    start = time.perf_counter()
    try:
        result = await explain_series(req.series)
    except Exception as e:  # noqa: BLE001
        raise ApiError("explain_result_failed", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "explain_series", user=current_user(request), license_status=ls.get_state()["status"],
        duration_ms=int((time.perf_counter() - start) * 1000),
        extra={"severity": result.get("severity"), "confidence": result.get("confidence"),
               "degraded": result.get("degraded")}))
    return result


@llm_post("/api/explain-result", rpm_env="RST_RATELIMIT_EXPLAIN_RESULT", rpm=30.0)
async def explain_result_endpoint(req: ExplainResultRequest, request: Request):
    if not req.query or not req.query.get("expr"):
        raise ApiError("dsl_empty")
    start = time.perf_counter()
    try:
        result = await explain_result(req.question, req.query, req.result, req.total)
    except Exception as e:  # noqa: BLE001
        raise ApiError("explain_result_failed", 500, reason=e)
    audit.fire_and_forget(analysis_store.record(
        "result_explain", {**result, "question": req.question}, owner=_owner(request)))
    audit.fire_and_forget(audit.write_event(
        "explain_result", user=current_user(request), license_status=ls.get_state()["status"],
        duration_ms=int((time.perf_counter() - start) * 1000),
        extra={"severity": result.get("severity"), "confidence": result.get("confidence"),
               "series": len(req.result), "degraded": result.get("degraded")}))
    return result


@llm_post("/api/suggest-angles", rpm_env="RST_RATELIMIT_SUGGEST_ANGLES", rpm=30.0)
async def suggest_angles_endpoint(req: SuggestAnglesRequest):
    hints = req.indices or [e["name"] for e in metric_dict.relevant(req.question, limit=20)]

    async def events():
        yield b": connected\n\n"
        try:
            async for text in suggest_angles.suggest(req.question, hints, req.existing, req.lang):
                yield _sse({"type": "angle", "text": text})
            yield _sse({"type": "done"})
        except Exception as e:  # noqa: BLE001
            logger.warning("suggest_angles failed: %s", e)
            yield _sse({"type": "error",
                        "message": ApiError("suggest_angles_failed", 500, reason=e).detail})

    return StreamingResponse(events(), media_type="text/event-stream", headers=_SSE_HEADERS)


# ─────────────────────────── investigation ───────────────────────────


def _check_investigation(req: InvestigateRequest) -> None:
    if not req.alert:
        raise ApiError("alert_empty")


async def _investigate(req: InvestigateRequest, progress=None) -> tuple[dict[str, Any], bool]:
    # Multi-round investigation is Enterprise; without it the same endpoint answers
    # with the single-round one, never a 403.
    ee = feature_unlock.load_ee("agentic_investigate")
    agentic = (ee is not None and ee.agentic_enabled()
               and feature_unlock.entitled(editions.AGENTIC_INVESTIGATION))
    if agentic:
        r = await ee.agentic_investigate_alert(
            req.alert, window_minutes=req.window_minutes, progress=progress, reasoning=req.reasoning)
    else:
        r = await investigate_alert(req.alert, window_minutes=req.window_minutes,
                                    progress=progress, reasoning=req.reasoning)
    return r, agentic


def _record_investigation(req: InvestigateRequest, request: Request, result: dict[str, Any],
                          agentic: bool, start: float) -> None:
    if "alert_type" in result:
        result["alert_type"] = output_lang.label(result["alert_type"])
    audit.fire_and_forget(audit.write_event(
        "investigate_alert", index="prometheus", user=current_user(request),
        license_status=ls.get_state()["status"],
        duration_ms=int((time.perf_counter() - start) * 1000),
        extra={"alert_type": result.get("alert_type"), "severity": result.get("severity"),
               "is_likely_fp": result.get("is_likely_false_positive"),
               "agentic": agentic, "steps": result.get("agentic_steps"),
               "evidence_queries": len(result.get("evidence") or []),
               "kb_sources": len(result.get("kb_sources") or []),
               "degraded": result.get("degraded")}))
    audit.fire_and_forget(analysis_store.record("investigation", result, owner=_owner(request)))


@llm_post("/api/investigate-alert", rpm_env="RST_RATELIMIT_INVESTIGATE", rpm=30.0)
async def investigate_alert_endpoint(req: InvestigateRequest, request: Request):
    """Body: {alert: {labels, annotations, startsAt, generatorURL} | flat labels,
    window_minutes?, reasoning?}. Called by the alerts stream's pages too."""
    _check_investigation(req)
    start = time.perf_counter()
    try:
        result, agentic = await _investigate(req)
    except Exception as e:  # noqa: BLE001
        raise ApiError("investigation_failed", 500, reason=e)
    _record_investigation(req, request, result, agentic, start)
    return result


@llm_post("/api/investigate-alert/stream")
async def investigate_alert_stream(req: InvestigateRequest, request: Request):
    """SSE: `stage` events per pipeline step, then one `result` (same payload as
    the blocking endpoint) or `error`."""
    _check_investigation(req)
    start = time.perf_counter()
    queue: asyncio.Queue = asyncio.Queue()

    async def progress(evt: dict) -> None:
        await queue.put(evt)

    async def run() -> None:
        try:
            result, agentic = await _investigate(req, progress)
        except Exception as e:  # noqa: BLE001
            await queue.put({"type": "error", "message": f"Investigation failed: {e}"})
            return
        _record_investigation(req, request, result, agentic, start)
        await queue.put({"type": "result", "result": result})

    async def events():
        task = asyncio.create_task(run())
        try:
            yield b": connected\n\n"
            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield b": ping\n\n"
                    continue
                yield _sse(evt)
                if evt.get("type") in ("result", "error"):
                    break
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(events(), media_type="text/event-stream", headers=_SSE_HEADERS)


# ─────────────────────────── metric dictionary ───────────────────────────


@router.get("/api/metric-dictionary")
async def metric_dictionary(live: bool = False):
    """Content-pack dictionary. `live=1` adds per-metric series counts from
    Prometheus (`present`), and `reachable`."""
    try:
        entries = metric_dict.entries()
        out: dict[str, Any] = {
            "entries": entries, "vendors": metric_dict.vendors(),
            "files": metric_dict.data()["files"], "recording_rules": metric_dict.recording_rules(),
        }
    except Exception as e:  # noqa: BLE001
        raise ApiError("metric_dict_failed", 500, reason=e)
    if live:
        names = [e["name"] for e in entries] + [r["name"] for r in out["recording_rules"]]
        out["live"] = await metric_dict.live_presence(names)
    return out
