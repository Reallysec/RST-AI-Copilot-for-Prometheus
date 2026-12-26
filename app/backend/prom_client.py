# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Prometheus HTTP API client — the only place that talks to Prometheus.

Configuration (environment, written by the settings page):
    PROMETHEUS_URL              base URL, e.g. http://prometheus:9090
    PROMETHEUS_USER / PROMETHEUS_PASSWORD   basic auth
    PROMETHEUS_BEARER_TOKEN     bearer auth (wins over basic)
    RST_PROMETHEUS_VERIFY_TLS   "false" to skip certificate checks (default on)
    RST_PROMETHEUS_CA_CERT      CA bundle path for a private CA
    RST_PROMETHEUS_TIMEOUT_S    per-request timeout (default 15)
    RST_PROMETHEUS_RETRIES      retries on connect errors / 502-504 (default 2)

Every function takes an optional `cfg` so the settings page can test a
*candidate* connection without touching the live one.

Errors:
    SourceUnreachable — could not get an answer (connect, timeout, 5xx, not JSON)
    SourceError       — Prometheus answered and said no (bad PromQL, 4xx); the
                        message is Prometheus' own `error` text.

`SourceConfig`, `request`, and the two errors are shared with
`alertmanager_client`, which has the same auth / TLS / retry story.

ponytail: one httpx.AsyncClient per call. Connection reuse would need a client
per event loop; add it when a profile shows the handshake matters.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, replace
from typing import Any, Iterable

import httpx

__all__ = [
    "SourceConfig", "SourceError", "SourceUnreachable", "request", "config",
    "query", "query_range", "series", "labels", "label_values", "metadata",
    "targets", "rules", "alerts", "alertmanagers", "tsdb_status", "buildinfo", "validate", "test_connection",
    "reload",
]


class SourceError(Exception):
    """The data source answered with an error."""

    def __init__(self, message: str, *, status: int | None = None, error_type: str | None = None):
        super().__init__(message)
        self.status = status
        self.error_type = error_type


class SourceUnreachable(SourceError):
    """No usable answer: connection failure, timeout, 5xx, or a non-JSON body."""


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name, "").strip().lower()
    if not v:
        return default
    return v not in ("0", "false", "no", "off")


def _env_num(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, "").strip())
        return v if v >= 0 else default
    except ValueError:
        return default


@dataclass(frozen=True)
class SourceConfig:
    url: str
    user: str = ""
    password: str = ""
    bearer_token: str = ""
    verify_tls: bool = True
    ca_cert: str = ""
    timeout_s: float = 15.0
    retries: int = 2
    name: str = "prometheus"  # for error messages

    @classmethod
    def from_env(cls, url_var: str, prefix: str, rst_prefix: str, name: str,
                 default_url: str = "") -> "SourceConfig":
        """`prefix` → PROMETHEUS_USER etc.; `rst_prefix` → RST_PROMETHEUS_TIMEOUT_S etc."""
        return cls(
            url=(os.environ.get(url_var, "").strip() or default_url).rstrip("/"),
            user=os.environ.get(f"{prefix}_USER", "").strip(),
            password=os.environ.get(f"{prefix}_PASSWORD", ""),
            bearer_token=os.environ.get(f"{prefix}_BEARER_TOKEN", "").strip(),
            verify_tls=_env_bool(f"{rst_prefix}_VERIFY_TLS", True),
            ca_cert=os.environ.get(f"{rst_prefix}_CA_CERT", "").strip(),
            timeout_s=_env_num(f"{rst_prefix}_TIMEOUT_S", 15.0) or 15.0,
            retries=int(_env_num(f"{rst_prefix}_RETRIES", 2)),
            name=name,
        )

    def with_overrides(self, **kw: Any) -> "SourceConfig":
        return replace(self, **{k: v for k, v in kw.items() if v is not None})


def config() -> SourceConfig:
    """The live Prometheus connection, read from the environment each call."""
    return SourceConfig.from_env("PROMETHEUS_URL", "PROMETHEUS", "RST_PROMETHEUS", "prometheus")


def _client_kwargs(cfg: SourceConfig) -> dict[str, Any]:
    kw: dict[str, Any] = {"timeout": cfg.timeout_s, "follow_redirects": False}
    kw["verify"] = (cfg.ca_cert or True) if cfg.verify_tls else False
    headers = {"Accept": "application/json"}
    if cfg.bearer_token:
        headers["Authorization"] = f"Bearer {cfg.bearer_token}"
    elif cfg.user:
        kw["auth"] = (cfg.user, cfg.password)
    kw["headers"] = headers
    return kw


_RETRY_STATUS = {502, 503, 504}
_BACKOFF_S = 0.3


_MAX_RESPONSE_BYTES = 32 * 1024 * 1024


async def _read_capped(r: httpx.Response, cfg: SourceConfig) -> httpx.Response:
    """The response with its body read, up to a limit: `{__name__=~".+"}[30d]` from any
    signed-in user would otherwise be buffered whole and can take the gateway down."""
    body = bytearray()
    async for chunk in r.aiter_bytes():
        body += chunk
        if len(body) > _MAX_RESPONSE_BYTES:
            raise SourceError(f"{cfg.name} returned more than {_MAX_RESPONSE_BYTES >> 20} MiB; "
                              "narrow the query, shorten the range or use a larger step")
    # already decoded, so without the original Content-Encoding
    return httpx.Response(r.status_code, content=bytes(body), request=r.request,
                          headers={"Content-Type": r.headers.get("Content-Type", "")})


async def request(cfg: SourceConfig, method: str, path: str, *,
                  params: Any = None, json: Any = None, data: Any = None,
                  idempotent: bool | None = None) -> httpx.Response:
    """One HTTP call with bounded retries. Returns the response for any status
    below 500 (callers interpret 4xx); raises SourceUnreachable otherwise.

    Retried: connect errors and timeouts on every method (a connect error means
    the request never left); 502/503/504 and read timeouts only when the call
    is idempotent (default: GET only — a POST/DELETE may already have taken
    effect; PromQL query POSTs pass idempotent=True).
    """
    if not cfg.url:
        raise SourceUnreachable(f"{cfg.name} URL is not configured")
    url = cfg.url + path
    if idempotent is None:
        idempotent = method.upper() == "GET"
    last: str = ""
    for attempt in range(cfg.retries + 1):
        if attempt:
            await asyncio.sleep(_BACKOFF_S * attempt)
        try:
            async with httpx.AsyncClient(**_client_kwargs(cfg)) as client:
                async with client.stream(method, url, params=params, json=json, data=data) as r:
                    resp = await _read_capped(r, cfg)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            last = f"cannot connect to {cfg.name} ({cfg.url}): {e}"
            continue
        except httpx.TimeoutException as e:
            last = f"{cfg.name} timed out after {cfg.timeout_s:g}s: {e}"
            if idempotent:
                continue
            break
        except httpx.HTTPError as e:
            last = f"{cfg.name} request failed: {e}"
            break
        if resp.status_code in _RETRY_STATUS and idempotent and attempt < cfg.retries:
            last = f"{cfg.name} HTTP {resp.status_code}"
            continue
        if resp.status_code >= 500 and not _is_api_error(resp):
            raise SourceUnreachable(f"{cfg.name} HTTP {resp.status_code}: {resp.text[:200]}",
                                    status=resp.status_code)
        return resp
    raise SourceUnreachable(last or f"{cfg.name} unreachable")


def _is_api_error(resp: httpx.Response) -> bool:
    """Prometheus returns some query errors as 5xx with a JSON error envelope
    (e.g. 503 for a query timeout). Those are answers, not outages."""
    try:
        return resp.json().get("status") == "error"
    except Exception:  # noqa: BLE001
        return False


async def _api(path: str, params: Any = None, cfg: SourceConfig | None = None,
               method: str = "GET") -> Any:
    """Call a /api/v1 endpoint and unwrap the `{status, data}` envelope."""
    cfg = cfg or config()
    if method == "POST":
        form: dict[str, list[str]] = {}
        for k, v in params or []:
            form.setdefault(k, []).append(v)
        resp = await request(cfg, "POST", path, data=form, idempotent=True)
    else:
        resp = await request(cfg, "GET", path, params=params)
    try:
        body = resp.json()
    except ValueError:
        if 400 <= resp.status_code < 500:
            raise SourceError(f"{cfg.name} HTTP {resp.status_code} ({path})",
                              status=resp.status_code) from None
        raise SourceUnreachable(
            f"{cfg.name} returned non-JSON (HTTP {resp.status_code})", status=resp.status_code
        ) from None
    if not isinstance(body, dict) or body.get("status") != "success":
        err = body.get("error") if isinstance(body, dict) else None
        raise SourceError(
            str(err or f"{cfg.name} HTTP {resp.status_code}"),
            status=resp.status_code,
            error_type=body.get("errorType") if isinstance(body, dict) else None,
        )
    return body.get("data")


def _ts(v: Any) -> str | None:
    """Accept epoch seconds (int/float) or an RFC3339 string."""
    if v is None:
        return None
    return v if isinstance(v, str) else f"{float(v):.3f}"


def _clean(params: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            out.extend((k, str(x)) for x in v)
        else:
            out.append((k, str(v)))
    return out


# ───────────────────────────── queries ─────────────────────────────


async def query(expr: str, time: Any = None, *, timeout: str | None = None,
                cfg: SourceConfig | None = None) -> dict[str, Any]:
    """Instant query → `{"resultType": ..., "result": [...]}`."""
    return await _api("/api/v1/query",
                      _clean({"query": expr, "time": _ts(time), "timeout": timeout}),
                      cfg, method="POST")


async def query_range(expr: str, start: Any, end: Any, step: Any, *,
                      timeout: str | None = None, cfg: SourceConfig | None = None) -> dict[str, Any]:
    """Range query → `{"resultType": "matrix", "result": [...]}`. `step` is
    seconds (number) or a duration string ("1m")."""
    return await _api("/api/v1/query_range",
                      _clean({"query": expr, "start": _ts(start), "end": _ts(end),
                              "step": step, "timeout": timeout}),
                      cfg, method="POST")


async def series(match: Iterable[str], start: Any = None, end: Any = None, *,
                 limit: int | None = None, cfg: SourceConfig | None = None) -> list[dict[str, str]]:
    return await _api("/api/v1/series",
                      _clean({"match[]": list(match), "start": _ts(start), "end": _ts(end),
                              "limit": limit}), cfg)


async def labels(match: Iterable[str] | None = None, start: Any = None, end: Any = None, *,
                 cfg: SourceConfig | None = None) -> list[str]:
    return await _api("/api/v1/labels",
                      _clean({"match[]": list(match or []), "start": _ts(start), "end": _ts(end)}),
                      cfg)


async def label_values(name: str, match: Iterable[str] | None = None, start: Any = None,
                       end: Any = None, *, limit: int | None = None,
                       cfg: SourceConfig | None = None) -> list[str]:
    from urllib.parse import quote

    return await _api(f"/api/v1/label/{quote(name, safe='')}/values",
                      _clean({"match[]": list(match or []), "start": _ts(start), "end": _ts(end),
                              "limit": limit}), cfg)


async def metadata(metric: str | None = None, *, limit: int | None = None,
                   cfg: SourceConfig | None = None) -> dict[str, list[dict[str, str]]]:
    """`{metric: [{"type", "help", "unit"}]}`."""
    return await _api("/api/v1/metadata", _clean({"metric": metric, "limit": limit}), cfg)


async def targets(state: str | None = None, *, cfg: SourceConfig | None = None) -> dict[str, Any]:
    """`{"activeTargets": [...], "droppedTargets": [...]}`. state: active|dropped|any."""
    return await _api("/api/v1/targets", _clean({"state": state}), cfg)


async def rules(type: str | None = None, *, cfg: SourceConfig | None = None) -> dict[str, Any]:  # noqa: A002
    """`{"groups": [...]}`. type: alert|record."""
    return await _api("/api/v1/rules", _clean({"type": type}), cfg)


async def alerts(*, cfg: SourceConfig | None = None) -> list[dict[str, Any]]:
    """Alerts as Prometheus sees them (pending + firing)."""
    data = await _api("/api/v1/alerts", None, cfg)
    return (data or {}).get("alerts", [])


async def alertmanagers(*, cfg: SourceConfig | None = None) -> dict[str, Any]:
    """`{"activeAlertmanagers": [{"url"}], "droppedAlertmanagers": [...]}`."""
    return await _api("/api/v1/alertmanagers", None, cfg)


async def tsdb_status(*, cfg: SourceConfig | None = None) -> dict[str, Any]:
    return await _api("/api/v1/status/tsdb", None, cfg)


async def buildinfo(*, cfg: SourceConfig | None = None) -> dict[str, Any]:
    """`{"version", "revision", "branch", "goVersion", ...}`."""
    return await _api("/api/v1/status/buildinfo", None, cfg)


async def reload(*, cfg: SourceConfig | None = None) -> None:
    """POST /-/reload — re-read config and rule files. Needs --web.enable-lifecycle.

    Prometheus answers 500 with the reason when the new rules do not load, so a
    raise here means "the files on disk were not accepted"."""
    cfg = cfg or config()
    try:
        resp = await request(cfg, "POST", "/-/reload")
    except SourceUnreachable as e:
        if e.status and e.status >= 500:
            raise SourceError(str(e), status=e.status) from None
        raise
    if resp.status_code in (403, 405):
        raise SourceError(f"{cfg.name} lifecycle API is disabled (start it with "
                          "--web.enable-lifecycle)", status=resp.status_code)
    if resp.status_code >= 400:
        raise SourceError(f"{cfg.name} reload HTTP {resp.status_code}: {resp.text[:300]}",
                          status=resp.status_code)


# ───────────────────────────── validation ─────────────────────────────


async def validate(expr: str, *, cfg: SourceConfig | None = None) -> dict[str, Any]:
    """Check a PromQL expression against the real Prometheus.

    Returns `{"ok": bool, "error": str | None, "unverified": bool, "formatted": str | None}`.

    Parse check is `/api/v1/format_query` (Prometheus ≥ 2.38). Older servers
    answer 404; then the expression is run as an instant query, which also
    parses and type-checks it.

    Prometheus unreachable → `ok=True, unverified=True` (same as the PoC): the
    expression could not be judged. Callers that must not run an unchecked
    expression check `unverified`.
    """
    expr = (expr or "").strip()
    if not expr:
        return {"ok": False, "error": "empty expression", "unverified": False, "formatted": None}
    try:
        formatted = await _api("/api/v1/format_query", [("query", expr)], cfg, method="POST")
        return {"ok": True, "error": None, "unverified": False, "formatted": formatted}
    except SourceUnreachable:
        return {"ok": True, "error": None, "unverified": True, "formatted": None}
    except SourceError as e:
        if e.status != 404:
            return {"ok": False, "error": str(e), "unverified": False, "formatted": None}
    try:
        await query(expr, cfg=cfg)
        return {"ok": True, "error": None, "unverified": False, "formatted": None}
    except SourceUnreachable:
        return {"ok": True, "error": None, "unverified": True, "formatted": None}
    except SourceError as e:
        return {"ok": False, "error": str(e), "unverified": False, "formatted": None}


async def test_connection(cfg: SourceConfig | None = None) -> dict[str, Any]:
    """Settings-page probe: `{"ok": True, "version": ...}` or `{"ok": False, "error": ...}`."""
    try:
        info = await buildinfo(cfg=cfg)
        return {"ok": True, "version": (info or {}).get("version")}
    except SourceError as e:
        return {"ok": False, "error": str(e), "status": e.status}
