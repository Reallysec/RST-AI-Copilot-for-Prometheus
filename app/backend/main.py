# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import audit, db, editions, feature_unlock
from . import feedback_store
from . import audit_actions as A
from . import analysis_store
from . import metrics
from . import conversation
from . import user_state
from . import preflight
from . import field_masking
from . import heartbeat
from . import license_state as ls
from . import embeddings
from . import rag
from . import llm_router
from . import llm_cost
from . import output_lang
from . import reports as gw_reports
from . import settings as gw_settings
from .notify import outbox as notify_outbox
from .notify_routes import router as notify_router
from .alerts import sync as alert_sync
from .alerts_routes import router as alerts_router
from .silences_routes import router as silences_router
from .triage_routes import router as triage_router
from .alert_rules_routes import router as alert_rules_router

# Overlay settings.yml onto os.environ before any module reads from env.
gw_settings.apply_overlay()
from .platform_ops_routes import router as platform_ops_router
from .network.routes import router as network_router
from .network import discovery as network_discovery
from .rag_endpoints import router as rag_router
from .aicore_routes import router as aicore_router
from . import corrections
from .auth import (
    SharedSecretMiddleware,
    client_ip_from_request,
    constant_time_eq,
    current_user,
    effective_role,
    is_admin,
    require_admin,
    sso_enabled,
)
from . import session_auth, session_store, user_db
from .csrf import OriginCheckMiddleware
from .logging_config import configure_logging
from . import content_store
from . import release_history
from . import release_store
from .signed_token import SignedTokenError
from .rate_limit import RateLimitMiddleware
from .api_errors import ApiError, error_body
from .schemas import (
    FeedbackRequest,
    IncidentReportRequest,
    LLMProvidersSaveRequest,
    LoginRequest,
    PasswordChangeRequest,
    UserCreateRequest,
    UserUpdateRequest,
    EmbeddingSaveRequest,
    EmbeddingTestRequest,
    ReportRequest,
)
from fastapi import Request


configure_logging()
logger = logging.getLogger("rst.api")



@asynccontextmanager
async def lifespan(app: FastAPI):
    # License subsystem bootstrap — defensive: a license failure must degrade to
    # invalid/unactivated (handled by ls internals), never crash the gateway.
    try:
        await ls.initial_load()
    except Exception:  # noqa: BLE001
        logger.exception("license_initial_load_failed")
    # Before anything slow: a version that changed since the last start is an update.
    release_history.note_start()
    heartbeat.start()
    # User table: create it and seed the first administrator from the
    # environment. No-op without RST_USER_DB_URL. A failure here (database not
    # up yet) must not take the gateway down: /healthz and the license
    # endpoints stay reachable so the operator can see what is wrong. Logins
    # fail while the database is unreachable, which is the safe direction —
    # the alternative is a gateway that decides everyone is an admin.
    # PostgreSQL migrations first: the user table and every core store live
    # there. Never raises — see db.init.
    await asyncio.to_thread(db.init)
    try:
        user_db.init()
    except Exception:  # noqa: BLE001
        logger.warning("user_db_init_failed", exc_info=True)
    # Production-readiness preflight (posture, database, data sources). Loud
    # warnings only — never blocks startup.
    try:
        await preflight.run()
    except Exception:  # noqa: BLE001
        logger.warning("preflight_failed", exc_info=True)
    try:
        # 上次跑着跑着挂了会留下永远 pending 的轮次；起来先收一遍。
        await conversation.reap_stale()
    except Exception:  # noqa: BLE001
        logger.warning("conversation_reap_failed", exc_info=True)
    # Delivery outbox worker (PostgreSQL) and the scheduled-report loop; both
    # idle until a target / schedule is configured.
    notify_outbox.start()
    report_scheduler = feature_unlock.load_ee("report_scheduler")
    if report_scheduler is not None:
        report_scheduler.start()
    elif os.environ.get("RST_REPORT_SCHEDULE", "").strip():
        logger.warning("RST_REPORT_SCHEDULE is set but scheduled reports are an "
                       "Enterprise feature, not included in this build; ignored")
    network_discovery.start()  # hourly auto-discovery (D14), RST_DISCOVERY_INTERVAL_SECONDS
    # Alertmanager poll → alert history + SSE (RST_ALERTS_POLL_S, default 15 s).
    alert_sync.start()
    yield
    try:
        await alert_sync.stop()
        await notify_outbox.stop()
        if report_scheduler is not None:
            await report_scheduler.stop()
        await network_discovery.stop()
        await heartbeat.stop()
    finally:
        db.close()  # a failed stop() must not leave the pool to the GC at shutdown


# No /docs, /redoc or /openapi.json: they are outside the login gate, and /docs loads
# scripts from a CDN into the product's own origin.
app = FastAPI(title="RST AI Copilot for Prometheus", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)

# 会花掉一次 LLM 调用的路由用 @llm_post 而不是 @app.post 声明：额度闸和限流桶
# 都从这份登记读（见 llm_cost.py），不再靠两张手工维护的枚举表。
llm_post = llm_cost.marker(app)


@app.exception_handler(ApiError)
async def _api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    """把错误码和参数带进响应体。

    不装这个 handler 的话 FastAPI 会按普通 HTTPException 处理，只回 detail ——
    错误码原地丢失，前端又只剩中文可显示。
    """
    return JSONResponse(
        status_code=exc.status_code, content=error_body(exc), headers=exc.headers
    )


# Middleware execution order (CORS outermost → handler):
#   request → CORS → OriginCheck → RateLimit → SharedSecret → handler
# add_middleware inserts at position 0, so add inner-first.
#
# OriginCheck sits outside RateLimit so a cross-site flood is rejected before it
# can spend the operator's own per-IP budget.
app.add_middleware(SharedSecretMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(OriginCheckMiddleware)


# 请求体上限。没有它，/api/auth/login 这类免认证入口收多大的 JSON 就解析多大，
# 一个人就能把网关的内存吃光。最大的正经上传是资产/身份 CSV（csv_import 上限
# 2 MB，JSON 转义后最多翻倍）、知识库文档和内容包 token（都是几百 KB 量级），
# 16 MiB 留了足够余量。Caddyfile 里的 request_body 是同一个数，网关这道是给
# 直连 8000 端口的情况兜底。
MAX_REQUEST_BODY_BYTES = 16 * 1024 * 1024


class BodySizeLimitMiddleware:
    """纯 ASGI：Content-Length 超限直接 413；chunked 没有长度，先读进来数着，
    超限 413，否则原样回放给后面的应用。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        too_big = lambda: JSONResponse(  # noqa: E731
            status_code=413,
            content=error_body(ApiError("body_too_large", 413, limit=MAX_REQUEST_BODY_BYTES)),
        )
        length = headers.get(b"content-length")
        if length is not None:
            if length.isdigit() and int(length) > MAX_REQUEST_BODY_BYTES:
                return await too_big()(scope, receive, send)
            return await self.app(scope, receive, send)
        if b"transfer-encoding" not in headers:
            return await self.app(scope, receive, send)
        buffered, total = [], 0
        while True:
            msg = await receive()
            buffered.append(msg)
            if msg["type"] != "http.request":
                break
            total += len(msg.get("body", b""))
            if total > MAX_REQUEST_BODY_BYTES:
                return await too_big()(scope, receive, send)
            if not msg.get("more_body"):
                break

        async def replay():
            return buffered.pop(0) if buffered else await receive()

        return await self.app(scope, replay, send)


# 最外层：超限的请求连限流计数都不配占。
app.add_middleware(BodySizeLimitMiddleware)
# CORS: default deny. The SPA is served by this gateway and dev goes through
# Vite's proxy, so both are same-origin and need no CORS at all — `*` was
# granting every site on the internet read access to responses this gateway
# produces. Set RST_CORS_ORIGINS (comma-separated) only for a genuinely
# separate front-end host.
#
# Credentials stay off: with the session cookie now carrying auth, allowing
# them alongside a wildcard would be the difference between "another site can
# call the API anonymously" and "another site can call it AS the logged-in
# operator".
_cors_origins = [o.strip() for o in os.environ.get("RST_CORS_ORIGINS", "").split(",") if o.strip()]
if _cors_origins:
    if "*" in _cors_origins:
        logger.warning(
            "cors_wildcard — RST_CORS_ORIGINS contains '*', so any site can read "
            "this gateway's responses. Name the front-end origins instead."
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=False,
    )


# ─────────────────────────── Metrics (P1-A) ───────────────────────────
# Prometheus scrape target. The middleware records request count + latency
# keyed on the matched route TEMPLATE (not the raw path) so id-bearing URLs
# like /api/conversations/{id} don't blow up label cardinality.


@app.middleware("http")
async def _record_metrics(request: Request, call_next):
    start = time.perf_counter()
    # Stash the client IP so audit events — written as fire-and-forget tasks
    # that inherit this context — can record who/where.
    audit.set_request_ip(client_ip_from_request(request))
    # Same mechanism for the model's output language (see output_lang).
    output_lang.set_for_request(request.cookies.get(output_lang.COOKIE))
    # A handler raising a bare (non-HTTP) exception would otherwise skip the
    # counters below, so unhandled 500s never appear in rst_http_requests_total
    # {status=~"5.."} — the exact series operators alert on. Record a 500 for the
    # raising path, then re-raise so the framework still returns its 500 response.
    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception:
        route = request.scope.get("route")
        path = getattr(route, "path", None) or "<unmatched>"
        if path != "/metrics":
            metrics.http_requests.labels(request.method, path, "500").inc()
            metrics.http_latency.labels(request.method, path).observe(
                time.perf_counter() - start
            )
        raise
    route = request.scope.get("route")
    path = getattr(route, "path", None) or "<unmatched>"
    if path != "/metrics":  # don't self-instrument the scrape
        metrics.http_requests.labels(
            request.method, path, str(status_code)
        ).inc()
        metrics.http_latency.labels(request.method, path).observe(
            time.perf_counter() - start
        )
    return response


def _metrics_scrape_allowed(request: Request) -> bool:
    """未配 RST_METRICS_TOKEN 时只放行容器网络内的直连抓取；配了就必须带对。

    以前未配就一律放行，而 Caddyfile 把 /metrics 免认证转给网关 —— 默认部署
    等于把路由用量和许可状态公开在 443 上（2026-10-02 审计）。经 Caddy 进来的
    请求一定带 X-Forwarded-For，同网络里的 Prometheus 直连 gateway:8000 不带。"""
    token = os.environ.get("RST_METRICS_TOKEN", "").strip()
    if not token:
        return "x-forwarded-for" not in request.headers
    provided = request.headers.get("x-rst-metrics-token", "")
    if not provided:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()
    if constant_time_eq(provided, token):
        return True
    admin = os.environ.get("RST_ADMIN_TOKEN", "").strip()
    return bool(admin) and constant_time_eq(request.headers.get("X-RST-Admin-Token", ""), admin)


@app.get("/metrics")
def metrics_endpoint(request: Request):
    """Prometheus scrape endpoint.

    不在 /api/* 下面，所以共享密钥闸和登录闸都不管它 —— 客户的 Prometheus 在内网
    直接抓。这在有 Caddy 挡在前面的部署上没问题，但本产品也发不挂 Caddy 的局域网
    形态，那时它就是个谁都能读的口子（路由使用量 + license 状态）。

    设了 RST_METRICS_TOKEN 就要求带上（`Authorization: Bearer <token>` 或
    `X-RST-Metrics-Token`），RST_ADMIN_TOKEN 同样认 —— 运维手上本来就有它。
    两个都不设时维持原状：Prometheus 的配置不用改，升级不会突然抓不到。
    """
    if not _metrics_scrape_allowed(request):
        # 抓取端是 Prometheus，不是人：401 不带 WWW-Authenticate 的话，客户端只知道
        # 被拒了、不知道该带什么。正文里的中文是给翻日志的运维看的。
        raise ApiError(
            "metrics_token_required", 401,
            headers={"WWW-Authenticate": 'Bearer realm="rst-metrics"'},
        )
    status = ls.get_state().get("status")
    metrics.license_usable.set(
        1.0 if status in (ls.STATUS_VALID, ls.STATUS_EXPIRING, ls.STATUS_GRACE)
        else 0.0
    )
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ─────────────────────────── Helpers ───────────────────────────


# ─────────────── /api/investigate-alert/notify (推送结论) ───────────────


@app.post("/api/investigate-alert/notify")
async def investigate_alert_notify(request: Request):
    """Push an investigation conclusion to targets subscribed to AI findings
    (notify outbox; masked on egress). Returns how many targets it reached
    (0 = none subscribed at this severity)."""
    body = await request.json()
    inv = body.get("investigation") if isinstance(body, dict) else None
    if not isinstance(inv, dict) or not inv:
        raise ApiError("investigation_empty")
    from .notify import outbox
    ref = f"investigate:{int(time.time() * 1000)}"
    try:
        n = await outbox.dispatch_finding(inv, ref)
    except Exception as e:
        raise ApiError("push_failed", 500, reason=e)
    audit.fire_and_forget(audit.write_event(A.NOTIFY_SEND, user=current_user(request),
                                            extra={"ref": ref, "dispatched": n}))
    return {"dispatched": n}


# ─────────────── /api/report/to-feishu (报告转发飞书) ───────────────


@app.post("/api/report/to-feishu")
async def report_to_feishu(request: Request):
    """Publish an investigation REPORT: optionally as a Feishu cloud Docs page
    (full report), and as a message to every target subscribed to AI findings
    (Feishu gets a card linking the doc; other channels get the summary + link,
    email the full text). Either half degrades to an error string."""
    body = await request.json()
    if not isinstance(body, dict):
        raise ApiError("body_not_object")
    title = str(body.get("title") or output_lang.t("调查报告", "Investigation report"))
    markdown = str(body.get("markdown") or "")
    if not markdown.strip():
        raise ApiError("markdown_empty")
    # Egress boundary: IPs, credentials, emails and phone numbers are masked like in
    # every other notification. Device names stay: the readers are the operators, and a
    # report that does not name the device is of no use to them.
    from .field_masking import mask_text
    title = mask_text(title)
    markdown = mask_text(markdown)
    to_doc = bool(body.get("to_doc", True))
    to_group = bool(body.get("to_group", True))
    severity = str(body.get("severity") or "warning")

    from .notify import channels, config, feishu, feishu_docs, outbox
    from .notify.payload import Payload
    result: dict[str, Any] = {"doc_url": None, "dispatched": 0, "errors": []}

    doc_url = None
    if to_doc:
        try:
            doc_url = await feishu_docs.create_report_doc(title, markdown)
            result["doc_url"] = doc_url
        except Exception as e:  # noqa: BLE001
            result["errors"].append(output_lang.t(f"云文档：{e}", f"Cloud doc: {e}"))

    if to_group:
        targets = await config.targets_for_finding(severity)
        if not targets:
            result["errors"].append(output_lang.t(
                "群消息：没有订阅 AI 调查结论的投递目标（在 通知 页配置）",
                "Group message: no target subscribed to AI findings (set one on the Notifications page)",
            ))
        else:
            base_url = (os.environ.get("RST_PUBLIC_BASE_URL") or "").strip()
            link = doc_url or (f"{base_url.rstrip('/')}/v2/analysis" if base_url else "")
            event = Payload(kind="finding", subject=title, severity=severity if severity in ("critical", "warning") else "warning",
                            heading=output_lang.t(f"调查报告 · {title}", f"Investigation report · {title}"),
                            fields=((output_lang.t("说明", "Note"), output_lang.t(
                                "已生成完整调查报告，点击链接查看全文。", "The full investigation report is ready; open the link.")),),
                            body_md=markdown, link=link, untrusted=True)
            ref = f"invreport:{int(time.time() * 1000)}"
            for t in targets:
                body_out = (feishu.render_report_link_card(title, severity, doc_url, base_url=base_url)
                            if t.get("channel") == "feishu" else channels.render(t.get("channel"), event))
                try:
                    if await outbox.enqueue("finding", ref, t, body_out):
                        result["dispatched"] += 1
                except Exception as e:  # noqa: BLE001
                    result["errors"].append(output_lang.t(f"群消息（{t.get('name', '?')}）：{e}",
                                                          f"Group message ({t.get('name', '?')}): {e}"))
    audit.fire_and_forget(audit.write_event(A.NOTIFY_SEND, user=current_user(request),
                                            extra={"kind": "investigation_report", "doc": bool(result["doc_url"]), "dispatched": result["dispatched"]}))
    return result


# ─────────────────────────── /api/report/incident (v1.0.3) ───────────────────────────


@llm_post("/api/report/incident", rpm_env="RST_RATELIMIT_REPORT_INCIDENT", rpm=6.0)
async def incident_report_endpoint(req: IncidentReportRequest, request: Request):
    if not ls.premium_entitled(editions.INCIDENT_REPORT):
        raise ApiError("incident_report_needs_enterprise", 403)
    # The investigation is the heavy LLM call and the caller already has it.
    if not req.investigation:
        raise ApiError("incident_input_required")
    user = current_user(request)
    start = time.perf_counter()
    try:
        result = await feature_unlock.load_ee("incident_report").generate_incident_report(
            alert=req.alert or {},
            investigation=req.investigation,
            include_evidence=req.include_evidence,
            evidence_limit=req.evidence_limit,
        )
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    except Exception as e:
        raise ApiError("incident_report_failed", 500, reason=e)
    duration_ms = int((time.perf_counter() - start) * 1000)
    license_status = ls.get_state()["status"]
    inv = result.get("investigation") or {}
    logger.info(
        "incident_report",
        extra={
            "index": req.index,
            "alert_id": req.alert_id,
            "alert_type": inv.get("alert_type"),
            "severity": inv.get("severity"),
            "evidence_count": result.get("evidence_count"),
            "markdown_chars": len(result.get("markdown") or ""),
            "duration_ms": duration_ms,
            "license_status": license_status,
            "user": user,
        },
    )
    audit.fire_and_forget(audit.write_event(
        "incident_report",
        index=req.index,
        user=user,
        license_status=license_status,
        duration_ms=duration_ms,
        extra={
            "alert_id": req.alert_id,
            "alert_type": inv.get("alert_type"),
            "severity": inv.get("severity"),
            "evidence_count": result.get("evidence_count"),
            "markdown_chars": len(result.get("markdown") or ""),
        },
    ))
    return result


# ─────────────────────────── Conversations ───────────────────────────


def _conv_owner(request: Request) -> str:
    """Owner bucket for a conversation: the SSO user, or a shared default in
    demo/single-user mode (no SSO). Conversations are personal state."""
    return user_state.owner_for("history", current_user(request))


@app.get("/api/conversations/{conv_id}")
async def get_conversation_endpoint(conv_id: str, request: Request):
    entry = await conversation.get(conv_id, owner=_conv_owner(request))
    if not entry:
        raise ApiError("conversation_not_found", 404)
    return entry


@app.delete("/api/conversations/{conv_id}")
async def delete_conversation_endpoint(conv_id: str, request: Request):
    deleted = await conversation.delete(conv_id, owner=_conv_owner(request))
    if not deleted:
        # Missing or owned by someone else — 404 (matches GET) instead of a
        # 200 {ok:false} that a client has to special-case.
        raise ApiError("conversation_not_found", 404)
    return {"ok": True}


# ─────────────────────────── Analysis archive ───────────────────────────


@app.get("/api/analysis")
async def analysis_list_endpoint(
    request: Request,
    kind: str | None = None,
    limit: int = 30,
    before: float | None = None,
    q: str | None = None,
    since: float | None = None,
):
    limit = max(1, min(limit, 100))
    return await analysis_store.list_records(
        kind, limit, before, owner=_conv_owner(request), q=q, since=since
    )


@app.get("/api/analysis/{rec_id}")
async def analysis_detail_endpoint(rec_id: str, request: Request):
    rec = await analysis_store.get_record(rec_id, owner=_conv_owner(request))
    if not rec:
        raise ApiError("analysis_record_not_found", 404)
    return rec


def _audit_admin(request: Request, action: str, target: str | None = None,
                 outcome: str = "success", error: str | None = None) -> None:
    """Audit a platform write (users, license, AI settings…) as the caller."""
    audit.fire_and_forget(audit.write_event(
        action, index=target, user=current_user(request), outcome=outcome, error=error))


# ─────────────────────────── /api/feedback ───────────────────────────


@app.post("/api/feedback")
async def feedback(req: FeedbackRequest, request: Request):
    if not req.correct:
        # The comment box next to the thumbs-down is where a correction gets
        # typed in full ("event_type=7 才是转账失败"). It used to dead-end in
        # failed_cases.yaml, which only we ever read.
        if req.comment and req.comment.strip() and is_admin(request):
            audit.fire_and_forget(corrections.capture(
                correction=req.comment,
                owner=_conv_owner(request),
                question=req.question,
                promql=req.promql,
                # Skip the lexical gate: the analyst pressed 👎 and was asked
                # what was wrong, so "转账失败对应 event_type=7" with no "不对"
                # in it is still a correction. Whether it is worth keeping is
                # the distiller's call, not the gate's.
                gated=False,
            ))
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "question": req.question,
        "promql": req.promql,
        "correct": req.correct,
        "comment": req.comment,
        "suggested_promql": req.suggested_promql,
        "prompt_version": req.prompt_version,
        "promql_was_edited": req.promql_was_edited,
    }
    if req.correct and not req.comment and req.suggested_promql is None:
        logger.info(
            "feedback_positive",
            extra={"prompt_version": req.prompt_version},
        )
        return {"status": "logged"}

    await feedback_store.add_failed_case(record, owner=_conv_owner(request))

    logger.info(
        "feedback_correction" if req.correct else "feedback_negative",
        extra={
            "prompt_version": req.prompt_version,
            "has_comment": bool(req.comment),
            "has_suggested": req.suggested_promql is not None,
            "promql_was_edited": bool(req.promql_was_edited),
        },
    )
    return {"status": "saved"}


# ─────────────────────────── Health ───────────────────────────


@app.get("/healthz")
@app.get("/api/health")
async def healthz():
    """Liveness probe — most LB / ingress controllers default to /api/health
    or /health, so we accept both paths for the same payload."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    """Ready = the database answers and Prometheus is reachable.

    `prometheus_configured` separates "never set up" from "set up but down",
    which the UI treats differently (setup dialog vs banner); it is reported on
    both branches because a fresh install is exactly when this answers 503.
    Unauthenticated and outside the licence gate.
    """
    pre = await preflight.probe()
    body = {"prometheus_configured": pre["prometheus"] != "unconfigured", **pre}
    if pre["db"] == "unreachable" or pre["prometheus"] != "ok":
        raise HTTPException(status_code=503, detail={"status": "not_ready", **body})
    return {"status": "ready", **body}


# ─────────────────────────── License ───────────────────────────


@app.get("/api/license/status")
async def license_status():
    # edition / entitled are what the UI locks on; it reads them, never derives them.
    entitled = {f: ls.premium_entitled(f) for f in editions.ENTERPRISE_FEATURES}
    return {**ls.get_state(), "edition": ls.edition(), "entitled": entitled,
            "can_activate": feature_unlock.EE_INSTALLED}


# Activation and the host identity a license binds to; the open source build has neither.
if (_license_routes := feature_unlock.load_ee("license_routes")) is not None:
    app.include_router(_license_routes.router)


# ─────────────────────────── /api/me (SSO identity) ───────────────────────────


@app.get("/api/me")
async def whoami(request: Request):
    """Current end-user identity + whether this user has admin privilege.
    The SPA uses `is_admin` to show/hide admin UI (Provider / Settings save)
    without having to wait for a 403 round-trip."""
    # `current_user()` now answers under password login too, so the display-only
    # identity that used to be assembled here is gone: there is one identity,
    # and it is the same one that picks the state bucket and lands in audit.
    # The migration worry that kept them apart — an existing deployment's
    # history appearing to vanish the day it turns on login — is handled where
    # it belongs, by the shared-bucket fallback in user_state.
    u = current_user(request)
    return {
        "authenticated": u is not None,
        "user": u,
        "sso_enabled": sso_enabled(),
        # The SPA reads these two to decide whether to render the login page at
        # all. With login off it must not: a login form no backend accepts is
        # worse than none, it implies a protection that is not there.
        "login_enabled": session_auth.login_enabled(),
        "is_admin": is_admin(request),
        # The live role, so the SPA can hide what this user cannot do. Hiding
        # is a courtesy, not the control: every one of those actions is refused
        # again by the backend. None means the deployment has no role opinion
        # about this caller (ops token, or a proxy-header identity with no
        # account) — the SPA treats that as "show everything and let the
        # backend answer", which is what it did before roles existed.
        "role": effective_role(request),
        "multi_user": user_db.enabled(),
        "logout_url": os.environ.get("RST_SSO_LOGOUT_URL", "/oauth2/sign_out"),
        # Shown at the bottom of the sidebar. Anonymous callers don't get it:
        # this endpoint is reachable without a session.
        "app_version": ls.APP_VERSION if u is not None else None,
    }


# ───────────────────────── password login (single operator) ─────────────────


@app.post("/api/auth/login")
async def auth_login(req: LoginRequest, request: Request):
    """Exchange the operator password for a session cookie.

    404 when password login is not configured, so a deployment running SSO or
    Basic Auth does not advertise a second way in.
    """
    if not session_auth.login_enabled():
        raise ApiError("password_login_disabled", 404)

    ip = client_ip_from_request(request) or "unknown"

    # Refuse a remote login while the shipped password is still in place. The
    # check is before the throttle and before credential verification: it is a
    # statement about the deployment, not about this attempt, so it must not
    # depend on the caller getting the password right.
    if session_auth.default_password_blocks(ip):
        logger.warning("login_refused_default_password", extra={"client_ip": ip})
        raise ApiError("default_password_refused", 403)

    # scrypt costs ~50 ms: off the event loop, so a burst of logins does not
    # stall the single worker.
    ok = await asyncio.to_thread(session_auth.verify_throttled, ip, req.username, req.password)
    if ok is None:
        raise ApiError("login_throttled", 429)
    if not ok:
        logger.warning("login_failed", extra={"client_ip": ip})
        # One message for both halves — telling the caller the account name
        # was right would hand them half the credential.
        raise ApiError("bad_credentials", 401)
    # default_password_blocks only looks at the env hash. A user table seeded
    # before the hash was set still holds the factory password, so check the
    # password itself once the credentials are known to be right.
    if session_auth.default_password_refused(ip, req.password):
        # Counts as a failure: otherwise trying the factory password on one
        # account after another is unlimited, and 403 vs 401 lists the accounts
        # that still have it.
        session_auth.record_failure(ip, req.username)
        logger.warning("login_refused_default_password", extra={"client_ip": ip})
        raise ApiError("default_password_refused", 403)

    session_auth.clear_failures(ip, req.username)
    logger.info("login_ok", extra={"client_ip": ip})
    resp = JSONResponse({"ok": True})
    # Issue for the stored account name rather than whatever casing/padding the
    # form sent, so the identity that reaches audit and the state buckets is one
    # value and not one per typo.
    account = user_db.get(req.username) or {}
    username = str(account.get("username") or session_auth.username())
    session_auth.set_session_cookie(resp, request, username)
    # The cookie is not on this request yet, so current_user() would return
    # None here — attribute the event to the account we just issued for.
    audit.fire_and_forget(audit.write_event("login", user={"username": username}))
    return resp


@app.post("/api/auth/password")
async def auth_change_password(req: PasswordChangeRequest, request: Request):
    """Change your own password. Not an admin operation — everyone has one.

    Exempt from the read-only gate on purpose: a viewer must be able to rotate
    their own credential. Requires the current password, so a borrowed session
    cannot be used to lock the real owner out.

    Every other session this account holds is dropped, because changing a
    password is what you do when you think someone else has it. The one making
    the change gets a fresh cookie so it does not sign itself out.
    """
    user = current_user(request)
    name = str((user or {}).get("username") or "")
    if not name or (user or {}).get("source") != "password":
        raise ApiError("password_change_not_supported", 403)
    # Same failure budget as login: otherwise one session is an unlimited
    # oracle for guessing the current password (2026-12-22 audit).
    ip = client_ip_from_request(request) or "unknown"
    ok = await asyncio.to_thread(session_auth.verify_throttled, ip, name, req.current_password)
    if ok is None:
        raise ApiError("login_throttled", 429)
    if not ok:
        raise ApiError("current_password_wrong", 401)
    if len(req.new_password) < 8:
        raise ApiError("password_too_short")

    new_hash = await asyncio.to_thread(session_auth.hash_password, req.new_password)
    if user_db.enabled():
        try:
            user_db.update_user(name, password_hash=new_hash)
        except ApiError:
            raise
        except ValueError as e:
            raise ApiError("invalid_request", reason=e)
    else:
        # Single-account deployment: the hash lives in the environment and only
        # the operator can change it. Say so instead of pretending to succeed.
        raise ApiError("password_in_env_only")
    session_store.revoke_all(name)
    resp = JSONResponse({"ok": True})
    session_auth.set_session_cookie(resp, request, name)
    _audit_admin(request, A.PASSWORD_CHANGE, name)
    return resp


# ─────────────────────────── user management ───────────────────────────
#
# Admin-only, and additionally useless without RST_USER_DB_URL — `user_db`
# refuses every write with a message saying so, which is a better answer than
# hiding the endpoints and leaving the operator to guess.


def _users_payload() -> dict:
    return {"users": user_db.list_users(), "roles": list(user_db.ROLES),
            "multi_user": user_db.enabled()}


async def _users_payload_off_loop() -> dict:
    """用户表的读写都是同步 psycopg，而这几条都是 async 路由 —— 直接调会把
    整个事件循环卡在一次数据库往返上，不只是这一个请求。写完紧接着读更是
    必中：每个写都 `invalidate()`，所以后面那次 `list_users()` 一定是冷读。"""
    return await asyncio.to_thread(_users_payload)


@app.get("/api/users")
async def users_list(request: Request):
    require_admin(request)
    return await _users_payload_off_loop()


@app.post("/api/users")
async def users_create(req: UserCreateRequest, request: Request):
    require_admin(request)
    if len(req.password) < 8:
        raise ApiError("password_min_length")
    password_hash = session_auth.hash_password(req.password)
    try:
        await asyncio.to_thread(user_db.create_user, req.username, password_hash, req.role)
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    logger.info("user_created", extra={"username": req.username, "role": req.role})
    _audit_admin(request, A.USER_CREATE, req.username)
    return await _users_payload_off_loop()


@app.patch("/api/users/{username}")
async def users_update(username: str, req: UserUpdateRequest, request: Request):
    """Change a role, suspend an account, or reset a password.

    Suspending drops that account's live sessions, and so does resetting its
    password. A role change deliberately does not: authorisation reads the live
    role on every request, so a demotion is already in force on the demoted
    user's next click. Signing them out as well would only make the change look
    like it needed a re-login, which is the behaviour this phase set out to
    avoid.
    """
    require_admin(request)
    me = str((current_user(request) or {}).get("username") or "")
    if req.disabled and username.strip() == me:
        raise ApiError("cannot_disable_self")
    if req.password is not None and len(req.password) < 8:
        raise ApiError("password_min_length")
    password_hash = session_auth.hash_password(req.password) if req.password is not None else None
    try:
        await asyncio.to_thread(
            user_db.update_user, username,
            password_hash=password_hash, role=req.role, disabled=req.disabled,
        )
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    if req.disabled or req.password is not None:
        session_store.revoke_all(username.strip())
    logger.info("user_updated", extra={"username": username})
    _audit_admin(request, A.USER_UPDATE, username)
    return await _users_payload_off_loop()


@app.delete("/api/users/{username}")
async def users_delete(username: str, request: Request):
    require_admin(request)
    me = str((current_user(request) or {}).get("username") or "")
    if username.strip() == me:
        raise ApiError("cannot_delete_self")
    try:
        await asyncio.to_thread(user_db.delete_user, username)
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    session_store.revoke_all(username.strip())
    logger.info("user_deleted", extra={"username": username})
    _audit_admin(request, A.USER_DELETE, username)
    return await _users_payload_off_loop()


@app.post("/api/auth/logout")
async def auth_logout(request: Request):
    # Withdraw the session server-side, not just the cookie. Deleting the cookie
    # asks the browser to forget a credential that kept working for the rest of
    # its TTL — which made "sign out" untrue on any device that had copied it.
    user = current_user(request)
    session_auth.revoke_session(request)
    resp = JSONResponse({"ok": True})
    session_auth.clear_session_cookie(resp)
    audit.fire_and_forget(audit.write_event("logout", user=user))
    return resp


# ─────────────────────────── LLM Providers (v1.0) ───────────────────────────


@app.get("/api/llm/providers")
async def llm_providers_status(request: Request):
    """Returns the configured LLM providers + per-provider health stats. Where they
    live, the key's tail and raw upstream errors are for administrators only."""
    status = llm_router.get_router().status()
    if not is_admin(request):
        for p in status["providers"]:
            p.update(base_url="", api_key_last4="", last_error="")
    return status


@app.post("/api/llm/reload")
async def llm_providers_reload(request: Request):
    """Re-read llm_providers.yml from disk. Useful after editing config in place."""
    require_admin(request)
    llm_router.reset()
    embeddings.reset()
    return llm_router.get_router().status()


@app.post("/api/llm/providers/save")
async def llm_providers_save(req: LLMProvidersSaveRequest, request: Request):
    """Write llm_providers.yml from UI input and reload the router.

    Empty api_key means "keep existing"; pass a non-empty value to rotate.
    Requires admin auth (RST_ADMIN_TOKEN or localhost in dev mode).
    """
    require_admin(request)
    if not req.providers:
        raise ApiError("providers_empty")
    try:
        result = llm_router.save_providers(req.providers)
        embeddings.reset()
        _audit_admin(request, A.LLM_PROVIDERS_SAVE)
        return result
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("save_failed", 500, reason=e)


# ─────────────────────────── Embedding config (GUI) ───────────────────────────


def _embedding_status(cfg: dict | None) -> str:
    """enabled / disabled / misconfigured for the settings status bar."""
    if cfg is not None:
        if not cfg["enabled"]:
            return "disabled"
        if not cfg["model"] or cfg["dims"] <= 0:
            return "misconfigured"
        return "enabled"
    # No yml config — env fallback still counts as enabled.
    return "enabled" if embeddings.embedding_configured() else "disabled"


async def _kb_index_dims() -> int | None:
    try:
        return await rag.get_kb().index_dims()
    except Exception:  # noqa: BLE001
        return None


@app.get("/api/embedding/config")
async def embedding_config(request: Request):
    """Read the embedding config + KB status. api_key is masked (last4 only)."""
    cfg = embeddings.load_embedding_config()
    key = (cfg or {}).get("api_key") or ""
    return {
        "model": (cfg or {}).get("model", ""),
        "base_url": (cfg or {}).get("base_url", "") if is_admin(request) else "",
        "api_key_set": bool(key),
        "api_key_last4": key[-4:] if key and is_admin(request) else "",
        "dims": (cfg or {}).get("dims", 0),
        "enabled": (cfg or {}).get("enabled", False),
        "status": _embedding_status(cfg),
        "kb_index_dims": await _kb_index_dims(),
    }


def _effective_form(body) -> tuple[str, str, str]:
    """Resolve (model, base_url, api_key) with blank api_key/base_url inheriting
    the currently-stored embedding config (mirror ProvidersCard "blank = keep")."""
    stored = embeddings.load_embedding_config() or {}
    model = (body.model or "").strip()
    typed_url = (body.base_url or "").strip()
    api_key = (body.api_key or "").strip()
    if not api_key and stored.get("api_key"):
        # 已存的 key 只发往已存的地址：换了地址还留空 key，就是在把客户的 key
        # 递给新填的那台主机（和 /api/settings/datasources/test 同一个口子）。
        # 地址留空 = 复用聊天模型的地址，运行时发往那里，所以按那个地址比。
        if not typed_url and stored.get("base_url"):
            chat = next((p.base_url for p in llm_router.get_router().providers if p.enabled), "")
            if not gw_settings.same_origin(chat, stored["base_url"]):
                raise ApiError("secret_reentry_required")
        if not _same_host(typed_url, stored.get("base_url", "")):
            raise ApiError("secret_reentry_required")
        api_key = stored["api_key"]
    return model, typed_url, api_key


@app.post("/api/embedding/test")
async def embedding_test(req: EmbeddingTestRequest, request: Request):
    """Probe the (unsaved) form values. Never writes. Returns {ok, dims|error}."""
    require_admin(request)
    model, base_url, api_key = _effective_form(req)
    if not model:
        return {"ok": False, "error": output_lang.t("model 必填", "model is required")}
    try:
        dims = await embeddings.probe_embedding(model, base_url, api_key)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:300]}
    return {"ok": True, "dims": dims}


@app.post("/api/embedding/save")
async def embedding_save(req: EmbeddingSaveRequest, request: Request):
    """Dimension guard → write yml → reset embedding singleton."""
    require_admin(request)
    model, base_url, api_key = _effective_form(req)
    # 1. model required
    if not model:
        raise ApiError("model_required")
    # 2. probe → real dims (never writes on failure)
    try:
        real_dims = await embeddings.probe_embedding(model, base_url, api_key)
    except Exception as e:  # noqa: BLE001
        raise ApiError("connection_test_failed", reason=str(e)[:300])
    # 3. dims guard: body value is advisory — real probe wins (warning, no error)
    if req.dims and req.dims != real_dims:
        logger.warning(
            "embedding_dims_autocorrected",
            extra={"submitted": req.dims, "real": real_dims},
        )
    # 4. KB index guard: existing index at a different width → 409, no write
    index_dims = await _kb_index_dims()
    if index_dims is not None and index_dims != real_dims:
        raise ApiError("kb_dim_mismatch", 409, index_dims=index_dims, real_dims=real_dims)
    # 5. write + reset singleton
    embeddings.save_embedding_config({
        "model": model,
        "base_url": (req.base_url or "").strip(),   # persist the raw form base_url ("" = reuse chat)
        "api_key": api_key,
        "dims": real_dims,
        "enabled": bool(req.enabled),
    })
    embeddings.reset()
    _audit_admin(request, A.EMBEDDING_SAVE, model)
    return {"ok": True, "dims": real_dims, "status": "enabled" if req.enabled else "disabled"}


# ─────────────────────────── /api/audit/events (Round 6) ───────────────────────────


@app.get("/api/audit/events")
async def audit_events(
    request: Request,
    from_ts: str | None = None,
    to_ts: str | None = None,
    action: str | None = None,
    user: str | None = None,
    target_index: str | None = None,
    outcome: str | None = None,
    size: int = 50,
    offset: int = 0,
):
    """Read the audit log (PostgreSQL). Each filter is optional."""
    require_admin(request)
    if size <= 0 or size > 500:
        raise ApiError("size_out_of_range")
    if offset < 0:
        raise ApiError("offset_negative")
    return await audit.query_events(
        from_ts=from_ts, to_ts=to_ts, action=action, user=user,
        target=target_index, outcome=outcome, size=size, offset=offset,
    )


# ─────────────────────────── /api/conversations list (Round 6) ───────────────────────────


@app.get("/api/conversations")
async def list_conversations_endpoint(request: Request, limit: int = 30, offset: int = 0):
    if limit <= 0 or limit > 200:
        raise ApiError("limit_out_of_range")
    if offset < 0:
        raise ApiError("offset_negative")
    return await conversation.list_all(limit=limit, offset=offset, owner=_conv_owner(request))


# ─────────────────────────── /api/feedback/failed-cases (Round 6) ───────────────────────────


@app.get("/api/feedback/failed-cases")
async def list_failed_cases_endpoint(request: Request, limit: int = 50, offset: int = 0):
    require_admin(request)
    return await feedback_store.list_failed_cases(limit, offset)


@app.delete("/api/feedback/failed-cases/{case_id}")
async def delete_failed_case_endpoint(case_id: int, request: Request):
    require_admin(request)
    if not await feedback_store.delete_failed_case(case_id):
        raise ApiError("failed_case_not_found", 404, idx=case_id)
    _audit_admin(request, A.FAILED_CASE_DELETE, str(case_id))
    return {"ok": True}


@app.get("/api/feedback/corrections")
async def list_corrections_endpoint(request: Request, limit: int = 50, offset: int = 0):
    require_admin(request)
    return await feedback_store.list_corrections(limit, offset)


@app.get("/api/llm/usage")
async def llm_usage_endpoint(request: Request, days: int = 30):
    """Token usage per provider/model and per day (AI settings cost card)."""
    require_admin(request)
    from . import llm_usage
    return await llm_usage.summary(days)


# ─────────────────────────── /api/state (Wave 2 — per-owner state) ───────────────────────────
#
# Generic durable store for UI state that used to live in localStorage: triage
# disposition (team-shared), query history, UI prefs, saved queries. Kind decides
# the owner bucket (see user_state.owner_for). Stored in PostgreSQL; failures
# surface a friendly error and the frontend falls back to localStorage.


def _check_kind(kind: str) -> None:
    if kind not in user_state.ALLOWED_KINDS:
        raise ApiError(
            "state_kind_unknown",
            kind=kind,
            allowed=", ".join(sorted(user_state.ALLOWED_KINDS)),
        )


def _state_error(e: Exception) -> ApiError:
    if isinstance(e, ApiError):
        return e
    return ApiError("state_store_failed", 502, reason=str(e)[:200])


@app.get("/api/state/{kind}")
async def list_state(kind: str, request: Request):
    _check_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        items = await user_state.list_items(owner, kind)
    except Exception as e:  # noqa: BLE001
        raise _state_error(e)
    return {"items": items}


@app.get("/api/state/{kind}/{key}")
async def get_state(kind: str, key: str, request: Request):
    _check_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        value = await user_state.get(owner, kind, key)
    except Exception as e:  # noqa: BLE001
        raise _state_error(e)
    return {"key": key, "value": value}


@app.put("/api/state/{kind}/{key}")
async def put_state(kind: str, key: str, request: Request):
    _check_kind(kind)
    user = current_user(request)
    owner = user_state.owner_for(kind, user)
    updated_by = (user or {}).get("username") if user else None
    try:
        value = await request.json()
    except Exception:
        raise ApiError("body_not_json")
    try:
        await user_state.put(owner, kind, key, value, updated_by)
    except Exception as e:  # noqa: BLE001
        raise _state_error(e)
    if kind in user_state.SHARED_KINDS:  # team-visible dispositions are audited writes
        audit.fire_and_forget(audit.write_event(
            A.STATE_PUT, index=f"{kind}/{key}", user=user,
            extra={"value": value if isinstance(value, str) else None}))
    return {"ok": True}


@app.delete("/api/state/{kind}/{key}")
async def delete_state(kind: str, key: str, request: Request):
    _check_kind(kind)
    owner = user_state.owner_for(kind, current_user(request))
    try:
        ok = await user_state.delete(owner, kind, key)
    except Exception as e:  # noqa: BLE001
        raise _state_error(e)
    return {"ok": ok}


# ─────────────────────────── /api/reports/generate (Round 6) ───────────────────────────


@app.post("/api/reports/generate")
async def generate_report_endpoint(req: ReportRequest, request: Request):
    """Generate a network report now and archive it. No LLM call — PromQL and
    the analysis archive only. POST, so viewers are refused by the middleware."""

    # 时间解析放在 try 外面：放进去的话它抛的 400 会被下面那个兜底的
    # `except Exception` 抓住，客户看到的就是一个假的 500。
    def _parse(v: str | None, what: str) -> datetime | None:
        if not v:
            return None
        try:
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            raise ApiError("invalid_time", what=what, value=repr(v))

    start_at, end_at = _parse(req.start, "start"), _parse(req.end, "end")
    user = current_user(request)
    try:
        report = await gw_reports.generate(period=req.period, start=start_at, end=end_at)
    except ApiError:
        raise
    except ValueError as e:
        raise ApiError("invalid_request", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("report_generation_failed", 500, reason=e)
    report["id"] = await gw_reports.save(report, created_by=str((user or {}).get("username") or "") or None)
    audit.fire_and_forget(audit.write_event(
        A.REPORT_GENERATE, user=user,
        extra={"period": req.period, "report_id": report["id"], "degraded": len(report["degraded"])}))
    return report


@app.get("/api/reports/history")
async def reports_history_endpoint(period: str | None = None, source: str | None = None, limit: int = 30):
    """Archived reports (on demand and scheduled), newest first, without bodies."""
    return {"reports": await gw_reports.list_archived(period, limit, source=source)}


async def _archived_report(report_id: int) -> dict:
    rep = await gw_reports.get_archived(report_id)
    if rep is None:
        raise ApiError("report_not_found", 404)
    return rep


@app.get("/api/reports/{report_id}")
async def report_get_endpoint(report_id: int):
    return await _archived_report(report_id)


@app.get("/api/reports/{report_id}/export")
async def report_export_endpoint(report_id: int, format: str = "md"):  # noqa: A002
    """Download one archived report: Markdown (the report) or JSON (the numbers)."""
    rep = await _archived_report(report_id)
    stem = f"network-report-{rep['period']}-{str(rep['generated_at'])[:10]}-{report_id}"
    if format == "json":
        body = json.dumps({k: v for k, v in rep.items() if k != "markdown"}, ensure_ascii=False, indent=2)
        media, ext = "application/json", "json"
    else:
        body, media, ext = rep.get("markdown") or "", "text/markdown; charset=utf-8", "md"
    return Response(content=body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{stem}.{ext}"'})


# ─────────────────────── /api/admin/content (signed content packs) ───────────────────────
# Online prompt / template delivery. Packs are RSA-PSS signed (license wire
# format); apply/rollback are admin-gated, verified fail-closed, and audited.


@app.get("/api/admin/content/status")
async def content_status_endpoint(request: Request):
    require_admin(request)
    return content_store.status()


@app.post("/api/admin/content/import")
async def content_import_endpoint(req: dict, request: Request):
    require_admin(request)
    token = (req.get("token") or "").strip()
    if not token:
        raise ApiError("content_token_required")
    user = current_user(request)
    actor = ((user or {}).get("username") if user else None) or "admin"
    try:
        st = content_store.apply(token, actor=actor, source="offline")
    except SignedTokenError as e:
        # Verification / version / compatibility rejection — a client problem.
        raise ApiError("content_pack_rejected", reason=e)
    except Exception as e:  # noqa: BLE001
        # Internal failure (e.g. disk write) — not the pack's fault; 500 so it
        # isn't mislabeled to the admin as "pack rejected".
        raise ApiError("content_pack_apply_failed", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "content_apply", user=user, extra={"version": st.get("active_version"), "source": "offline"}
    ))
    return st


@app.post("/api/admin/content/rollback/{version}")
async def content_rollback_endpoint(version: str, request: Request):
    require_admin(request)
    user = current_user(request)
    actor = ((user or {}).get("username") if user else None) or "admin"
    try:
        st = content_store.rollback(version, actor=actor)
    except SignedTokenError as e:
        # Version not in archive / anti-rollback — a client problem.
        raise ApiError("rollback_failed", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("rollback_server_error", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "content_rollback", user=user, extra={"version": version}
    ))
    return st


# ─────────────────────── /api/admin/release (image/artifact updates) ───────────────────────
# Online image delivery (P3). The gateway finds a newer signed release on GitHub
# (daily, and again on download); an auditor triggers the download, which
# verifies the signed manifest + every artifact sha256 and stages them (install
# is rst-update.sh).


@app.get("/api/admin/release/status")
async def release_status_endpoint(request: Request):
    require_admin(request)
    st = release_store.status()
    # The newer release the last GitHub check found.
    # Its notes have their own endpoint.
    offer = ls.get_available_release()
    st["available"] = {k: v for k, v in offer.items() if k != "release_notes"} if offer else None
    # 「已是最新」只有在真的问过更新源之后才成立。一次都没查成功过的网关
    # 根本没和更新源通过话 —— 冷装机第一天就显示「已是最新」是误导。
    st["checked"] = ls.release_checked()
    st["check_disabled"] = not ls.update_check_enabled()
    return st


@app.get("/api/admin/release/notes")
async def release_notes_endpoint(request: Request):
    """更新页的版本说明：待更新版本带来什么、最近几次更新、没有更新记录时的版本说明。"""
    require_admin(request)
    return await asyncio.to_thread(release_history.overview)


@app.get("/api/admin/release/notice")
async def release_notice_endpoint(request: Request):
    """升级后给管理员看一次的「已从 X 更新到 Y」；没有要提示的就是 null。"""
    require_admin(request)
    return {"notice": await asyncio.to_thread(release_history.notice)}


@app.post("/api/admin/release/notice/dismiss")
async def release_notice_dismiss_endpoint(request: Request):
    """任意一位管理员点了「知道了」：对所有管理员都不再显示。"""
    require_admin(request)
    await asyncio.to_thread(release_history.dismiss)
    return {"ok": True}


@app.post("/api/admin/release/check")
async def release_check_endpoint(request: Request):
    """Ask GitHub now (the settings page's "check now"); never downloads."""
    require_admin(request)
    if not ls.update_check_enabled():
        raise ApiError("update_check_disabled", 409)
    before = ls.release_checked_at()
    await ls.check_for_update()
    st = await release_status_endpoint(request)
    # False = the update source didn't answer this time (offline host, GitHub
    # unreachable) — the offer shown, if any, is from an earlier check.
    st["check_ok"] = ls.release_checked_at() != before
    return st


@app.post("/api/admin/release/download")
async def release_download_endpoint(request: Request):
    require_admin(request)
    if not ls.update_check_enabled():
        raise ApiError("update_check_disabled", 409)
    release = await ls.refresh_release_offer()
    if not release:
        raise ApiError("no_release_to_download")
    user = current_user(request)
    try:
        st = await asyncio.to_thread(
            lambda: release_store.download_and_stage(
                release, on_verify_failed=ls.report_release_verify_failed))
    except release_store.ReleaseError as e:
        # Manifest rejected / sha mismatch / disk / updater-too-old — the
        # download failed cleanly and nothing was installed.
        raise ApiError("release_download_failed", reason=e)
    except Exception as e:  # noqa: BLE001
        raise ApiError("release_download_server_error", 500, reason=e)
    audit.fire_and_forget(audit.write_event(
        "release_staged", user=user, extra={"version": st.get("staged_version")}
    ))
    return st


# ─────────────────────────── /api/settings (Round 5) ───────────────────────────


@app.get("/api/settings")
async def get_settings(request: Request):
    """Effective gateway settings; sensitive values masked.

    读也要管理员。POST 早就有 require_admin，GET 一直没有 —— 于是「管理员才能
    写的配置，只读角色能读」。里面有 audit.webhook_url 这类对 Slack / 飞书 /
    企业微信来说 URL 本身即凭据的值，以及 ES 的地址和用户名。
    """
    require_admin(request)
    return {"settings": gw_settings.snapshot(mask_sensitive=True)}


@app.post("/api/settings")
async def save_settings(req: dict, request: Request):
    """Save settings → write yaml → patch os.environ → reset modules.

    Requires admin auth (RST_ADMIN_TOKEN or localhost in dev mode) — these
    settings (audit sinks, masking mode, index whitelist) are security-
    sensitive and shouldn't be reachable from arbitrary network clients.

    Body shape: flat keys (audit.enabled) or nested ({audit: {enabled: true}}).
    Sensitive sentinel values <set · N chars> are ignored.
    """
    require_admin(request)
    if not isinstance(req, dict) or not req:
        raise ApiError("body_empty")

    # Audited BEFORE the change, not after, and that ordering is the point:
    # audit.enabled and audit.webhook_url are themselves settings, so a save
    # that switches auditing off would have nowhere to report itself once it
    # had been applied. Writing first means the disable is recorded by the sink
    # it disables. Key NAMES only — the values include secrets.
    keys = gw_settings.changed_keys(req)
    user = current_user(request)
    await audit.write_event(A.SETTINGS_SAVE, user=user, extra={"keys": keys})
    try:
        new_state = gw_settings.save(req)
    except ApiError:
        raise
    except ValueError as e:
        await audit.write_event(
            A.SETTINGS_SAVE, user=user, outcome="failure", error=str(e), extra={"keys": keys}
        )
        raise ApiError("invalid_request", reason=e)
    except Exception as e:  # noqa: BLE001
        await audit.write_event(
            A.SETTINGS_SAVE, user=user, outcome="failure", error=str(e), extra={"keys": keys}
        )
        raise ApiError("save_failed", 500, reason=e)

    # Re-probe the data sources so /readyz reflects the new connection now,
    # not at the next restart.
    if any(k.split(".")[0] in DATASOURCES for k in keys):
        await preflight.run()
    return {"settings": new_state}


DATASOURCES = ("prometheus", "alertmanager", "grafana")


def _same_host(target_url: str | None, configured_url: str) -> bool:
    """True when the probe targets the currently-configured host.

    None/blank target means "re-test the configured connection" → same host.
    Otherwise compare scheme+host+port (case-insensitive host). A mismatch means
    the stored credentials must not travel to it.
    """
    if not target_url or not target_url.strip():
        return True
    return gw_settings.same_origin(target_url, configured_url)


@app.post("/api/settings/datasources/test")
async def test_datasource_connection(req: dict, request: Request):
    """Dial a candidate Prometheus / Alertmanager / Grafana without saving.

    Body: {"source": "prometheus"|"alertmanager"|"grafana", "url", "user",
    "password", "bearer_token", "verify_tls"}. Blank / omitted fields fall back
    to what is configured now; the `<set · N chars>` sentinel means "keep the
    stored secret".

    Admin-only, and stored credentials are host-bound: they are only sent to
    the currently-configured host. Dialing a different host with an omitted
    credential sends none — otherwise this route would hand the live
    credentials to whatever host was typed (credential-bearing egress / SSRF).
    """
    require_admin(request)
    if not isinstance(req, dict):
        raise ApiError("body_empty")
    source = str(req.get("source") or "").strip().lower()
    if source not in DATASOURCES:
        raise ApiError("datasource_unknown", name=repr(source), choices=", ".join(DATASOURCES))

    def _opt(key: str) -> str | None:
        v = req.get(key)
        if not isinstance(v, str) or not v.strip():
            return None
        v = v.strip()
        if v.startswith("<set ·") and v.endswith("chars>"):
            return None  # untouched sensitive field → keep the stored value
        return v

    from . import alertmanager_client, prom_client

    if source == "grafana":
        from . import grafana_link
        base = prom_client.SourceConfig(url=grafana_link.base_url(), name="grafana")
    elif source == "alertmanager":
        base = alertmanager_client.config()
    else:
        base = prom_client.config()
    target_url = _opt("url")
    user, password, token = _opt("user"), _opt("password"), _opt("bearer_token")
    if not _same_host(target_url, base.url):
        base = prom_client.SourceConfig(url="", name=base.name, timeout_s=base.timeout_s)
    verify = req.get("verify_tls")
    cfg = base.with_overrides(
        url=target_url.rstrip("/") if target_url else None,
        user=user, password=password, bearer_token=token,
        verify_tls=verify if isinstance(verify, bool) else None,
        retries=0,
    )
    if source == "prometheus":
        result = await prom_client.test_connection(cfg)
    elif source == "alertmanager":
        result = await alertmanager_client.test_connection(cfg)
    else:
        try:
            resp = await prom_client.request(cfg, "GET", "/api/health")
            body = resp.json() if resp.status_code == 200 else {}
            result = ({"ok": True, "version": body.get("version")} if resp.status_code == 200
                      else {"ok": False, "status": resp.status_code,
                            "error": f"grafana HTTP {resp.status_code}"})
        except (prom_client.SourceError, ValueError) as e:
            result = {"ok": False, "error": str(e)}
    # Not audited: the settings page re-tests every source on each visit, so a
    # test row per page view would bury the real changes (settings_save).
    # DATASOURCE_TEST stays reserved for an explicit, user-initiated test.
    return {"source": source, "url": cfg.url, **result}


# ─────────────────────────── Field Masking ───────────────────────────


@app.get("/api/masking/info")
async def masking_info():
    """Returns the active masking mode + the modes the current license can switch to."""
    return {
        "current_mode": field_masking.current_mode(),
        "available_modes": field_masking.available_modes(),
    }


# ─────────────────────────── RAG knowledge base (v1.0.2) ───────────────────────────


app.include_router(rag_router)
app.include_router(aicore_router)
app.include_router(platform_ops_router)
app.include_router(notify_router)
app.include_router(alerts_router)
app.include_router(silences_router)
app.include_router(triage_router)
app.include_router(alert_rules_router)
app.include_router(network_router)


# ─────────────────────────── Static ───────────────────────────

# React + Geist UI. The legacy /static vanilla HTML was retired on 2026-04-30.
# Build with `cd app/frontend && npm run build`. SPA deep links fall back to
# index.html so /triage etc. don't 404 on refresh.
_dist = Path(__file__).parent.parent / "frontend" / "dist"
if _dist.is_dir():
    _assets = _dist / "assets"
    if _assets.is_dir():
        app.mount(
            "/v2/assets",
            StaticFiles(directory=str(_assets)),
            name="ui_assets",
        )

    @app.get("/", include_in_schema=False)
    async def _root_redirect():
        # Legacy "/" used to serve vanilla HTML; now redirect to the React app.
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/v2/", status_code=307)

    # Accept HEAD as well — health probes, reverse proxies and curl -I expect it
    # and return 405 on a GET-only route, which broke a few real ops setups.
    @app.api_route("/v2", methods=["GET", "HEAD"], include_in_schema=False)
    async def _v2_root():
        return FileResponse(_dist / "index.html")

    # Resolved once: every request is checked for containment against this.
    _dist_root = _dist.resolve()

    @app.api_route("/v2/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def _v2_spa(path: str):
        """Serve a built SPA asset, else index.html for client-side routing.

        SECURITY: `path` is attacker-controlled and `_dist / path` alone is an
        arbitrary file read. Two distinct escapes, both confirmed against a
        running gateway before this guard existed:

          /v2/..%2f..%2f.env                → .env  (LLM_API_KEY, PROMETHEUS_PASSWORD)
          /v2//etc/passwd                   → no '..' needed at all: pathlib
                                              DISCARDS the left operand when the
                                              right one is absolute, so
                                              `_dist / "/etc/passwd"` is just
                                              `/etc/passwd`.

        Starlette percent-decodes the path param, so filtering the raw string
        for ".." is not enough either. Resolve, then require containment —
        that closes traversal, absolute-path replacement, and symlinks out of
        the tree in one check. This route is not under /api/, so the shared-
        secret middleware never sees it; the guard has to live here.
        """
        candidate = (_dist / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(_dist_root):
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")
