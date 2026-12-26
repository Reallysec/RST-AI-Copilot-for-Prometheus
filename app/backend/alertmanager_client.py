# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alertmanager v2 API client — the only place that talks to Alertmanager.

Configuration (environment, written by the settings page):
    ALERTMANAGER_URL                     base URL, e.g. http://alertmanager:9093
    ALERTMANAGER_USER / ALERTMANAGER_PASSWORD, ALERTMANAGER_BEARER_TOKEN
    RST_ALERTMANAGER_VERIFY_TLS / _CA_CERT / _TIMEOUT_S / _RETRIES

Same auth / TLS / retry behaviour and error types as `prom_client`
(`SourceError`, `SourceUnreachable`). Silence writes are never retried after
the request may have reached the server.

Copilot only *writes* silences (hard rule 7); everything else is read-only.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from urllib.parse import quote

from .prom_client import SourceConfig, SourceError, SourceUnreachable, request

__all__ = [
    "SourceError", "SourceUnreachable", "config", "alerts", "silences", "get_silence",
    "create_silence", "delete_silence", "status", "test_connection",
]


def config() -> SourceConfig:
    return SourceConfig.from_env("ALERTMANAGER_URL", "ALERTMANAGER", "RST_ALERTMANAGER",
                                 "alertmanager")


async def _call(method: str, path: str, *, params: Any = None, json: Any = None,
                cfg: SourceConfig | None = None) -> Any:
    cfg = cfg or config()
    resp = await request(cfg, method, "/api/v2" + path, params=params, json=json)
    if resp.status_code >= 400:
        try:
            body = resp.json()
            msg = body.get("message") if isinstance(body, dict) else body
        except ValueError:
            msg = resp.text
        raise SourceError(f"alertmanager HTTP {resp.status_code}: {str(msg)[:300]}",
                          status=resp.status_code)
    if not resp.content:
        return None
    try:
        return resp.json()
    except ValueError:
        raise SourceUnreachable("alertmanager returned non-JSON",
                                status=resp.status_code) from None


def _bool(v: bool | None) -> str | None:
    return None if v is None else ("true" if v else "false")


def _params(**kw: Any) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for k, v in kw.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            out.extend((k, str(x)) for x in v)
        else:
            out.append((k, str(v)))
    return out


async def alerts(*, active: bool | None = None, silenced: bool | None = None,
                 inhibited: bool | None = None, unprocessed: bool | None = None,
                 filter: Iterable[str] | None = None, receiver: str | None = None,  # noqa: A002
                 cfg: SourceConfig | None = None) -> list[dict[str, Any]]:
    """GET /api/v2/alerts. `filter` items are matcher strings, e.g. 'severity="critical"'."""
    return await _call("GET", "/alerts", params=_params(
        active=_bool(active), silenced=_bool(silenced), inhibited=_bool(inhibited),
        unprocessed=_bool(unprocessed), filter=list(filter or []), receiver=receiver,
    ), cfg=cfg) or []


async def silences(*, filter: Iterable[str] | None = None,  # noqa: A002
                   cfg: SourceConfig | None = None) -> list[dict[str, Any]]:
    return await _call("GET", "/silences", params=_params(filter=list(filter or [])), cfg=cfg) or []


async def get_silence(silence_id: str, *, cfg: SourceConfig | None = None) -> dict[str, Any]:
    return await _call("GET", f"/silence/{quote(silence_id, safe='')}", cfg=cfg)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _matcher(m: dict[str, Any]) -> dict[str, Any]:
    name, value = str(m.get("name") or "").strip(), m.get("value")
    if not name or value is None:
        raise ValueError(f"matcher needs name and value: {m!r}")
    return {"name": name, "value": str(value), "isRegex": bool(m.get("isRegex", False)),
            "isEqual": m.get("isEqual", True) is not False}


async def create_silence(matchers: list[dict[str, Any]], *, ends_at: datetime | None = None,
                         duration: timedelta | None = None, starts_at: datetime | None = None,
                         created_by: str, comment: str, silence_id: str | None = None,
                         cfg: SourceConfig | None = None) -> str:
    """Create (or, with `silence_id`, update) a silence. Returns its ID.

    Give either `ends_at` or `duration`. Raises ValueError on bad input before
    anything is sent.
    """
    if not matchers:
        raise ValueError("at least one matcher is required")
    if not comment.strip() or not created_by.strip():
        raise ValueError("created_by and comment are required")
    start = starts_at or datetime.now(timezone.utc)
    end = ends_at or (start + duration if duration else None)
    if end is None or end <= start:
        raise ValueError("silence must end after it starts")
    body: dict[str, Any] = {
        "matchers": [_matcher(m) for m in matchers],
        "startsAt": _iso(start), "endsAt": _iso(end),
        "createdBy": created_by, "comment": comment,
    }
    if silence_id:
        body["id"] = silence_id
    out = await _call("POST", "/silences", json=body, cfg=cfg)
    return str((out or {}).get("silenceID") or "")


async def delete_silence(silence_id: str, *, cfg: SourceConfig | None = None) -> None:
    await _call("DELETE", f"/silence/{quote(silence_id, safe='')}", cfg=cfg)


async def status(*, cfg: SourceConfig | None = None) -> dict[str, Any]:
    """GET /api/v2/status — cluster, config, versionInfo, uptime."""
    return await _call("GET", "/status", cfg=cfg)


async def test_connection(cfg: SourceConfig | None = None) -> dict[str, Any]:
    try:
        st = await status(cfg=cfg)
        return {"ok": True, "version": ((st or {}).get("versionInfo") or {}).get("version")}
    except SourceError as e:
        return {"ok": False, "error": str(e), "status": e.status}
