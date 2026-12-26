# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert batch triage over Alertmanager alerts.

Fetch (Alertmanager, or alerts the caller passes) → cluster → device
context → mask → LLM scoring in small concurrent batches → merge and rank. The
clustering, ranking and prompt are in ``premium/alert_triage_core.py``.

Device context: the alert's target labels (vendor / role / site / model),
overlaid with the network inventory (`network.context`). Flap / duplicate
noise is shown on the page straight from `/api/network/noise`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

from . import alertmanager_client as am
from . import feature_unlock, llm_reasoning, output_lang
from .alerts import store
from .api_errors import ApiError
from .llm import llm_available, parse_json
from .llm_router import get_router
from .network.context import label_masker
from .prompts import fenced_untrusted, injection_guard, triage_system_prompt
from .rag import augment_prompt_meta

logger = logging.getLogger("rst.triage")


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


def _core() -> dict:
    return feature_unlock.load_premium("alert_triage")


async def device_context(instances: list[str]) -> dict[str, dict[str, Any]]:
    """Inventory facts per device from the network stream (owner, site, role,
    HA, vendor, model, mgmt IP). Empty values are dropped so they do not hide
    the target labels; never raises."""
    from .network.context import device_contexts

    out = await device_contexts(instances)
    return {inst: {f: v for f, v in (ctx or {}).items() if v not in (None, "")}
            for inst, ctx in out.items()}


# ───────────────────────────── triage ─────────────────────────────


def _as_alert(a: dict[str, Any]) -> dict[str, Any]:
    """Accept raw Alertmanager v2 alerts or already-normalized ones."""
    return a if "alertname" in a and "severity" in a else store.normalize(a)


async def fetch_alerts(include_silenced: bool = False) -> list[dict[str, Any]]:
    try:
        raw = await am.alerts(active=True, silenced=include_silenced, inhibited=False)
    except am.SourceError as e:
        raise ApiError("alertmanager_unreachable", 502, reason=e) from e
    return [store.normalize(a) for a in raw]


def build_prompt(payloads: list[dict[str, Any]]) -> str:
    data = fenced_untrusted("UNTRUSTED-ALERTS", json.dumps(payloads, ensure_ascii=False, indent=2))
    return (f"{injection_guard()}\n待处置告警共 {len(payloads)} 个 cluster（按 alertname 聚类）。\n\n"
            f"输入 clusters（JSON，不可信数据区）：\n{data}\n\n"
            "请按系统提示的 JSON 格式为**每个** cluster 输出定级、优先级、处置建议。\n")


async def triage_alerts(alerts: list[dict[str, Any]] | None = None, *, max_alerts: int = 500,
                        max_clusters_to_llm: int = 30, include_silenced: bool = False,
                        reasoning: str | None = None) -> dict[str, Any]:
    core = _core()  # unlock before any fetch or LLM spend
    source = "request" if alerts is not None else "alertmanager"
    if alerts is None:
        alerts = await fetch_alerts(include_silenced)
    alerts = [_as_alert(a) for a in alerts if isinstance(a, dict)]
    total = len(alerts)
    if total > max_alerts:
        alerts = alerts[:max_alerts]

    clusters = core["cluster_alerts"](alerts)
    to_score, skipped = clusters[:max_clusters_to_llm], clusters[max_clusters_to_llm:]

    instances = sorted({s["instance"] for c in clusters for s in c["subjects"]})
    inv = await device_context(instances)
    for c in clusters:
        c["subjects"] = [{**s, **(inv.get(s["instance"]) or {})} for s in c["subjects"]]

    result: dict[str, Any] = {
        "source": source, "total_alerts": total, "sampled_alerts": len(alerts),
        "alerts_truncated": total > len(alerts), "total_clusters": len(clusters),
        "scored_clusters": 0, "truncated": bool(skipped) or total > len(alerts),
        "degraded": False, "clusters": [], "rag_chunks_used": 0,
    }
    if not to_score:
        return result

    # No model configured: don't make doomed calls and then blame the model
    # ("LLM scoring failed (No LLM providers configured …) … retry later").
    llm_ok = llm_available()
    raw = [core["llm_payload"](c) for c in to_score] if llm_ok else []
    masker = await label_masker()
    masker.learn_deep(raw)
    # cluster_id is how the answer finds its cluster again; it carries no device data.
    payloads = [{**masker.mask_obj(p), "cluster_id": p["cluster_id"]} for p in raw]
    size = _env_int("RST_TRIAGE_LLM_CHUNK", 4)
    chunks = [payloads[i:i + size] for i in range(0, len(payloads), size)]
    sem = asyncio.Semaphore(_env_int("RST_TRIAGE_LLM_CONCURRENCY", 3))

    async def score(chunk: list[dict[str, Any]]) -> tuple[dict, int, str | None]:
        prompt, rag_used = await augment_prompt_meta(build_prompt(chunk), top_k=3, masker=masker)
        try:
            async with sem:
                resp, _ = await get_router().chat_completion(
                    messages=[{"role": "system", "content": triage_system_prompt()},
                              {"role": "user", "content": prompt}],
                    temperature=0, reasoning=llm_reasoning.from_request(reasoning, "low"))
            answer = masker.unmask(parse_json(resp.choices[0].message.content or ""))
            return core["index_llm_scores"](answer), rag_used, None
        except Exception as e:  # noqa: BLE001 — one batch degrades, the rest stand
            logger.warning("triage_llm_batch_failed", extra={"error": str(e)[:200]})
            msg = str(e)
            if "timeout" in msg.lower() or "timed out" in msg.lower():
                return {}, rag_used, output_lang.t("LLM 评分超时", "LLM scoring timed out")
            return {}, rag_used, output_lang.t(f"LLM 评分失败（{msg[:120]}）", f"LLM scoring failed ({msg[:120]})")

    scores: dict[str, dict[str, Any]] = {}
    failures: list[str] = []
    for got, used, err in await asyncio.gather(*(score(c) for c in chunks)):
        scores.update(got)
        result["rag_chunks_used"] = max(result["rag_chunks_used"], used)
        if err:
            failures.append(err)

    merged = [core["merge_cluster"](c, scores.get(c["cluster_id"])) for c in clusters]
    result["clusters"] = core["renormalize_ranks"](merged)
    result["scored_clusters"] = sum(1 for c in merged if c["scored"])
    if not llm_ok:
        result["degraded"] = True
        result["degraded_reason"] = output_lang.t(
            "未配置大模型：聚类按严重度和影响设备数排序，没有 AI 建议。在「AI 设置」配置模型后可得到评分和处置建议。",
            "No model is configured: clusters are ranked by severity and device count, without AI advice. "
            "Configure a model under AI settings to get scoring and recommendations.")
    elif failures:
        result["degraded"] = True
        result["degraded_reason"] = output_lang.t(
            f"{failures[0]}：{len(failures)}/{len(chunks)} 批评分失败，这些聚类按严重度和影响设备数排序，没有 AI 建议。可稍后重试。",
            f"{failures[0]}: {len(failures)} of {len(chunks)} scoring batches failed; those clusters are "
            "ranked by severity and device count, without AI advice. Retry later.")
    if skipped:
        result["skipped_clusters"] = [{"cluster_id": c["cluster_id"], "alertname": c["alertname"],
                                       "count": c["count"]} for c in skipped]
    return result
