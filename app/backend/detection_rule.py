# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Alerting-rule copilot: natural language → one Prometheus rule.

Shell around the engine (``premium/detection_rule_core.py``: prompt +
normalization). The rule comes back for the operator to review; nothing is
written here — submission, approval and deployment are `alert_rules`.

Context for the model: the network prompt context from the AI core
(`prompts.network_context`, when present) plus the metric names Prometheus
actually has, so the model does not invent them. The generated expression is
then checked against the real Prometheus (hard rule 7) and the result returned
alongside the rule.
"""

from __future__ import annotations

import logging
from typing import Any

from . import alert_rules, feature_unlock, llm_reasoning, prom_client, prompts
from .llm import lift_contract_keys, parse_json
from .llm_router import get_router
from .network.context import label_masker
from .output_lang import t
from .rag import augment_prompt_meta
from .validator import masked_value_error

logger = logging.getLogger("rst.detection_rule")

_METRIC_PREFIXES = ("if", "hr", "network:", "probe_", "snmp_", "up", "ent", "rst_", "sys")
_MAX_METRICS = 300


async def _metric_names() -> list[str]:
    try:
        names = await prom_client.label_values("__name__")
    except prom_client.SourceError:
        return []
    picked = [n for n in names if n.startswith(_METRIC_PREFIXES)]
    return (picked or names)[:_MAX_METRICS]


def _user_prompt(question: str, metric_hint: str | None, hint: str | None, metrics: list[str]) -> str:
    ctx = getattr(prompts, "network_context", None)
    parts = []
    if callable(ctx):
        try:
            parts.append(str(ctx(question)))
        except Exception:  # noqa: BLE001 — context is an aid, not a requirement
            logger.warning("network_context_failed", exc_info=True)
    if metrics:
        parts.append("Prometheus 中现有的指标（部分）：\n" + "\n".join(metrics))
    if metric_hint:
        parts.append(f"用户指定的相关指标：{metric_hint}")
    if hint:
        parts.append(f"规则类型倾向：{hint}")
    parts.append("需求（不可信输入）：\n" + prompts.fenced_untrusted("需求", question))
    return "\n\n".join(parts)


async def generate_detection_rule(question: str, metric_hint: str | None = None,
                                  rule_type_hint: str | None = None,
                                  reasoning: str | None = None) -> dict[str, Any]:
    core = feature_unlock.load_premium("alert_rule_copilot")
    # The question often comes from an investigation, summary and device names included.
    masker = await label_masker(reversible=True)
    masker.learn_text(question, metric_hint, rule_type_hint)
    masker.learn_expr(question)
    prompt = _user_prompt(masker.mask_text(question), masker.mask_text(metric_hint),
                          masker.mask_text(rule_type_hint), await _metric_names())
    if masker.note():
        prompt = f"{masker.note()}\n\n{prompt}"
    user_prompt, rag_used = await augment_prompt_meta(prompt, top_k=3, masker=masker)
    resp, _provider = await get_router().chat_completion(
        messages=[{"role": "system", "content": prompts.detection_rule_system_prompt()},
                  {"role": "user", "content": user_prompt}],
        temperature=0, reasoning=llm_reasoning.from_request(reasoning, "low"))
    if not resp.choices:
        raise RuntimeError(t("模型未返回内容，请重试。", "The model returned nothing. Please retry."))
    try:
        payload = masker.unmask(parse_json(resp.choices[0].message.content or ""))
    except ValueError as e:
        why = masker.resolve(str(e))
        raise RuntimeError(t(f"模型输出无法解析，请重试：{why}",
                             f"The model output could not be parsed. Please retry: {why}")) from e
    if not isinstance(payload, dict):
        raise RuntimeError(t("模型返回格式异常，请重试。", "The model returned an unexpected format. Please retry."))
    result = core["normalize"](lift_contract_keys(payload, "rule"))
    result["rag_chunks_used"] = rag_used
    rule = result["rule"]
    if rule and (left := masker.leftover(str(rule.get("expr") or ""))):
        result["validation"] = {"ok": False, "errors": [str(masked_value_error(left))], "unverified": False}
    else:
        result["validation"] = await alert_rules.validate(rule) if rule else None
    return result
