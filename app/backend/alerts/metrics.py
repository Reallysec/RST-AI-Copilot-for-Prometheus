# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert lifecycle metrics: MTTA / MTTR over a time window.

Timestamps (rst_alerts): starts_at (Alertmanager), acked_at (first disposition
or escalation by a person, `store.ack`), resolved_at (the poll that no longer
saw the alert — accurate to one poll interval, RST_ALERTS_POLL_S).

    mtta_mttr(since, until, by=None) -> dict

`by`: None, "severity", "alertname", "instance", or a label name such as
"site" / "role" / "vendor". Window filters on starts_at; ISO strings or
datetimes; either bound may be None. Returns seconds (float) or None when
nothing qualifies, and None everywhere without a database:

    {"mtta_seconds", "mttr_seconds", "total", "acked", "resolved"}
    by=...: {"groups": [{"key": ..., <same fields>}, ...]}  (largest first)
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from .. import db

_COLS = {"severity": "severity", "alertname": "alertname", "instance": "instance"}
_LABEL = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _empty() -> dict[str, Any]:
    return {"mtta_seconds": None, "mttr_seconds": None, "total": 0, "acked": 0, "resolved": 0}


def mtta_mttr(since: str | datetime | None = None, until: str | datetime | None = None,
              by: str | None = None) -> dict[str, Any]:
    if by is not None and by not in _COLS and not _LABEL.match(by):
        raise ValueError(f"invalid group-by: {by!r}")
    if not db.enabled():
        return {"groups": []} if by else _empty()
    key = _COLS.get(by or "", "labels->>%(label)s") if by else "NULL"
    sql = (
        f"SELECT {key} AS key, count(*) AS total, count(acked_at) AS acked,"
        " count(resolved_at) AS resolved,"
        " avg(extract(epoch FROM acked_at - starts_at)) FILTER (WHERE acked_at IS NOT NULL) AS mtta,"
        " avg(extract(epoch FROM resolved_at - starts_at)) FILTER (WHERE resolved_at IS NOT NULL) AS mttr"
        " FROM rst_alerts WHERE (%(since)s::timestamptz IS NULL OR starts_at >= %(since)s)"
        " AND (%(until)s::timestamptz IS NULL OR starts_at <= %(until)s)"
        " GROUP BY 1 ORDER BY total DESC"
    )
    rows = db.rows(sql, {"since": since, "until": until, "label": by})
    out = [{"key": r["key"], "total": r["total"], "acked": r["acked"], "resolved": r["resolved"],
            "mtta_seconds": float(r["mtta"]) if r["mtta"] is not None else None,
            "mttr_seconds": float(r["mttr"]) if r["mttr"] is not None else None} for r in rows]
    if by:
        return {"groups": out}
    if not out:
        return _empty()
    out[0].pop("key")
    return out[0]
