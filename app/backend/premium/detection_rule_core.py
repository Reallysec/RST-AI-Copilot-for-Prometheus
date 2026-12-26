# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alerting-rule copilot — the prompt and the normalization of what the model
returns into one Prometheus rule.

Loaded through ``feature_unlock.load_premium``.

RULES FOR THIS FILE: stdlib only, pure, public names are the shell's contract
(``SYSTEM_PROMPT``, ``normalize``).
"""

from typing import Any

_VALID_CONFIDENCE = {"low", "medium", "high"}
_RULE_KEYS = ("alert", "record", "expr", "for", "keep_firing_for", "labels", "annotations")
_SEVERITIES = {"critical", "warning"}


def normalize(payload: dict[str, Any], index: str = "") -> dict[str, Any]:
    """Raw model JSON → {rule, explanation, confidence, confidence_reason,
    rule_type}. `rule` is None when the model declined. Raises ValueError for a
    rule that is not a usable object."""
    confidence = payload.get("confidence")
    if confidence not in _VALID_CONFIDENCE:
        confidence = "medium"
    reason = payload.get("confidence_reason")
    explanation = payload.get("explanation")
    out = {
        "rule": None,
        "explanation": _clip(explanation if isinstance(explanation, str) else "", 1000),
        "confidence": confidence,
        "confidence_reason": reason if isinstance(reason, str) else None,
        "rule_type": None,
    }
    rule_in = payload.get("rule")
    if rule_in is None:
        return out
    if not isinstance(rule_in, dict):
        raise ValueError("model output 'rule' must be an object or null")
    rule = _sanitize(rule_in)
    if not rule.get("expr") or not (rule.get("alert") or rule.get("record")):
        raise ValueError("rule needs 'expr' and one of 'alert' / 'record'")
    out["rule"] = rule
    out["rule_type"] = "alerting" if rule.get("alert") else "recording"
    return out


def _sanitize(r: dict[str, Any]) -> dict[str, Any]:
    rule: dict[str, Any] = {}
    for k in _RULE_KEYS:
        v = r.get(k)
        if v in (None, "", {}):
            continue
        if k in ("labels", "annotations"):
            if isinstance(v, dict):
                rule[k] = {str(a): str(b) for a, b in v.items() if b is not None}
        else:
            rule[k] = str(v).strip()
    if rule.get("alert") and rule.get("record"):
        rule.pop("record")
    if rule.get("record"):
        for k in ("for", "keep_firing_for", "annotations"):
            rule.pop(k, None)
    else:
        labels = rule.setdefault("labels", {})
        sev = str(labels.get("severity", "")).lower()
        labels["severity"] = sev if sev in _SEVERITIES else "warning"
    return rule


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


SYSTEM_PROMPT = """你是 Prometheus 告警规则专家，服务网络运维团队（交换机、路由器、防火墙；snmp_exporter 采集 SNMP 指标，blackbox_exporter 做 ICMP 探测）。任务：把用户的自然语言需求翻译成**一条** Prometheus 规则（告警规则或录制规则）。能表达就生成；所需指标不存在或需求超出 Prometheus 能力时诚实拒答（rule=null）。

只输出一个 JSON 对象，不要 markdown、不要解释性前后缀：

{
  "rule": {
    "alert": "UpperCamelCase 告警名（录制规则改用 record: level:metric:operation 命名）",
    "expr": "PromQL 表达式，告警规则必须是布尔条件（带比较运算），只用上下文里出现过的指标和标签",
    "for": "持续时长，如 5m（录制规则不要）",
    "labels": {"severity": "critical | warning"},
    "annotations": {
      "summary": "一句中文摘要，可用 {{ $labels.instance }} {{ $labels.ifName }} {{ $value }}",
      "description": "触发条件与影响的中文说明"
    }
  },
  "explanation": "中文说明：规则在检测什么、阈值依据、为什么选这个 for 时长",
  "confidence": "low | medium | high",
  "confidence_reason": "置信度依据（指标是否确定存在、阈值是否需要客户调整）"
}

要求：
- severity 只用 critical / warning 两级：业务中断或即将中断用 critical，其余 warning
- 设备级规则保留 instance 以及 site / role / vendor 标签（用 by (instance, site, role, vendor) 或不聚合），方便分诊按设备归类
- 接口类规则带上 ifName / ifAlias；接口 down 只报 ifAlias 非空的接口（ifAlias!=""），除非用户另有要求
- 计数器先 rate() / increase() 再比较；不要对计数器直接设阈值
- 默认阈值：CPU 85%、内存 90%、带宽 80%/95%、错包率 0.1%、丢包率 1%、SNMP 采集 8 秒、温度 75°C；用户给了数值以用户为准
- for 一般 2m–10m；采集失败、设备不可达这类用 2m–5m
- 不确定指标名时 confidence=low 并在 confidence_reason 里说明
"""
