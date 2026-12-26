# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Explain a Prometheus series, or a whole PromQL result set.

Labels are masked (field_masking.LabelMasker) before the model sees them and
hostname aliases are put back in the answer. Output shape is the same for
both flavours so the frontend renders them in one dialog.
"""

import logging
from datetime import datetime
from typing import Any

from .field_masking import LabelMasker
from .llm import parse_json
from .llm_router import get_router
from .network.context import label_masker
from .output_lang import t
from .prompts import (
    build_explain_prompt,
    build_explain_result_prompt,
    explain_result_system_prompt,
    explain_system_prompt,
)
from .rag import augment_prompt_sources
from .settings import product_tz

logger = logging.getLogger("rst.explain")

_VALID_CONFIDENCE = {"low", "medium", "high"}
# Two alert levels (D4) plus info for "normal"; older wording mapped onto them.
_SEVERITY = {"info": "info", "low": "warning", "medium": "warning", "warning": "warning",
             "high": "critical", "critical": "critical"}
MAX_SERIES = 30
MAX_POINTS = 30


def fmt_ts(epoch: float) -> str:
    """Unix seconds → ISO 8601 with offset in the product timezone. The model
    reads this; handed raw epochs it converts them itself and gets them wrong."""
    return datetime.fromtimestamp(float(epoch), product_tz()).isoformat(timespec="seconds")


def summarize_series(s: dict[str, Any]) -> dict[str, Any]:
    """Prometheus vector/matrix element → {metric, value} or {metric, last, min,
    max, points[[iso_time, value]...]} with at most MAX_POINTS evenly spaced samples."""
    out: dict[str, Any] = {"metric": dict(s.get("metric") or {})}
    if "values" in s and isinstance(s["values"], list):
        vals = s["values"]
        nums = [float(v[1]) for v in vals if _isnum(v[1])]
        if nums:
            out.update(last=nums[-1], min=min(nums), max=max(nums))
        stride = max(1, len(vals) // MAX_POINTS)
        out["points"] = [[fmt_ts(ts), v] for ts, v in vals[::stride]][:MAX_POINTS]
    elif "value" in s:
        out["value"] = s["value"][1] if isinstance(s["value"], list) else s["value"]
    return out


def _isnum(v: Any) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


async def explain_series(series: dict[str, Any]) -> dict[str, Any]:
    masker = await label_masker()
    s = summarize_series(series) if ("metric" in series) else {"metric": series}
    masker.learn_deep(s["metric"])
    masked = {**s, "metric": masker.mask_labels(s["metric"])}
    prompt = build_explain_prompt(masked)
    # masked too: the text goes to the embedding service
    query = " ".join(str(v) for v in masked["metric"].values())[:300]
    return await _run(explain_system_prompt(), prompt, masker, query,
                      t("模型本次输出无法解析,未能生成解读。请重试。",
                        "The model output could not be parsed, so no explanation was produced. Please retry."))


async def explain_result(question: str, query: dict[str, Any], result: list[dict[str, Any]],
                         total: int | None = None) -> dict[str, Any]:
    masker = await label_masker()
    series = [summarize_series(s) for s in result[:MAX_SERIES]]
    masker.learn_deep([s["metric"] for s in series], query)
    masker.learn_text(question)
    masker.learn_expr(*query.values())
    question, query = masker.mask_text(question), masker.mask_obj(query)
    masked = [{**s, "metric": masker.mask_labels(s["metric"])} for s in series]
    prompt = build_explain_result_prompt(question, query, masked,
                                         total if total is not None else len(result))
    return await _run(explain_result_system_prompt(), prompt, masker, question,
                      t("模型本次输出无法解析,未能生成结果解读。请重试。",
                        "The model output could not be parsed, so no result explanation was produced. "
                        "Please retry."))


async def _run(system: str, user_prompt: str, masker: LabelMasker, retrieval: str,
               fallback: str) -> dict[str, Any]:
    """LLM call + normalize; a provider failure or unparseable reply degrades
    to a structurally valid result flagged `degraded` (raw output stays in the log)."""
    user_prompt, sources = await augment_prompt_sources(user_prompt, top_k=3,
                                                        retrieval_query=retrieval, masker=masker)
    raw = ""
    try:
        resp, _provider = await get_router().chat_completion(
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user_prompt}],
            temperature=0, reasoning="none",
        )
        if not resp.choices:
            raise ValueError("model returned no choices")
        raw = resp.choices[0].message.content or ""
        result = masker.unmask(_normalize(parse_json(raw)))
        result["degraded"] = False
    except Exception as e:  # noqa: BLE001
        logger.warning("explain LLM call/output failed (%s); raw (first 1500): %s", e, raw[:1500])
        result = _normalize({})
        result["degraded"] = True
        result["summary"] = fallback
    result["rag_chunks_used"] = len(sources)
    result["kb_sources"] = sources
    return result


def _normalize(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "summary": _clip(payload.get("summary", ""), 600),
        "log_type": _clip(payload.get("log_type", "unknown") or "unknown", 80),
        "key_fields": [], "indicators": [], "investigation": [],
        "severity": "info", "confidence": "medium",
    }
    kf = payload.get("key_fields")
    if isinstance(kf, list):
        for item in kf[:12]:
            if isinstance(item, dict) and item.get("name"):
                out["key_fields"].append({
                    "name": _clip(str(item["name"]), 100),
                    "value": _clip("" if item.get("value") is None else str(item.get("value")), 200),
                    "why": _clip(str(item.get("why", "") or ""), 300),
                })
    for k in ("indicators", "investigation"):
        v = payload.get(k)
        if isinstance(v, list):
            out[k] = [_clip(str(x), 300) for x in v[:8] if x is not None and str(x).strip()]
    sev = payload.get("severity")
    if isinstance(sev, str) and sev in _SEVERITY:
        out["severity"] = _SEVERITY[sev]
    conf = payload.get("confidence")
    if isinstance(conf, str) and conf in _VALID_CONFIDENCE:
        out["confidence"] = conf
    return out


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    return s if len(s) <= max_len else s[: max_len - 1] + "…"
