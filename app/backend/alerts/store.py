# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert history in PostgreSQL (`rst_alerts`, migration alerts/001).

Alertmanager is the source of truth for what is firing *now*; it forgets an
alert once it resolves. `alerts.sync` mirrors every poll into this table so the
alerts page can list and count the last day, including what already cleared.

One row per Alertmanager fingerprint. `state` is Alertmanager's own
(active | suppressed) while the alert is in its answer, and `resolved` once it
drops out.

`normalize()` is the single shape the API, the SSE stream and triage use.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

from .. import db, grafana_link

logger = logging.getLogger("rst.alerts.store")

TABLE = "rst_alerts"
SEVERITIES = ("critical", "warning")  # D4: two levels only


def norm_severity(raw: Any) -> str:
    """critical stays critical; everything else (warning, major, info, missing)
    is warning — the product has two levels (D4)."""
    return "critical" if str(raw or "").strip().lower() in ("critical", "crit", "p1", "disaster") else "warning"


def expr_from_generator_url(url: str | None) -> str | None:
    """Prometheus puts the rule expression in generatorURL as `g0.expr`."""
    if not url:
        return None
    try:
        return (parse_qs(urlparse(url).query).get("g0.expr") or [None])[0]
    except ValueError:
        return None


def _parse_ts(v: Any) -> datetime | None:
    if not v or not isinstance(v, str):
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None


def grafana_url(expr: str | None, starts_at: datetime | None) -> str | None:
    if not expr:
        return None
    start = (starts_at or datetime.now(timezone.utc)) - timedelta(hours=1)
    return grafana_link.explore_url(expr, start=start.timestamp(), end="now")


def normalize(am: dict[str, Any]) -> dict[str, Any]:
    """Alertmanager v2 alert → the product's alert shape."""
    labels = {str(k): str(v) for k, v in (am.get("labels") or {}).items()}
    annotations = {str(k): str(v) for k, v in (am.get("annotations") or {}).items()}
    status = am.get("status") or {}
    starts = _parse_ts(am.get("startsAt"))
    ends = _parse_ts(am.get("endsAt"))
    gen = am.get("generatorURL") or ""
    alertname = labels.get("alertname") or "unknown"
    return {
        "alert_id": str(am.get("fingerprint") or ""),
        "fingerprint": str(am.get("fingerprint") or ""),
        "alertname": alertname,
        # rule_* / subject_* / @timestamp: the field names the posture page and
        # the investigation dialog already read.
        "rule_id": alertname,
        "rule_name": alertname,
        "severity": norm_severity(labels.get("severity")),
        "@timestamp": am.get("startsAt"),
        "starts_at": am.get("startsAt"),
        "ends_at": am.get("endsAt") if ends and ends.year < 9000 else None,
        "state": str(status.get("state") or "active"),
        "silenced_by": list(status.get("silencedBy") or []),
        "inhibited_by": list(status.get("inhibitedBy") or []),
        "subject_field": "instance" if labels.get("instance") else None,
        "subject_value": labels.get("instance"),
        "summary": annotations.get("summary") or annotations.get("description") or "",
        "labels": labels,
        "annotations": annotations,
        "generator_url": gen,
        "expr": expr_from_generator_url(gen),
        "grafana_url": grafana_url(expr_from_generator_url(gen), starts),
        "origin": "alertmanager",
    }


def _from_row(r: dict[str, Any]) -> dict[str, Any]:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    gen = r.get("generator_url") or ""
    expr = expr_from_generator_url(gen)
    labels = r.get("labels") or {}
    return {
        "alert_id": r["fingerprint"],
        "fingerprint": r["fingerprint"],
        "alertname": r["alertname"],
        "rule_id": r["alertname"],
        "rule_name": r["alertname"],
        "severity": r["severity"],
        "@timestamp": iso(r["starts_at"]),
        "starts_at": iso(r["starts_at"]),
        "ends_at": iso(r.get("resolved_at") or r.get("ends_at")) if r["state"] == "resolved" else None,
        "state": r["state"],
        "silenced_by": r.get("silenced_by") or [],
        "inhibited_by": r.get("inhibited_by") or [],
        "subject_field": "instance" if r.get("instance") else None,
        "subject_value": r.get("instance"),
        "summary": (r.get("annotations") or {}).get("summary")
        or (r.get("annotations") or {}).get("description") or "",
        "labels": labels,
        "annotations": r.get("annotations") or {},
        "generator_url": gen,
        "expr": expr,
        "grafana_url": grafana_url(expr, r["starts_at"]),
        "first_seen": iso(r.get("first_seen")),
        "last_seen": iso(r.get("last_seen")),
        "resolved_at": iso(r.get("resolved_at")),
        "acked_at": iso(r.get("acked_at")),
        "acked_by": r.get("acked_by"),
        "origin": "alertmanager",
    }


# ───────────────────────────── writes ─────────────────────────────


def sync(current: list[dict[str, Any]]) -> list[str]:
    """Upsert the alerts Alertmanager reports now; every other unresolved row
    becomes resolved. Returns the fingerprints resolved by this call.

    A newer starts_at is a new firing: the acknowledgement belonged to the previous
    one, so it is dropped (else MTTA is negative and a new ack does not count)."""
    with db.transaction() as conn:
        for a in current:
            if not a["fingerprint"]:
                continue
            conn.execute(
                f"INSERT INTO {TABLE} (fingerprint, alertname, severity, instance, labels,"
                " annotations, state, silenced_by, inhibited_by, starts_at, ends_at, generator_url)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                " ON CONFLICT (fingerprint) DO UPDATE SET severity=EXCLUDED.severity,"
                " labels=EXCLUDED.labels, annotations=EXCLUDED.annotations, state=EXCLUDED.state,"
                " silenced_by=EXCLUDED.silenced_by, inhibited_by=EXCLUDED.inhibited_by,"
                " starts_at=EXCLUDED.starts_at, ends_at=EXCLUDED.ends_at,"
                " generator_url=EXCLUDED.generator_url, last_seen=now(), resolved_at=NULL,"
                f" acked_at=CASE WHEN EXCLUDED.starts_at > {TABLE}.starts_at THEN NULL ELSE {TABLE}.acked_at END,"
                f" acked_by=CASE WHEN EXCLUDED.starts_at > {TABLE}.starts_at THEN NULL ELSE {TABLE}.acked_by END",
                (a["fingerprint"], a["alertname"], a["severity"], a.get("subject_value"),
                 db.Json(a["labels"]), db.Json(a["annotations"]), a["state"],
                 db.Json(a["silenced_by"]), db.Json(a["inhibited_by"]),
                 a["starts_at"], a.get("ends_at"), a.get("generator_url")),
            )
        fps = [a["fingerprint"] for a in current if a["fingerprint"]]
        resolved = conn.execute(
            f"UPDATE {TABLE} SET state='resolved', resolved_at=now()"
            " WHERE state <> 'resolved' AND NOT (fingerprint = ANY(%s)) RETURNING fingerprint",
            (fps,),
        ).fetchall()
    return [r[0] for r in resolved]


def ack(fingerprints: list[str], actor: str | None) -> int:
    """Record the first human action on these alerts (MTTA). Later calls keep
    the first timestamp. Returns how many rows were newly acknowledged."""
    if not fingerprints:
        return 0
    return db.rowcount(f"UPDATE {TABLE} SET acked_at=now(), acked_by=%s"
                       " WHERE fingerprint = ANY(%s) AND acked_at IS NULL", (actor, list(fingerprints)))


# ───────────────────────────── reads ─────────────────────────────

_MAX_LIMIT = 500


def list_alerts(*, limit: int = 100, severity: str | None = None, state: str | None = None,
                rule: str | None = None, q: str | None = None, before: str | None = None,
                since: str | None = None, until: str | None = None) -> list[dict[str, Any]]:
    """Newest first. `state`: active | suppressed | resolved | open (= not resolved).
    `rule`: alertname prefix. `q`: substring of alertname / instance / summary.
    `before`: starts_at cursor for paging."""
    where, params = ["TRUE"], []
    if severity in SEVERITIES:
        where.append("severity = %s")
        params.append(severity)
    if state == "open":
        where.append("state <> 'resolved'")
    elif state:
        where.append("state = %s")
        params.append(state)
    if rule:
        where.append("alertname ILIKE %s")
        params.append(_like_prefix(rule))
    if q:
        where.append("(alertname ILIKE %s OR instance ILIKE %s OR annotations::text ILIKE %s"
                     " OR labels::text ILIKE %s)")
        params += [_like_any(q)] * 4
    for col_op, v in (("starts_at < %s", before), ("starts_at >= %s", since), ("starts_at <= %s", until)):
        if v:
            where.append(col_op)
            params.append(v)
    params.append(max(1, min(int(limit), _MAX_LIMIT)))
    rows = db.rows(f"SELECT * FROM {TABLE} WHERE {' AND '.join(where)}"
                   " ORDER BY starts_at DESC LIMIT %s", tuple(params))
    return [_from_row(r) for r in rows]


def get_alert(fingerprint: str) -> dict[str, Any] | None:
    rows = db.rows(f"SELECT * FROM {TABLE} WHERE fingerprint = %s", (fingerprint,))
    return _from_row(rows[0]) if rows else None


def _like_prefix(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _like_any(s: str) -> str:
    return "%" + _like_prefix(s)


# ponytail: aggregates in Python over at most this many rows; a SQL GROUP BY when
# a site really fires more than this in one window.
_STATS_ROWS = 20000


def stats_rows(*, rule: str | None = None, since: str | None = None,
               until: str | None = None) -> list[dict[str, Any]]:
    where, params = ["TRUE"], []
    if rule:
        where.append("alertname ILIKE %s")
        params.append(_like_prefix(rule))
    if since:
        where.append("starts_at >= %s")
        params.append(since)
    if until:
        where.append("starts_at <= %s")
        params.append(until)
    params.append(_STATS_ROWS)
    return db.rows(f"SELECT severity, alertname, state, starts_at FROM {TABLE}"
                   f" WHERE {' AND '.join(where)} ORDER BY starts_at DESC LIMIT %s", tuple(params))


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts the alerts page and the posture page draw: severity mix, top
    alertnames, state mix, and arrivals over time."""
    sev = Counter(r["severity"] for r in rows)
    by_rule = Counter(r["alertname"] for r in rows)
    states = Counter(r["state"] for r in rows)
    times = [t if isinstance(t, datetime) else _parse_ts(t) for t in (r["starts_at"] for r in rows)]
    times = [t for t in times if t]
    over_time: list[dict[str, Any]] = []
    if times:
        lo, hi = min(times), max(times)
        span = (hi - lo).total_seconds()
        step = next((s for s in (300, 900, 3600, 3 * 3600, 86400) if span / s <= 48), 86400)
        buckets = Counter(int(t.timestamp()) // step * step for t in times)
        over_time = [{"ts": datetime.fromtimestamp(k, timezone.utc).isoformat(), "count": n}
                     for k, n in sorted(buckets.items())]
    return {
        "total": len(rows),
        "by_severity": [{"key": k, "count": sev.get(k, 0)} for k in SEVERITIES],
        "by_rule": [{"key": k, "count": n} for k, n in by_rule.most_common(10)],
        "by_state": [{"key": k, "count": n} for k, n in states.most_common()],
        "over_time": over_time,
    }
