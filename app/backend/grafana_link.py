# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Grafana deep links (replaces upstream kibana_link.py).

Configuration:
    GRAFANA_URL              the Grafana the operator's *browser* reaches
    GRAFANA_DATASOURCE_UID   Prometheus datasource UID in that Grafana
                             (default "prometheus" — the dev compose provisions
                             it under that UID)
    GRAFANA_ORG_ID           default 1

Links only — no Grafana API calls, so no Grafana credentials are needed. The
`left=` Explore URL form is used because every Grafana from 7.x to current
accepts it (10+ migrates it to `panes=` on load).
"""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import quote, urlencode

DEFAULT_DATASOURCE_UID = "prometheus"


def base_url() -> str:
    return os.environ.get("GRAFANA_URL", "").strip().rstrip("/")


def enabled() -> bool:
    return bool(base_url())


def _range(value: Any) -> str:
    """Epoch seconds → epoch millis string (Grafana's URL unit); strings such
    as "now-1h" pass through."""
    if isinstance(value, (int, float)):
        return str(int(float(value) * 1000))
    return str(value)


def explore_url(
    expr: str | list[str],
    *,
    start: Any = "now-1h",
    end: Any = "now",
    datasource_uid: str | None = None,
    base: str | None = None,
    org_id: int | None = None,
) -> str | None:
    """Explore link showing `expr` (one or several PromQL queries) over the range.
    Returns None when GRAFANA_URL is not configured."""
    root = (base or base_url()).rstrip("/")
    if not root:
        return None
    ds = datasource_uid or os.environ.get("GRAFANA_DATASOURCE_UID", "").strip() or DEFAULT_DATASOURCE_UID
    exprs = [expr] if isinstance(expr, str) else list(expr)
    left = {
        "datasource": ds,
        "queries": [
            {"refId": chr(ord("A") + i), "expr": e, "datasource": {"type": "prometheus", "uid": ds}}
            for i, e in enumerate(exprs[:26])
        ],
        "range": {"from": _range(start), "to": _range(end)},
    }
    org = org_id or int(os.environ.get("GRAFANA_ORG_ID", "1") or 1)
    query = urlencode({"orgId": org, "left": json.dumps(left, separators=(",", ":"))},
                      quote_via=quote)
    return f"{root}/explore?{query}"
