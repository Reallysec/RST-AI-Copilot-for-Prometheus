# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import os
import re as _re
import time as _time
from datetime import datetime as _dt
from typing import Any

from .field_masking import masking_marker


def _env_int(name: str, default: int) -> int:
    """按调用时读，不在 import 期定死 —— 部署改了环境变量不用重开进程，测试也
    不必去 monkeypatch 模块级常量。"""
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        v = int(raw)
    except ValueError:
        return default
    return v if v > 0 else default


# ═══════════════════════════════ PromQL (NL→PromQL) ═══════════════════════════════
#
# The query object the NL→PromQL path generates, shows, lets the operator edit
# and executes:
#     {"expr": "<PromQL>", "type": "instant"|"range",
#      "start": "now-1h", "end": "now", "step": "30s", "time": "now"}
# PromQL itself cannot write; the guard here is about cost (range × step) and
# shape. Parse/type errors are Prometheus' call (prom_client.validate).

_MAX_EXPR_CHARS = 4000
_MAX_POINTS = 11_000  # Prometheus rejects more than 11k points per series
_DUR = _re.compile(r"^(\d+(?:\.\d+)?)(ms|s|m|h|d|w|y)$")
_DUR_S = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "y": 31536000}
_REL = _re.compile(r"^now(?:\s*-\s*(\d+(?:\.\d+)?)(ms|s|m|h|d|w|y))?$")

# Imperative change requests. Prometheus' query API cannot change anything, but
# answering "删除 core-01 的接口" with a query that *looks* like it did is worse
# than refusing. Anchored and narrow on purpose: "关闭的接口有哪些" /
# "drops on core-01" are reads and must pass.
_WRITE_INTENT = _re.compile(
    r"^\s*(?:请|帮我|麻烦你?)?\s*(?:"
    r"(?:删除|删掉|清空|清除|重启|关掉|下发|写入|静默|屏蔽|禁用)"
    r"|(?:关闭|修改|更改)(?!的|了的|过的)"
    r"|(?:delete|remove|restart|reboot|shut\s*down|silence|disable)\b)",
    _re.I,
)


def looks_like_write_request(question: str) -> bool:
    return bool(_WRITE_INTENT.match(question or ""))


def parse_duration_s(token: Any, default: float | None = None) -> float | None:
    if isinstance(token, (int, float)) and not isinstance(token, bool):
        return float(token)
    m = _DUR.match(str(token or "").strip())
    if not m:
        return default
    return float(m.group(1)) * _DUR_S[m.group(2)]


def parse_time(token: Any, now: float | None = None) -> float:
    """'now' / 'now-1h' / epoch seconds / ISO-8601 → epoch seconds. ValueError otherwise."""
    now = _time.time() if now is None else now
    if token is None or token == "":
        return now
    if isinstance(token, (int, float)) and not isinstance(token, bool):
        return float(token)
    s = str(token).strip()
    m = _REL.match(s)
    if m:
        return now - (float(m.group(1)) * _DUR_S[m.group(2)] if m.group(1) else 0.0)
    try:
        return float(s)
    except ValueError:
        pass
    try:
        return _dt.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        raise ValueError(f"invalid time: {s[:40]}") from None


def masked_value_error(value: str) -> ValueError:
    return ValueError(f"expr contains a masked value ({value}), not the real one")


def check_unmasked(expr: str) -> None:
    """ValueError when masking left a marker in the expression."""
    if marker := masking_marker(expr):
        raise masked_value_error(marker)


def normalize_promql(q: Any, now: float | None = None, *, allow_masked: bool = False) -> dict[str, Any]:
    """Validate and normalise a PromQL query object. Raises ValueError.
    `allow_masked`: only for a query that is validated again before it runs.

    For range queries the step is raised (never lowered) so the series fits in
    Prometheus' point limit — the operator asked for that range, refusing it
    would be less useful than a coarser step.
    """
    if not isinstance(q, dict):
        raise ValueError("query must be an object")
    expr = q.get("expr")
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError("expr is empty")
    expr = expr.strip()
    if len(expr) > _MAX_EXPR_CHARS:
        raise ValueError("expr too long")
    if not allow_masked:
        check_unmasked(expr)
    qtype = q.get("type") or "instant"
    if qtype not in ("instant", "range"):
        raise ValueError("type must be instant or range")
    out: dict[str, Any] = {"expr": expr, "type": qtype}
    if qtype == "instant":
        if q.get("time") not in (None, "", "now"):
            parse_time(q["time"], now)
            out["time"] = q["time"]
        return out
    start_tok, end_tok = q.get("start") or "now-1h", q.get("end") or "now"
    start, end = parse_time(start_tok, now), parse_time(end_tok, now)
    if end <= start:
        raise ValueError("end must be after start")
    if end - start > _env_int("RST_PROMQL_MAX_RANGE_DAYS", 31) * 86400.0:
        raise ValueError("range too long")
    step = parse_duration_s(q.get("step"))
    if step is None or step <= 0:
        step = max(15.0, float(round((end - start) / 240)))
    if step < (end - start) / _MAX_POINTS:
        step = float(int((end - start) / _MAX_POINTS) + 1)
    given = parse_duration_s(q.get("step"))
    out.update(start=start_tok, end=end_tok,
               step=q["step"] if given == step else f"{int(step)}s")
    return out
