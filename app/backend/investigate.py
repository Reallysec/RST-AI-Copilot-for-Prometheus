# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert investigation (single-shot): take an Alertmanager alert, pull live
evidence from Prometheus around the device / interface it names, add the
matching runbook and KB chunks, and ask the model for a root-cause verdict.

Input alert shapes accepted:
  * Alertmanager v2: {"labels": {...}, "annotations": {...}, "startsAt", "generatorURL"}
  * flat labels:     {"alertname", "instance", "ifName", ..., "summary"?}

Everything sent to the model is masked with field_masking.LabelMasker; hostname
aliases are reversed in the verdict before it is returned.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import llm_reasoning, output_lang, prom_client
from .explain import fmt_ts, summarize_series
from .field_masking import LabelMasker
from .llm import llm_available, parse_json
from .network.context import label_masker
from .llm_router import get_router
from .prompts import build_investigate_prompt, investigate_system_prompt
from .rag import augment_with, retrieve_sources, runbook_chunks_for_alert, source_refs

logger = logging.getLogger("rst.investigate")

ProgressCb = Callable[[dict[str, Any]], Awaitable[None]] | None

_STAGE_EN = {
    "context": "Fetching live metrics",
    "rag": "Knowledge base search",
    "retrieve": "Gathering evidence",
    "analyze": "AI analysis",
}


async def emit_stage(progress: ProgressCb, key: str, label: str, status: str,
                     detail: str | None = None) -> None:
    """Push one pipeline-stage marker to the progress sink, if any. Best-effort."""
    if progress is None:
        return
    evt: dict[str, Any] = {"type": "stage", "key": key,
                           "label": output_lang.t(label, _STAGE_EN.get(key, label)), "status": status}
    if detail is not None:
        evt["detail"] = detail
    try:
        await progress(evt)
    except Exception as e:  # noqa: BLE001
        logger.debug("progress emit failed (%s); ignoring", e)


_VALID_SEVERITY = {"critical", "warning"}
_SEV_MAP = {"high": "critical", "critical": "critical", "info": "warning", "low": "warning",
            "medium": "warning", "warning": "warning"}
_VALID_CONFIDENCE = {"low", "medium", "high"}

# Kept for incident_report (delivery stream): where a "subject" lives in an alert.
_SUBJECT_FIELDS = ["instance", "device", "labels.instance", "host", "target"]
_MAX_EVIDENCE_SERIES = 10
# Rule pack (network-transceiver): a receive power at or below this is "no light" (port down),
# not a level. Trends leave those readings out, or a dimming optic reads as one cliff.
NO_LIGHT_DBM = -30
# How far before the alert the port's history is fetched: a fading optic or rising CRC count
# usually starts well before the interface finally drops.
HISTORY_MINUTES = 180


def _get_nested(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for p in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def flatten_alert(alert: Any) -> dict[str, Any]:
    """→ {"labels": {...}, "annotations": {...}, "startsAt": str|None, "expr": str|None}."""
    a = alert.get("_source") if isinstance(alert, dict) and "_source" in alert else alert
    if not isinstance(a, dict):
        a = {}
    if isinstance(a.get("labels"), dict):
        labels = {k: str(v) for k, v in a["labels"].items()}
        ann = {k: str(v) for k, v in (a.get("annotations") or {}).items()}
    else:
        ann_keys = {"summary", "description", "runbook_url", "runbook"}
        labels = {k: str(v) for k, v in a.items()
                  if isinstance(v, (str, int, float)) and k not in ann_keys
                  and k not in ("startsAt", "activeAt", "generatorURL", "expr", "value")}
        ann = {k: str(a[k]) for k in ann_keys if a.get(k)}
        if isinstance(a.get("annotations"), dict):
            ann.update({k: str(v) for k, v in a["annotations"].items()})
    expr = a.get("expr")
    gen = a.get("generatorURL") or ""
    if not expr and gen:
        try:
            expr = (parse_qs(urlparse(gen).query).get("g0.expr") or [None])[0]
        except ValueError:
            expr = None
    return {"labels": labels, "annotations": ann,
            "startsAt": a.get("startsAt") or a.get("activeAt"), "expr": expr}


def _q(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"')


def evidence_queries(fa: dict[str, Any]) -> list[str]:
    """The PromQL we always run for an alert, before any model is involved."""
    lab = fa["labels"]
    inst = lab.get("instance") or lab.get("device")
    out: list[str] = []
    if fa.get("expr"):
        out.append(fa["expr"])
    if inst:
        i = f'instance="{_q(inst)}"'
        out += [f"up{{{i}}}", f"probe_success{{{i}}}", f"scrape_duration_seconds{{{i}}}",
                f"network:device_cpu_usage:max_percent{{{i}}}",
                f"network:device_memory_usage:max_percent{{{i}}}",
                f"network:device_temperature:max_celsius{{{i}}}",
                f"count by (instance) (ifOperStatus{{{i}}} == 2 and on(instance, ifIndex) ifAdminStatus{{{i}}} == 1)"]
        if lab.get("ifIndex") or lab.get("ifName"):
            k, v = ("ifIndex", lab["ifIndex"]) if lab.get("ifIndex") else ("ifName", lab["ifName"])
            s = f'{i}, {k}="{_q(v)}"'
            out += [f"ifOperStatus{{{s}}}", f"ifAdminStatus{{{s}}}", f"ifLastChange{{{s}}}",
                    f"rate(ifHCInOctets{{{s}}}[5m]) * 8", f"rate(ifHCOutOctets{{{s}}}[5m]) * 8",
                    f"rate(ifInErrors{{{s}}}[5m])", f"rate(ifInDiscards{{{s}}}[5m])"]
        # Optics: an interface alert on a fibre port is often a fading optic underneath.
        port = lab.get("port") or lab.get("ifName")
        if port:
            p = f'{i}, port="{_q(port)}"'
            out += [f"network:transceiver_rx_power:dbm{{{p}}}", f"network:transceiver_rx_power_low_warn:dbm{{{p}}}",
                    f"deriv((network:transceiver_rx_power:dbm{{{p}}} > {NO_LIGHT_DBM})[1h:1m]) * 3600"]
        if lab.get("bgpPeerRemoteAddr"):
            b = f'{i}, bgpPeerRemoteAddr="{_q(lab["bgpPeerRemoteAddr"])}"'
            out += [f"bgpPeerState{{{b}}}", f"increase(bgpPeerFsmEstablishedTransitions{{{b}}}[1h])",
                    f"bgpPeerFsmEstablishedTime{{{b}}}"]
    return out


def history_queries(fa: dict[str, Any]) -> list[str]:
    """Port-level series run as ranges over the HISTORY_MINUTES before the alert, so the
    model sees how the port got here (with timestamps), not only where it is now: receive
    power while there was light, and the input error rate."""
    lab = fa["labels"]
    inst = lab.get("instance") or lab.get("device")
    if not inst:
        return []
    i = f'instance="{_q(inst)}"'
    out: list[str] = []
    port = lab.get("port") or lab.get("ifName")
    if port:
        out.append(f'network:transceiver_rx_power:dbm{{{i}, port="{_q(port)}"}} > {NO_LIGHT_DBM}')
    if lab.get("ifIndex") or lab.get("ifName"):
        k, v = ("ifIndex", lab["ifIndex"]) if lab.get("ifIndex") else ("ifName", lab["ifName"])
        out.append(f'rate(ifInErrors{{{i}, {k}="{_q(v)}"}}[5m])')
    return out


def _parse_ts(v: Any) -> float | None:
    if not v:
        return None
    try:
        ts = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


def _model_time(v: Any) -> Any:
    """startsAt in the same timezone as the evidence points (explain.fmt_ts)."""
    ts = _parse_ts(v)
    return fmt_ts(ts) if ts is not None else v


async def run_evidence(fa: dict[str, Any], window_minutes: int) -> list[dict[str, Any]]:
    """Execute evidence_queries, then history_queries. The alert's own expression runs as a
    range around the alert start (that is what "what happened" means), the history queries
    as ranges from HISTORY_MINUTES before it to the end of that window; the rest are current values.
    Queries that fail or return nothing are dropped."""
    out: list[dict[str, Any]] = []
    start = _parse_ts(fa.get("startsAt"))
    now = time.time()
    instant = evidence_queries(fa)
    history = history_queries(fa)
    for i, expr in enumerate(instant + history):
        try:
            if i == 0 and fa.get("expr"):
                lo = (start or now) - window_minutes * 60
                hi = min(now, (start or now) + window_minutes * 60)
                res = await prom_client.query_range(expr, lo, max(hi, lo + 60), max(15, int((hi - lo) / 120)))
            elif i >= len(instant):
                # Ends with the alert window, not at now: for an alert open for days a range up
                # to now would stretch the step to hours and flatten the fade before the drop.
                lo = (start or now) - HISTORY_MINUTES * 60
                hi = min(now, (start or now) + window_minutes * 60)
                res = await prom_client.query_range(expr, lo, max(hi, lo + 60), max(15, int((hi - lo) / 120)))
            else:
                res = await prom_client.query(expr)
        except prom_client.SourceError as e:
            logger.debug("evidence query failed %s: %s", expr, e)
            continue
        series = res.get("result") or []
        if res.get("resultType") == "scalar":
            series = [{"metric": {}, "value": series}]
        if series:
            out.append({"query": expr, "series_count": len(series),
                        "result": [summarize_series(s) for s in series[:_MAX_EVIDENCE_SERIES]]})
    return out


def mask_evidence(masker: LabelMasker, fa: dict[str, Any], evidence: list[dict[str, Any]]
                  ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    masker.learn_deep(fa["labels"], fa["annotations"], [e["query"] for e in evidence],
                      [s["metric"] for e in evidence for s in e["result"]])
    alert = {"labels": masker.mask_labels(fa["labels"]),
             "annotations": {k: masker.mask_text(v) for k, v in fa["annotations"].items()},
             "startsAt": _model_time(fa.get("startsAt"))}
    ev = [{"query": masker.mask_text(e["query"]), "series_count": e["series_count"],
           "result": [{**s, "metric": masker.mask_labels(s["metric"])} for s in e["result"]]}
          for e in evidence]
    return alert, ev


async def kb_for_alert(fa: dict[str, Any], masker: LabelMasker) -> list[dict[str, Any]]:
    """Runbook(s) listing this alert, then similarity hits; de-duplicated by doc."""
    lab, ann = fa["labels"], fa["annotations"]
    lang = "en" if output_lang.current() == "en" else "zh"
    hits = await runbook_chunks_for_alert(lab.get("alertname", ""), lang)
    query = " ".join(x for x in (lab.get("alertname"), ann.get("summary"), ann.get("description")) if x)
    masker.learn_deep(lab, ann)
    query = masker.mask_text(query)  # it goes to the embedding service
    seen = {h["doc_id"] for h in hits}
    for h in await retrieve_sources(query or "network alert", top_k=3):
        if h["doc_id"] not in seen:
            hits.append(h)
            seen.add(h["doc_id"])
    return hits[:5]


async def investigate_alert(alert: dict[str, Any], index: str | None = None, window_minutes: int = 30,
                            progress: ProgressCb = None, reasoning: str | None = None) -> dict[str, Any]:
    """Single-shot investigation. `index` is ignored (kept for older callers)."""
    system_prompt = investigate_system_prompt()
    fa = flatten_alert(alert)
    await emit_stage(progress, "context", "拉取实时指标", "active")
    evidence = await run_evidence(fa, window_minutes)
    await emit_stage(progress, "context", "拉取实时指标", "done",
                     output_lang.t(f"{len(evidence)} 条查询有数据", f"{len(evidence)} queries returned data"))
    await emit_stage(progress, "rag", "知识库检索", "active")
    masker = await label_masker()
    kb = await kb_for_alert(fa, masker)
    await emit_stage(progress, "rag", "知识库检索", "done",
                     output_lang.t(f"{len(kb)} 段", f"{len(kb)} passages"))

    m_alert, m_ev = mask_evidence(masker, fa, evidence)
    user_prompt = augment_with(build_investigate_prompt(m_alert, m_ev, window_minutes), kb, masker)
    await emit_stage(progress, "analyze", "AI 分析中", "active")

    if not llm_available():
        return finish(heuristic_verdict(fa, evidence, kb), evidence, kb, degraded=True, reason="no_llm")
    raw = ""
    try:
        resp, _provider = await get_router().chat_completion(
            messages=[{"role": "system", "content": system_prompt},
                      {"role": "user", "content": user_prompt}],
            temperature=0, reasoning=llm_reasoning.from_request(reasoning, "high"),
        )
        if not resp.choices:
            raise ValueError("model returned no choices")
        raw = resp.choices[0].message.content or ""
        result = masker.unmask(_normalize(parse_json(raw)))
        return finish(result, evidence, kb, degraded=False)
    except Exception as e:  # noqa: BLE001
        logger.warning("investigate LLM call/output failed (%s); raw (first 1500): %s", e, raw[:1500])
        return finish(_degraded_result(), evidence, kb, degraded=True, reason="llm_failed")


def finish(result: dict[str, Any], evidence: list[dict[str, Any]], kb: list[dict[str, Any]],
           degraded: bool, reason: str | None = None) -> dict[str, Any]:
    """Attach what the verdict rests on: the queries run and the KB documents used.
    `degraded_reason` (no_llm / llm_failed / timeout) lets the UI say *why*: "no model
    configured" is not "the model returned garbage"."""
    result["degraded"] = degraded
    if degraded and reason:
        result["degraded_reason"] = reason
    result["context_count"] = len(evidence)
    result["evidence"] = [{"query": e["query"], "series_count": e["series_count"]} for e in evidence]
    result["rag_chunks_used"] = len(kb)
    result["kb_sources"] = source_refs(kb)
    return result


def heuristic_verdict(fa: dict[str, Any], evidence: list[dict[str, Any]],
                      kb: list[dict[str, Any]]) -> dict[str, Any]:
    """No model configured: report the evidence itself, no conclusions."""
    lab = fa["labels"]
    t = output_lang.t
    sig = []
    for e in evidence[:8]:
        vals = []
        for s in e["result"][:3]:
            v = s.get("value", s.get("last"))
            vals.append(str(v))
        sig.append({"signal": e["query"], "evidence": ", ".join(vals)})
    out = _normalize({
        "summary": t(f"未配置模型，未做根因推断。告警 {lab.get('alertname', '?')}（{lab.get('instance', '-')}）"
                     f"的实时指标证据见下，运维手册见引用。",
                     f"No model configured, so no root-cause inference. Live evidence for "
                     f"{lab.get('alertname', '?')} ({lab.get('instance', '-')}) is below; runbooks are cited."),
        "alert_type": lab.get("alertname") or "unknown",
        "severity": lab.get("severity") or "warning",
        "correlated_signals": sig,
        "affected_targets": [{"type": "device", "id": lab["instance"]}] if lab.get("instance") else [],
        "recommended_actions": [t(f"按运维手册「{h.get('title')}」排查", f"Follow runbook \"{h.get('title')}\"")
                                for h in kb[:3]],
        "confidence": "low",
    })
    return out


def _degraded_result() -> dict[str, Any]:
    result = _normalize({})
    result["summary"] = output_lang.t(
        "模型本次输出无法解析,未能生成调查结论。请重试,或换一条告警再试。",
        "The model's output could not be parsed, so no conclusion was produced. Retry, or try another alert.")
    return result


_ISO_PREFIX = re.compile(r"^\s*(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?)")


def _split_timeline_time(raw: object) -> tuple[str, str]:
    text = str(raw or "").strip()
    if not text:
        return "", ""
    m = _ISO_PREFIX.match(text)
    if not m:
        return "", _clip(text, 80)
    return m.group(1), _clip(text[m.end():].strip(" \t~-–—>至到"), 80)


def _items(payload: dict[str, Any], key: str, fields: dict[str, int], cap: int) -> list[dict[str, str]]:
    out = []
    v = payload.get(key)
    if isinstance(v, list):
        for item in v[:cap]:
            if isinstance(item, dict):
                out.append({f: _clip(item.get(f, ""), n) for f, n in fields.items()})
    return out


def _normalize(payload: dict[str, Any]) -> dict[str, Any]:
    sev = payload.get("severity")
    conf = payload.get("confidence")
    out: dict[str, Any] = {
        "summary": _clip(payload.get("summary"), 600),
        "alert_type": _clip(payload.get("alert_type") or "unknown", 80),
        "severity": _SEV_MAP.get(sev, "warning") if isinstance(sev, str) else "warning",
        "is_likely_false_positive": bool(payload.get("is_likely_false_positive", False)),
        "false_positive_reason": _clip(payload.get("false_positive_reason") or "", 400),
        "timeline": [],
        "correlated_signals": _items(payload, "correlated_signals", {"signal": 300, "evidence": 500}, 8),
        "probable_causes": _items(payload, "probable_causes", {"id": 20, "name": 120, "evidence": 500}, 4),
        "affected_targets": _items(payload, "affected_targets", {"type": 20, "id": 200}, 10),
        "recommended_actions": [],
        "confidence": conf if isinstance(conf, str) and conf in _VALID_CONFIDENCE else "medium",
    }
    tl = payload.get("timeline")
    if isinstance(tl, list):
        for item in tl[:8]:
            if isinstance(item, dict):
                ts, extra = _split_timeline_time(item.get("time", ""))
                event = _clip(item.get("event", ""), 300)
                out["timeline"].append({"time": ts, "event": _clip(f"（{extra}）{event}", 300) if extra else event})
    ra = payload.get("recommended_actions")
    if isinstance(ra, list):
        out["recommended_actions"] = [_clip(str(x), 300) for x in ra[:6] if x is not None and str(x).strip()]
    return out


def _clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    return s if len(s) <= max_len else s[: max_len - 1] + "…"
