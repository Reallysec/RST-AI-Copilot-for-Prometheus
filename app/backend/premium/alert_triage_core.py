# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alert batch triage for network operations — clustering, baseline ranking,
score merge and the scoring prompt.

Loaded through ``feature_unlock.load_premium``.

RULES FOR THIS FILE
  * stdlib only — keep it free of ``backend.*`` imports; anything it needs
    from the shell is passed in.
  * pure: no I/O, no Alertmanager, no LLM calls. The shell does the plumbing.
  * every public name here is the contract the shell reads out of the
    namespace dict; renaming one is an API change for the shell.

Input alerts are the shell's normalized Alertmanager alerts
(``alerts.store.normalize``): ``fingerprint``, ``alertname``, ``severity``,
``starts_at``, ``labels``, ``annotations``.
"""

import hashlib
import json
from typing import Any


def system_prompt(json_only: str, output_discipline: str) -> str:
    return (
    """你是网络运维值班主管（交换机、路由器、防火墙；数据来自 Prometheus + snmp_exporter / blackbox_exporter）。给定一批已聚类的 Alertmanager 告警（每个 cluster 是同一个 alertname 的一组告警，附带受影响设备及其厂商/角色/机房），任务是**为每个 cluster 定级 + 排序 + 给出一句可执行的处置建议**，让一线工程师按优先级从上往下处理。

"""
    + json_only
    + """

{
  "clusters": [
    {
      "cluster_id": "原样回填输入里的 cluster_id",
      "severity": "critical | warning",
      "priority_rank": 1,
      "recommendation": "1-2 句中文处置建议，必须可执行并点名设备/接口（如：登录 core-sw-01 检查 GE1/0/1 光模块收光并查看对端端口 / 联系机房确认 dc1 机柜 A03 供电）",
      "is_likely_fp": true | false,
      "fp_reason": "若判定为误报或噪声（例如计划内割接、抖动后已恢复、采集超时引起），给出具体理由；否则空字符串",
      "fault_type": "1 个中文短语：链路中断 / 设备不可达 / 采集失败 / 带宽拥塞 / 错包丢包 / 资源过载 / 温度异常 / 电源风扇故障 / 会话数过高 / HA 异常 / 其他",
      "should_escalate": true | false
    }
  ]
}

要求：
- **必须**对输入里的每一个 cluster 都返回一条结果，cluster_id 原样回填，不要漏不要编
- **priority_rank 在所有 cluster 之间互不相同**，是连续正整数 1..N；1 = 最先处理
- 排序综合考虑：影响面（核心 / 汇聚 / 边界 / 防火墙角色 > 接入；受影响设备数多的优先）、severity、持续时间、is_likely_fp=true 的往后排
- 同一设备同时有「不可达」与其上的接口 / 资源告警时，不可达是根因，优先处理它，其余在建议里说明是派生告警
- severity 只有两级：critical = 业务中断或即将中断（核心链路 down、设备不可达、HA 失效）；warning = 其余
- should_escalate：影响核心 / 边界设备、多台设备同时受影响、或持续超过 30 分钟未恢复的 critical 时为 true
- recommendation 不能空泛（"加强监控" 不行），要带设备名 / 接口 / 机房
- 如用户消息以 "Reference materials:" 段开头，那是客户知识库的检索结果（运行手册 / 已知噪声 / 设备说明）。优先用其中的处置流程；与告警事实冲突时以告警事实为准
- clusters 与输入一一对应，不额外增删
"""
    + output_discipline
)


SEVERITY_RANK = {"critical": 0, "warning": 1}
_VALID_SEVERITY = set(SEVERITY_RANK)
# Device context labels carried into the prompt and the UI (target labels from
# the inventory / file_sd; any may be absent).
CONTEXT_LABELS = ("vendor", "role", "site", "model")
_MAX_IDS = 50
_MAX_SUBJECTS = 20


def _cluster_key(a: dict[str, Any]) -> str:
    labels = a.get("labels") or {}
    return str(a.get("alertname") or labels.get("alertname")
               or labels.get("instance") or "unknown")


def _cluster_id(key: str) -> str:
    """Stable id for an alertname cluster — the triage disposition is stored
    under it, so the same alertname must map to the same id on every run."""
    digest = hashlib.sha1(json.dumps(["am", key], ensure_ascii=False).encode("utf-8")).hexdigest()
    return f"c_{digest[:16]}"


def _sev(v: Any) -> str:
    return v if v in _VALID_SEVERITY else "warning"


def cluster_alerts(alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group by alertname, take the worst severity, the time span and the
    affected devices with their context. Returned in baseline priority order
    (severity, then device count, then alert count) with ranks 1..N."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for a in alerts:
        if isinstance(a, dict):
            groups.setdefault(_cluster_key(a), []).append(a)

    clusters = []
    for key, arr in groups.items():
        times = sorted(str(a.get("starts_at")) for a in arr if a.get("starts_at"))
        sev = min((_sev(a.get("severity")) for a in arr), key=lambda s: SEVERITY_RANK[s])
        subjects: dict[str, dict[str, str]] = {}
        for a in arr:
            labels = a.get("labels") or {}
            inst = labels.get("instance")
            if not inst:
                continue
            if inst not in subjects:
                subjects[inst] = {k: labels[k] for k in CONTEXT_LABELS if labels.get(k)}
            # Each device's own earliest start: an investigation of one device anchors its
            # window there, not at another member's start (the cluster's first_seen).
            st = str(a.get("starts_at") or "")
            if st and (not subjects[inst].get("first_seen") or st < subjects[inst]["first_seen"]):
                subjects[inst]["first_seen"] = st
        head = arr[0]
        ann = head.get("annotations") or {}
        clusters.append({
            "cluster_id": _cluster_id(key),
            "rule_id": key,
            "alertname": key,
            "subject_field": "instance",
            "subject_value": next(iter(subjects), ""),
            "subjects": [{"instance": k, **v} for k, v in list(subjects.items())[:_MAX_SUBJECTS]],
            "subject_count": len(subjects),
            "count": len(arr),
            "fingerprints": [str(a.get("fingerprint")) for a in arr if a.get("fingerprint")][:_MAX_IDS],
            "alert_ids": [str(a.get("fingerprint")) for a in arr if a.get("fingerprint")][:_MAX_IDS],
            "first_seen": times[0] if times else None,
            "last_seen": times[-1] if times else None,
            "severity": sev,
            "silenced": sum(1 for a in arr if a.get("silenced_by")),
            "summary": clip(ann.get("summary") or ann.get("description") or "", 300),
            "runbook_url": ann.get("runbook_url") or "",
            "_sample": head,
        })
    clusters.sort(key=lambda c: (SEVERITY_RANK[c["severity"]], -c["subject_count"], -c["count"]))
    for i, c in enumerate(clusters, 1):
        c["priority_rank"] = i
    return clusters


def llm_payload(cluster: dict[str, Any]) -> dict[str, Any]:
    """What the model sees for one cluster. The shell masks it before sending."""
    sample = cluster.get("_sample") or {}
    return {
        "cluster_id": cluster["cluster_id"],
        "alertname": cluster["alertname"],
        "severity": cluster["severity"],
        "count": cluster["count"],
        "first_seen": cluster["first_seen"],
        "last_seen": cluster["last_seen"],
        "devices": cluster["subjects"][:10],
        "device_count": cluster["subject_count"],
        "summary": cluster["summary"],
        "sample_labels": sample.get("labels") or {},
        "sample_annotations": sample.get("annotations") or {},
    }


def index_llm_scores(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    items = payload.get("clusters") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return out
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("cluster_id"), str) and item["cluster_id"]:
            out[item["cluster_id"]] = item
    return out


def merge_cluster(cluster: dict[str, Any], score: dict[str, Any] | None) -> dict[str, Any]:
    """Cluster + the model's verdict. Without a verdict the baseline severity
    and rank stand and `scored` is False."""
    out = {k: v for k, v in cluster.items() if not k.startswith("_")}
    score = score or {}
    rank = score.get("priority_rank")
    out.update({
        "scored": bool(score),
        "severity": score["severity"] if score.get("severity") in _VALID_SEVERITY else cluster["severity"],
        "priority_rank": rank if isinstance(rank, int) and rank >= 1 else 1000 + cluster["priority_rank"],
        "recommendation": clip(score.get("recommendation"), 400),
        "is_likely_fp": bool(score.get("is_likely_fp", False)),
        "fp_reason": clip(score.get("fp_reason"), 400),
        "fault_type": clip(score.get("fault_type") or "", 60),
        "should_escalate": bool(score.get("should_escalate", False)),
    })
    return out


def renormalize_ranks(clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ranks 1..N: model rank first, then the baseline for unscored clusters;
    likely false positives sink below the rest."""
    ordered = sorted(clusters, key=lambda c: (bool(c.get("is_likely_fp")), c["priority_rank"],
                                              SEVERITY_RANK.get(c["severity"], 9), -c["count"]))
    for i, c in enumerate(ordered, 1):
        c["priority_rank"] = i
    return ordered


def clip(s: Any, max_len: int) -> str:
    s = "" if s is None else str(s)
    return s if len(s) <= max_len else s[: max_len - 1] + "…"
