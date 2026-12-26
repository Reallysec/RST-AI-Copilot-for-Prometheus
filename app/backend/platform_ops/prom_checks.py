# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Prometheus / Alertmanager self-check (decision 2d) behind /api/platform/*.
Report shape, shared with the page, the interpretation layer and the audit trail:

    {generated_at, verdict, counts, checks: [{id, title, verdict, summary, detail, advice}]}

Deterministic, read-only, every check degrades to UNKNOWN on its own.
Thresholds are env-tunable (RST_OPS_*).
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any

from .. import alertmanager_client, output_lang, prom_client

logger = logging.getLogger("rst.platform_ops.prom")

OK, WARN, FAIL, UNKNOWN = "ok", "warn", "fail", "unknown"
_SEVERITY = {OK: 0, UNKNOWN: 1, WARN: 2, FAIL: 3}


def _env_num(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, "").strip())
        return v if v > 0 else default
    except ValueError:
        return default


def head_series_warn() -> float:
    return _env_num("RST_OPS_HEAD_SERIES_WARN", 2_000_000)


def metric_series_warn() -> float:
    return _env_num("RST_OPS_METRIC_SERIES_WARN", 100_000)


def label_values_warn() -> float:
    return _env_num("RST_OPS_LABEL_VALUES_WARN", 10_000)


def scrape_fail_ratio_fail() -> float:
    return _env_num("RST_OPS_SCRAPE_FAIL_RATIO", 0.2)


_TITLES = {
    "prometheus": ("Prometheus 服务", "Prometheus server"),
    "tsdb_head": ("TSDB 头部序列数", "TSDB head series"),
    "cardinality": ("高基数指标排行", "High-cardinality metrics"),
    "rule_evaluation": ("规则评估耗时与错误", "Rule evaluation time and errors"),
    "scrape_health": ("抓取失败率", "Scrape failure rate"),
    "alertmanager_cluster": ("Alertmanager 集群状态", "Alertmanager cluster"),
    "alertmanager_delivery": ("告警投递链路", "Alert delivery path"),
}


def _t(zh: str, en: str) -> str:
    return output_lang.t(zh, en)


def _result(id_: str, verdict: str, summary: str, detail: dict, advice: str = "") -> dict:
    zh, en = _TITLES[id_]
    return {"id": id_, "title": _t(zh, en), "verdict": verdict, "summary": summary,
            "detail": detail, "advice": advice}


def _unknown(id_: str, reason: str) -> dict:
    return _result(id_, UNKNOWN, _t(f"无法检查：{reason}", f"Could not check: {reason}"), {})


# ───────────────────────────── pure verdicts ─────────────────────────────


def judge_prometheus(info: dict) -> dict:
    v = info.get("version", "?")
    return _result("prometheus", OK, _t(f"在线，版本 {v}", f"Up, version {v}"), {"buildinfo": info})


def judge_tsdb(tsdb: dict) -> list[dict]:
    head = tsdb.get("headStats") or {}
    n = int(head.get("numSeries") or 0)
    lim = head_series_warn()
    verdict = WARN if n > lim else OK
    head_r = _result(
        "tsdb_head", verdict,
        _t(f"头部 {n:,} 条序列，{int(head.get('chunkCount') or 0):,} 个 chunk",
           f"{n:,} head series, {int(head.get('chunkCount') or 0):,} chunks"),
        {"head": head, "warn_above": lim},
        _t("序列数过高会推高内存。先看下面的高基数排行，按需在抓取配置里用 metric_relabel_configs 丢弃不用的指标或标签。",
           "High series counts drive memory. Check the cardinality ranking below and drop unused metrics/labels with metric_relabel_configs.")
        if verdict != OK else "",
    )
    top = tsdb.get("seriesCountByMetricName") or []
    labels = tsdb.get("labelValueCountByLabelName") or []
    hot_m = [m for m in top if m.get("value", 0) > metric_series_warn()]
    hot_l = [lb for lb in labels if lb.get("value", 0) > label_values_warn()]
    card = _result(
        "cardinality", WARN if (hot_m or hot_l) else OK,
        _t(f"{len(hot_m)} 个指标、{len(hot_l)} 个标签超过阈值；最多的是 {top[0]['name']}（{top[0]['value']:,} 条）",
           f"{len(hot_m)} metrics and {len(hot_l)} labels over threshold; largest is {top[0]['name']} ({top[0]['value']:,})")
        if top else _t("没有序列统计", "No series statistics"),
        {"top_metrics": top[:10], "top_labels": labels[:10],
         "metric_warn_above": metric_series_warn(), "label_warn_above": label_values_warn()},
        _t("高基数标签（如会话 ID、IP、时间戳）不应作为标签采集；在 snmp_exporter 的 lookups / overrides 或 relabel 里去掉。",
           "High-cardinality labels (session ids, IPs, timestamps) do not belong in labels; drop them in snmp_exporter lookups/overrides or relabeling.")
        if (hot_m or hot_l) else "",
    )
    return [head_r, card]


def judge_rules(rules: dict) -> dict:
    groups = rules.get("groups") or []
    slow, errors = [], []
    for g in groups:
        interval = float(g.get("interval") or 0)
        took = float(g.get("evaluationTime") or 0)
        if interval and took > 0.5 * interval:
            slow.append({"group": g.get("name"), "file": g.get("file"), "seconds": round(took, 3),
                         "interval": interval, "over": took > interval})
        for r in g.get("rules") or []:
            if r.get("health") == "err":
                errors.append({"group": g.get("name"), "rule": r.get("name"), "error": r.get("lastError")})
    n_rules = sum(len(g.get("rules") or []) for g in groups)
    verdict = FAIL if errors or any(s["over"] for s in slow) else (WARN if slow else OK)
    return _result(
        "rule_evaluation", verdict,
        _t(f"{len(groups)} 组 {n_rules} 条规则；{len(errors)} 条评估出错，{len(slow)} 组耗时超过间隔一半",
           f"{len(groups)} groups, {n_rules} rules; {len(errors)} failing, {len(slow)} groups over half their interval"),
        {"errors": errors[:20], "slow_groups": slow[:20],
         "slowest": sorted(({"group": g.get("name"), "seconds": g.get("evaluationTime")} for g in groups),
                           key=lambda x: -(x["seconds"] or 0))[:5]},
        _t("评估出错的规则不会告警：在告警规则页修正表达式。耗时超过间隔的组会漏评估：拆分组或给重查询加记录规则。",
           "Failing rules never fire: fix them on the alert-rules page. Groups slower than their interval skip evaluations: split them or add recording rules.")
        if verdict != OK else "",
    )


def judge_targets(targets: dict) -> dict:
    active = targets.get("activeTargets") or []
    by_job: dict[str, dict[str, int]] = {}
    down = []
    near_timeout = []
    for t in active:
        job = (t.get("labels") or {}).get("job") or t.get("scrapePool", "")
        j = by_job.setdefault(job, {"total": 0, "down": 0})
        j["total"] += 1
        if t.get("health") != "up":
            j["down"] += 1
            down.append({"job": job, "instance": (t.get("labels") or {}).get("instance"),
                         "error": (t.get("lastError") or "")[:200]})
        dur, timeout = t.get("lastScrapeDuration"), t.get("scrapeTimeout")
        try:
            secs = float(str(timeout).rstrip("s")) if timeout else 0
            if secs and dur and float(dur) > 0.8 * secs:
                near_timeout.append({"job": job, "instance": (t.get("labels") or {}).get("instance"),
                                     "seconds": round(float(dur), 2), "timeout": secs})
        except ValueError:
            pass
    total = len(active)
    ratio = len(down) / total if total else 0.0
    verdict = FAIL if ratio >= scrape_fail_ratio_fail() else (WARN if down or near_timeout else OK)
    return _result(
        "scrape_health", verdict,
        _t(f"{total} 个抓取目标，{len(down)} 个失败（{ratio:.0%}），{len(near_timeout)} 个接近超时",
           f"{total} targets, {len(down)} failing ({ratio:.0%}), {len(near_timeout)} near timeout"),
        {"by_job": by_job, "down": down[:50], "near_timeout": near_timeout[:50], "ratio": ratio},
        _t("SNMP 目标失败先确认设备 ICMP 是否通、community/v3 凭据和 ACL；接近超时的调大 scrape_timeout 或拆分 snmp_exporter 模块。",
           "For failing SNMP targets check ICMP reachability, community/v3 credentials and ACLs; for near-timeout ones raise scrape_timeout or split snmp_exporter modules.")
        if verdict != OK else "",
    )


def judge_am(status: dict) -> dict:
    cluster = status.get("cluster") or {}
    st = cluster.get("status") or "?"
    peers = cluster.get("peers") or []
    ver = (status.get("versionInfo") or {}).get("version", "?")
    verdict = OK if st in ("ready", "disabled") else WARN
    return _result(
        "alertmanager_cluster", verdict,
        _t(f"集群状态 {st}，{len(peers)} 个成员，版本 {ver}", f"Cluster {st}, {len(peers)} peers, version {ver}"),
        {"status": st, "peers": [p.get("name") for p in peers], "uptime": status.get("uptime")},
        _t("集群未就绪时各成员可能重复发送通知：检查成员间 9094 端口互通和 --cluster.peer 配置。",
           "A cluster that is not ready may send duplicate notifications: check port 9094 between peers and --cluster.peer.")
        if verdict != OK else "",
    )


def judge_delivery(alertmanagers: dict, dropped_rate: float | None) -> dict:
    active = alertmanagers.get("activeAlertmanagers") or []
    problems = []
    if not active:
        problems.append("no_alertmanager")
    if dropped_rate and dropped_rate > 0:
        problems.append("notifications_dropped")
    verdict = FAIL if problems else OK
    return _result(
        "alertmanager_delivery", verdict,
        _t(f"Prometheus 连接了 {len(active)} 个 Alertmanager" + ("，有告警通知被丢弃" if "notifications_dropped" in problems else ""),
           f"Prometheus sends to {len(active)} Alertmanager(s)" + (", notifications are being dropped" if "notifications_dropped" in problems else "")),
        {"alertmanagers": [a.get("url") for a in active], "dropped_per_second": dropped_rate},
        _t("检查 prometheus.yml 的 alerting.alertmanagers 配置与网络连通；丢弃通知看 Prometheus 日志里的 notifier 错误。",
           "Check alerting.alertmanagers in prometheus.yml and connectivity; for dropped notifications see notifier errors in the Prometheus log.")
        if problems else "",
    )


# ───────────────────────────── orchestration ─────────────────────────────


async def _dropped_rate() -> float | None:
    data = await prom_client.query("sum(rate(prometheus_notifications_dropped_total[15m]))")
    res = (data or {}).get("result") or []
    return float(res[0]["value"][1]) if res else None


async def _guard(ids: list[str], coro, judge) -> list[dict]:
    try:
        out = judge(await coro)
        return out if isinstance(out, list) else [out]
    except prom_client.SourceError as e:
        return [_unknown(i, str(e)) for i in ids]
    except Exception as e:  # noqa: BLE001 — one check's bug must not blank the report
        logger.warning("prom_check_failed", extra={"checks": ids, "error": str(e)})
        return [_unknown(i, _t(f"内部错误：{e}", f"internal error: {e}")) for i in ids]


async def run_all() -> dict[str, Any]:
    async def delivery():
        return await asyncio.gather(prom_client.alertmanagers(), _dropped_rate())

    parts = await asyncio.gather(
        _guard(["prometheus"], prom_client.buildinfo(), judge_prometheus),
        _guard(["tsdb_head", "cardinality"], prom_client.tsdb_status(), judge_tsdb),
        _guard(["rule_evaluation"], prom_client.rules(), judge_rules),
        _guard(["scrape_health"], prom_client.targets(state="active"), judge_targets),
        _guard(["alertmanager_cluster"], alertmanager_client.status(), judge_am),
        _guard(["alertmanager_delivery"], delivery(), lambda r: judge_delivery(*r)),
    )
    results = [c for p in parts for c in p]
    counts = {OK: 0, WARN: 0, FAIL: 0, UNKNOWN: 0}
    overall = OK
    for r in results:
        counts[r["verdict"]] += 1
        if _SEVERITY[r["verdict"]] > _SEVERITY[overall]:
            overall = r["verdict"]
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "verdict": overall,
            "counts": counts, "checks": results}
