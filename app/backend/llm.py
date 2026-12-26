# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""NL → PromQL generation (blocking + streaming), with the PoC's loop:

    prompt (metric dictionary + vendors + label conventions + KB)
      → model → parse → prom_client.validate against the real Prometheus
      → on a Prometheus parse/type error, up to N corrective round-trips
      → honest confidence (validation outcome × metrics that exist × model's own)

No LLM provider configured → keyword heuristic over the metric dictionary
(confidence low, says so). That keeps the query page and the eval runnable on
a box without a model.
"""

import asyncio
import json
import logging
import os
import re
from typing import Any

from .api_errors import error_payload
from . import llm_reasoning, metric_dict, output_lang, prom_client
from .field_masking import AliasStream, LabelMasker
from .llm_router import get_router
from .network.context import label_masker
from .prompts import system_prompt, build_user_prompt
from .rag import augment_prompt_sources
from .validator import masked_value_error, normalize_promql

_VALID_CONFIDENCE = {"low", "medium", "high"}
_RANK = {"low": 0, "medium": 1, "high": 2}

logger = logging.getLogger("rst.llm")


def nl2promql_reasoning() -> str | None:
    """How much reasoning NL→PromQL gets. Default low: the output is one short
    JSON object; what matters is reading the metric list, not long chains."""
    v = os.environ.get("RST_NL2DSL_REASONING", "").strip().lower() or "low"
    return v if v in ("none", "low", "high") else None


def first_token_timeout_s() -> float:
    try:
        v = float(os.environ.get("RST_LLM_FIRST_TOKEN_TIMEOUT_S", "45") or "45")
    except ValueError:
        return 45.0
    return v if v > 0 else 0.0


def max_repairs() -> int:
    try:
        return max(0, min(5, int(os.environ.get("RST_PROMQL_MAX_REPAIRS", "2"))))
    except ValueError:
        return 2


def llm_available() -> bool:
    try:
        return any(p.enabled for p in get_router().providers)
    except Exception:  # noqa: BLE001
        return False


def _reasoning_delta(chunk: Any) -> str | None:
    try:
        d = chunk.choices[0].delta
    except (AttributeError, IndexError):
        return None
    for name in ("reasoning_content", "reasoning"):
        v = getattr(d, name, None)
        if isinstance(v, str) and v:
            return v
    return None


# ───────────────────────────── prompt assembly ─────────────────────────────


async def build_messages(question: str, prior_turns: list[dict[str, Any]] | None,
                         examples: list[dict[str, Any]] | None = None,
                         masker: LabelMasker | None = None
                         ) -> tuple[list[dict[str, str]], list[dict[str, Any]], list[str]]:
    """(messages, kb_sources, candidate_metrics). The messages are masked; pass the
    request's `masker` to be able to put the real names back into the answer."""
    masker = masker or await label_masker(reversible=True)
    turns = [*(prior_turns or []), *(examples or [])]
    masker.learn_text(question, *(t.get("question") for t in turns))
    masker.learn_expr(*(q.get("expr") for t in turns for q in t.values() if isinstance(q, dict)))
    ctx = await metric_dict.prompt_context(question, masker=masker)
    asked, prior, few = masker.mask_text(question), masker.mask_obj(prior_turns or []), masker.mask_obj(examples or [])
    user = build_user_prompt(asked, f"{ctx['text']}\n\n{masker.note()}".rstrip(), prior_turns=prior, examples=few)
    # The knowledge base is searched with the real question; rag masks what it embeds.
    user, sources = await augment_prompt_sources(user, top_k=3, retrieval_query=question, masker=masker)
    return ([{"role": "system", "content": system_prompt()},
             {"role": "user", "content": user}], sources, ctx["metrics"])


# ───────────────────────────── validation + repair ─────────────────────────────

_KEYWORDS = {"by", "without", "on", "ignoring", "group_left", "group_right", "offset", "bool",
             "and", "or", "unless", "inf", "nan", "atan2", "start", "end"}
_FUNC_CALL = re.compile(r"([A-Za-z_:][\w:]*)\s*\(")
_IDENT = re.compile(r"(?<![\w:.])([A-Za-z_:][\w:]*)")


def metric_names(expr: str) -> set[str]:
    """Metric names referenced by a PromQL expression (heuristic, no parser):
    drop strings, label matchers, durations and grouping clauses, then take the
    identifiers that are not function calls or keywords."""
    s = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', expr or "")
    s = re.sub(r"\b(by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)", " ", s)
    s = re.sub(r"\{[^}]*\}", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    funcs = set(_FUNC_CALL.findall(s))
    out = set()
    for tok in _IDENT.findall(s):
        if tok in funcs or tok.lower() in _KEYWORDS or re.fullmatch(r"\d.*", tok):
            continue
        out.add(tok)
    return out


_SELECTOR = re.compile(r"(?<![\w:])([A-Za-z_:][\w:]*)\s*\{([^{}]*)\}")
_MAX_SELECTOR_CHECKS = 8


async def empty_selectors(expr: str, present: set[str]) -> list[str]:
    """Selectors with label matchers that match no series at all, for metrics
    that do exist: a wrong label value or an unanchored-looking regex
    (`ifAlias=~"uplink"` only matches the exact value). Read-only `count()`
    queries through prom_client.

    An `or` chain (the per-vendor alternatives the keyword fallback and the
    prompt both produce) is expected to have empty branches: once any selector
    matches, nothing is reported."""
    # ponytail: no parser — an `or` anywhere exempts the whole expression; a
    # wrong matcher outside the chain then goes unreported until there is one.
    chain = re.search(r"\bor\b", re.sub(r'"(?:\\.|[^"\\])*"', '""', expr or "")) is not None
    out: list[str] = []
    seen: set[str] = set()
    for m in _SELECTOR.finditer(expr or ""):
        sel = m.group(0)
        if m.group(1) not in present or not m.group(2).strip() or sel in seen:
            continue
        seen.add(sel)
        if len(seen) > _MAX_SELECTOR_CHECKS:
            break
        try:
            res = await prom_client.query(f"count({sel})")
        except prom_client.SourceError:
            continue
        if not res.get("result"):
            out.append(sel)
        elif chain:
            return []
    return out


async def validate_query(query: dict[str, Any], masker: LabelMasker | None = None) -> dict[str, Any]:
    """Shape check (validator) + Prometheus' own parse. `masker`: the one the model's
    prompt went through; a value it masked for good must not be queried. Returns
    {"ok", "error", "unverified", "missing_metrics", "empty_selectors"}."""
    try:
        q = normalize_promql(query)
        if masker and (left := masker.leftover(q["expr"])):
            raise masked_value_error(left)
    except ValueError as e:
        return {"ok": False, "error": str(e), "unverified": False, "missing_metrics": [],
                "empty_selectors": []}
    v = await prom_client.validate(q["expr"])
    missing: list[str] = []
    empty: list[str] = []
    if v["ok"] and not v["unverified"]:
        present = await metric_dict.present_metric_names()
        if present is not None:
            missing = sorted(n for n in metric_names(q["expr"]) if n not in present)
            if not missing:
                empty = await empty_selectors(q["expr"], present)
    return {"ok": v["ok"], "error": v["error"], "unverified": v["unverified"],
            "missing_metrics": missing, "empty_selectors": empty}


_REPAIR_PROMPT = """上一次生成的 PromQL 没有通过 Prometheus 校验。

表达式：{expr}
Prometheus 报错：{error}

请修正后重新输出**完整**的 JSON（同样的输出契约，顶层键 query / explanation / confidence / confidence_reason）。
常见原因：counter 外层少了 rate()；二元运算两侧标签不匹配需要 on(...)/group_left；区间选择器写在了函数外面；
对表达式做子查询时整个表达式要加括号，如 `(a / b)[7d:1h]`，不能写 `a / b[7d:1h]`；
标签过滤只能写在选择器的 {{}} 里（`x{{ifAlias=~"(?i)uplink.*"}}`），不能写成 `ifAlias =~ "..."` 的二元运算；
`==` 过滤和 `*`、`and/or` 混用时加括号明确优先级；正则要用 =~ 且是 RE2 语法；双引号没有转义。"""

_MISSING_PROMPT = """上一次生成的 PromQL 用到的指标在这个 Prometheus 里不存在：{missing}

请只用「相关指标」清单里有数据的指标重写，重新输出完整 JSON（同样的输出契约）。
如果确实没有能回答这个问题的指标，query 设为 null 并在 explanation 里说明。"""

_EMPTY_SELECTOR_PROMPT = """上一次生成的 PromQL 里，这些选择器在 Prometheus 中一条序列都匹配不到：{selectors}

指标本身有数据，多半是标签条件写错了。检查：
- `=~` 是**全匹配**（自动加 ^...$），「包含 uplink」要写 `=~"(?i).*uplink.*"` 或 `=~"(?i)uplink.*"`，不要写 `=~"uplink"` 或 `=~"^uplink"`；
- 标签取值是否来自「当前 Prometheus 里实际存在的标签取值」和公共标签约定（ifAlias 形如 uplink-to-<对端>）；
- 不要添加问题没有要求的过滤条件。
如果问题点名的设备或接口在这里确实不存在，保留原条件，confidence 设为 low 并在 explanation 里说明。
请重新输出完整 JSON（同样的输出契约）。"""


async def _correct(messages: list[dict[str, Any]], instruction: str, prior_output: str,
                   container: str = "query") -> dict | None:
    """Re-ask once, showing the model its output and what was wrong. None on any failure."""
    try:
        resp, _ = await get_router().chat_completion(
            messages=[*messages, {"role": "assistant", "content": prior_output[:8000]},
                      {"role": "user", "content": instruction}],
            temperature=0, reasoning="low", timeout=_correction_timeout(),
        )
        raw = resp.choices[0].message.content or "" if resp.choices else ""
        return lift_contract_keys(parse_json(raw), container)
    except Exception as e:  # noqa: BLE001
        logger.warning("llm correction round-trip failed", extra={"error": str(e)[:200]})
        return None


def _correction_timeout() -> float:
    try:
        v = float(os.environ.get("RST_LLM_CORRECTION_TIMEOUT_S", "").strip())
    except ValueError:
        return 45.0
    return v if v > 0 else 45.0


def coerce_query(raw: Any) -> dict[str, Any] | None:
    """Model output → query object (or None for a refusal). Accepts a bare
    string expr too; models do that."""
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = {"expr": raw}
    if not isinstance(raw, dict):
        raise ValueError("query must be an object or null")
    expr = str(raw.get("expr") or raw.get("promql") or "").strip()
    if not expr:
        return None
    q: dict[str, Any] = {"expr": expr, "type": "range" if raw.get("type") == "range" else "instant"}
    if q["type"] == "range":
        q.update(start=raw.get("start") or "now-1h", end=raw.get("end") or "now",
                 step=raw.get("step") or "1m")
    return normalize_promql(q, allow_masked=True)  # validate_query refuses it, so it is repaired


async def validate_and_repair(query: dict[str, Any], messages: list[dict[str, Any]],
                              on_note=None, masker: LabelMasker | None = None) -> dict[str, Any]:
    """Validate; on failure let the model correct itself up to max_repairs() times.
    `query` has the real names; `masker` is the one `messages` were masked with.
    Returns {"query", "validation", "repaired"}."""
    masker = masker or await label_masker(reversible=True)

    def m(text: str) -> str:
        masker.learn_expr(text)  # Prometheus quotes whole label sets in its errors
        return masker.mask_text(text)

    def m_expr(text: str) -> str:
        masker.learn_expr(text)
        return masker.mask_expr(text)

    v = await validate_query(query, masker)
    tries = 0
    while llm_available() and tries < max_repairs() and (
            not v["ok"] or v["missing_metrics"] or v.get("empty_selectors")):
        tries += 1
        if not v["ok"]:
            why = v["error"] or ""
            instruction = _REPAIR_PROMPT.format(expr=m_expr(query["expr"]), error=m(why)[:400])
        elif v["missing_metrics"]:
            why = "missing metrics: " + ", ".join(v["missing_metrics"])
            instruction = _MISSING_PROMPT.format(missing=", ".join(v["missing_metrics"]))
        else:
            why = "selectors match nothing: " + ", ".join(v["empty_selectors"])
            instruction = _EMPTY_SELECTOR_PROMPT.format(selectors=m_expr(", ".join(v["empty_selectors"]))[:600])
        if on_note:
            await on_note(output_lang.t(f"\n⚠ PromQL 校验未通过（{why[:200]}），正在自动修正（第 {tries} 次）…\n",
                                        f"\n⚠ PromQL failed validation ({why[:200]}); repairing (attempt {tries})…\n"))
        payload = await _correct(messages, instruction,
                                 json.dumps({"query": masker.mask_obj(query)}, ensure_ascii=False))
        try:
            fixed = coerce_query(masker.unmask(payload.get("query"))) if payload else None
        except ValueError:
            fixed = None
        if fixed is None or fixed["expr"] == query["expr"]:
            break  # gave up, or kept the expression on purpose (e.g. the named device is absent)
        query = fixed
        v = await validate_query(query, masker)
    return {"query": query, "validation": v, "repaired": tries}


def honest_confidence(model_conf: str, model_reason: str | None, vr: dict[str, Any] | None,
                      heuristic: bool = False) -> tuple[str, str | None]:
    """The confidence shown to the operator. Never higher than what the
    validation supports, whatever the model claimed about itself."""
    t = output_lang.t
    if vr is None:
        return "low", model_reason
    v = vr["validation"]
    if not v["ok"]:
        return "low", t(f"PromQL 校验未通过：{v['error']}", f"PromQL failed validation: {v['error']}")
    if v["missing_metrics"]:
        names = ", ".join(v["missing_metrics"][:5])
        return "low", t(f"表达式用到的指标在 Prometheus 中没有数据：{names}",
                        f"Metrics in the expression have no data in Prometheus: {names}")
    if v.get("empty_selectors"):
        sels = ", ".join(v["empty_selectors"][:3])
        return "low", t(f"标签条件匹配不到任何序列：{sels}",
                        f"Label matchers select no series: {sels}")
    if heuristic:
        return "low", t("关键词启发式生成，未使用 LLM", "Generated by keyword heuristics, no LLM")
    conf = model_conf if model_conf in _VALID_CONFIDENCE else "medium"
    if v["unverified"]:
        return (min(conf, "medium", key=_RANK.get),
                t("Prometheus 不可达，未做执行前校验", "Prometheus unreachable; not validated before execution"))
    if vr["repaired"]:
        return (min(conf, "medium", key=_RANK.get),
                t(f"首次生成未通过校验，已自动修正 {vr['repaired']} 次",
                  f"First draft failed validation; auto-repaired {vr['repaired']}x"))
    return conf, model_reason


# ───────────────────────────── heuristic (no LLM) ─────────────────────────────

_RANGE_WORDS = re.compile(r"趋势|曲线|变化|过去|最近|近\d|走势|历史|trend|over the (last|past)|history|graph", re.I)
_TOPN = re.compile(r"(?:top|前|最多的?|最高的?)\s*(\d+)|(\d+)\s*(?:个|台|条)", re.I)


_ROLE_WORDS = [(r"核心|\bcore\b", "core"), (r"汇聚|aggregation", "aggregation"), (r"接入|access", "access"),
               (r"出口|边界|border|edge router", "border"), (r"防火墙|firewall", "firewall")]
# Per-vendor private metrics: without a vendor in the question, OR them together.
_RESOURCE_TOPICS = [(r"cpu|处理器", ("Cpu", "CPU", "cpu"), "percent"), (r"内存|memory", ("Mem", "mem"), "percent"),
                    (r"温度|temperature", ("Temp", "temp"), "celsius"), (r"会话|session", ("Session", "session"), None)]


_MAX_VENDOR_TERMS = 24


async def heuristic_query(question: str) -> dict[str, Any]:
    """Pick the best dictionary example for the question and narrow it to the
    devices / roles the question names. Deliberately simple: the no-LLM floor.
    ponytail: keyword rules; the model path is the real one."""
    present = await metric_dict.present_metric_names()
    picked = metric_dict.relevant(question, limit=30, present=present)
    expr = "up"
    topic = next(((subs, unit) for pat, subs, unit in _RESOURCE_TOPICS if re.search(pat, question, re.I)), None)
    if topic and not metric_dict._vendor_ids_in(question.lower()):
        subs, unit = topic
        names = [e["name"] for e in picked if e["type"] == "gauge" and any(s in e["name"] for s in subs)
                 and (unit is None or e["unit"] == unit)
                 and (present is None or e["name"] in present) and not e["name"].startswith("network:")
                 and "Threshold" not in e["name"]]  # the configured limit, not the reading
        if names:
            # Every vendor that has data: a cap of 6 silently dropped the 7th+
            # vendor (Huawei in the lab), so "core-01 CPU" came back empty.
            # ponytail: one OR term per vendor metric; ~15 vendors is fine for Prometheus.
            expr = " or ".join(f"max by (instance) ({n})" for n in names[:_MAX_VENDOR_TERMS])
    if expr == "up":
        for e in picked:
            if e["promql"] and (present is None or e["name"] in present):
                expr = _dictionary_expr(e, question)
                break
    # Device names the question mentions (live instance values), else its role words.
    try:
        instances = await prom_client.label_values("instance", limit=500)
    except prom_client.SourceError:
        instances = []
    named = [i for i in instances if re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", question)]
    if named:
        sel = f'instance="{named[0]}"' if len(named) == 1 else f'instance=~"{"|".join(map(re.escape, named))}"'
        expr = _add_selector(expr, sel)
    else:
        role = next((r for pat, r in _ROLE_WORDS if re.search(pat, question, re.I)), None)
        if role:
            expr = _add_selector(expr, f'role="{role}"')
    m = _TOPN.search(question)
    if m and "topk" not in expr:
        expr = f"topk({m.group(1) or m.group(2)}, {expr})"
    q: dict[str, Any] = {"expr": expr, "type": "instant"}
    if _RANGE_WORDS.search(question) and not m:
        q.update(type="range", start="now-1h", end="now", step="1m")
    return normalize_promql(q)


def _add_selector(expr: str, sel: str) -> str:
    """Add a label matcher to every bare/selected metric in a simple expression."""
    def repl(mo: re.Match) -> str:
        name, body = mo.group(1), mo.group(2)
        if body is None:
            return f"{name}{{{sel}}}"
        inner = body[1:-1].strip()
        return f"{name}{{{inner + ', ' if inner else ''}{sel}}}"
    return re.sub(r"\b([a-zA-Z_:][\w:]*)(\{[^}]*\})?(?=\s*\[|\s*[)*/+\-<>=!]|\s*$)",
                  lambda mo: repl(mo) if mo.group(1) in metric_names(expr) else mo.group(0), expr)


# ───────────────────────────── generation ─────────────────────────────


def _payload_fields(payload: dict[str, Any]) -> tuple[Any, str, str, str | None]:
    if "query" not in payload and "dsl" in payload:
        payload["query"] = payload["dsl"]
    if "query" not in payload:
        raise ValueError("LLM output missing 'query' key")
    conf = payload.get("confidence", "medium")
    conf = conf if isinstance(conf, str) and conf in _VALID_CONFIDENCE else "medium"
    reason = payload.get("confidence_reason")
    return payload["query"], str(payload.get("explanation") or ""), conf, (
        reason if isinstance(reason, str) else None)


async def _finish(raw_query: Any, explanation: str, conf: str, reason: str | None,
                  messages: list[dict[str, Any]], on_note=None, heuristic: bool = False,
                  masker: LabelMasker | None = None) -> dict[str, Any]:
    try:
        query = coerce_query(raw_query)
    except ValueError as e:
        return {"query": None, "explanation": explanation or str(e), "confidence": "low",
                "confidence_reason": str(e), "validation_error": str(e), "repaired": 0}
    if query is None:  # refusal / write request
        return {"query": None, "explanation": explanation, "confidence": "low",
                "confidence_reason": reason, "validation_error": None, "repaired": 0}
    vr = await validate_and_repair(query, messages, on_note, masker) if not heuristic else {
        "query": query, "validation": await validate_query(query), "repaired": 0}
    c, r = honest_confidence(conf, reason, vr, heuristic=heuristic)
    v = vr["validation"]
    return {"query": vr["query"], "explanation": explanation, "confidence": c,
            "confidence_reason": r, "validation_error": None if v["ok"] else v["error"],
            "unverified": v["unverified"], "missing_metrics": v["missing_metrics"],
            "repaired": vr["repaired"]}


# Words that show up in almost every operations question and in example
# titles ("devices", "the", "指标"). Counting them as a match turns
# "show the up metric for devices" into the SNMP-down example, because that
# description happens to contain "devices".
_EXAMPLE_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "were",
    "all", "any", "show", "see", "look", "metric", "metrics", "device", "devices",
    "which", "what", "how", "per", "over", "last", "hour", "hours", "into",
    "about", "just", "only", "not", "but", "its", "our", "your", "have", "has",
    "can", "get", "now", "recent", "please", "there", "here",
    "的", "了", "是", "在", "有", "和", "与", "或", "及", "把", "被",
    "哪些", "什么", "怎么", "如何", "一下", "所有", "设备", "指标", "查看", "显示", "最近",
})


def _dictionary_expr(entry: dict[str, Any], question: str) -> str:
    """The dictionary example that matches the question, or the metric itself.

    The first example is often a fault detector (`up{job="snmp"} == 0`).
    Taking it whenever the metric is the best hit turns "show the up metric"
    into "which devices failed SNMP", and that selector is empty on a stack
    with no snmp job. A question that names the metric and matches no example
    description means the metric. Function words do not count as a match.
    """
    examples = [p for p in (entry.get("promql") or []) if isinstance(p, dict) and p.get("expr")]
    if not examples:
        return entry["name"]
    tokens = metric_dict._question_tokens(question) - _EXAMPLE_STOPWORDS

    def overlap(p: dict[str, Any]) -> int:
        desc = f"{p.get('desc_zh', '')} {p.get('desc_en', '')}".lower()
        return sum(1 for t in tokens if t in desc)

    best = max(range(len(examples)), key=lambda i: (overlap(examples[i]), -i))
    chosen = examples[best]
    if overlap(chosen) == 0 and entry["name"].lower() in (question or "").lower():
        return str(entry["name"])
    return str(chosen["expr"])


def _heuristic_explanation(q: dict[str, Any]) -> str:
    kind = "区间" if q["type"] == "range" else "瞬时"
    kind_en = "range" if q["type"] == "range" else "instant"
    return output_lang.t(
        f"按关键词从指标字典里选了最接近的写法（{kind}查询）。没有配置模型，请核对结果，"
        "或在 AI 设置里配置模型。",
        f"Picked the closest dictionary example by keywords ({kind_en} query). "
        "No model is configured — check the result, or configure a model in AI settings.")


async def generate_promql(question: str, prior_turns: list[dict[str, Any]] | None = None,
                          examples: list[dict[str, Any]] | None = None,
                          reasoning: str | None = None) -> dict[str, Any]:
    """Returns {query|None, explanation, confidence, confidence_reason,
    validation_error, repaired, provider, kb_sources}."""
    if not llm_available():
        q = await heuristic_query(question)
        out = await _finish(q, _heuristic_explanation(q), "low", None, [], heuristic=True)
        return {**out, "provider": "heuristic", "kb_sources": []}
    masker = await label_masker(reversible=True)
    messages, sources, _ = await build_messages(question, prior_turns, examples, masker)
    resp, provider = await get_router().chat_completion(
        messages=messages, temperature=0,
        reasoning=llm_reasoning.from_request(reasoning, nl2promql_reasoning()))
    if not resp.choices:
        raise ValueError(output_lang.t("模型未返回内容,请重试。", "The model returned nothing. Please retry."))
    raw = resp.choices[0].message.content or ""
    payload = masker.unmask(await parse_or_retry(raw, messages))
    out = await _finish(*_payload_fields(payload), messages, masker=masker)
    return {**out, "provider": getattr(provider, "id", None), "kb_sources": sources}


async def generate_promql_stream(question: str, prior_turns: list[dict[str, Any]] | None = None,
                                 examples: list[dict[str, Any]] | None = None,
                                 reasoning: str | None = None):
    """Streaming variant. Yields:
      {type: "thinking", text}             model reasoning deltas (when provided)
      {type: "chunk", text, provider}      raw model output / validator notes
      {type: "done", query, explanation, confidence, confidence_reason,
                     validation_error, repaired, provider, kb_sources, usage}
      {type: "error", message, code?}
    """
    if not llm_available():
        q = await heuristic_query(question)
        pretty = json.dumps({"query": q}, ensure_ascii=False, indent=2)
        for i in range(0, len(pretty), 24):
            yield {"type": "chunk", "text": pretty[i:i + 24], "provider": "heuristic"}
        out = await _finish(q, _heuristic_explanation(q), "low", None, [], heuristic=True)
        yield {"type": "done", **out, "provider": "heuristic", "kb_sources": [], "usage": None}
        return

    masker = await label_masker(reversible=True)
    messages, sources, _ = await build_messages(question, prior_turns, examples, masker)
    # The operator reads this live, so placeholders are resolved on the way out.
    thinking, content = AliasStream(masker), AliasStream(masker)
    router = get_router()
    accumulated: list[str] = []
    provider_id: str | None = None
    usage_obj: Any = None
    agen = router.chat_completion_stream(
        messages=messages, temperature=0,
        reasoning=llm_reasoning.from_request(reasoning, nl2promql_reasoning()))
    limit = first_token_timeout_s()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + limit if limit else None
    try:
        while True:
            try:
                if deadline is not None and not accumulated:
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise asyncio.TimeoutError
                    provider, chunk = await asyncio.wait_for(agen.__anext__(), remaining)
                else:
                    provider, chunk = await agen.__anext__()
            except StopAsyncIteration:
                break
            provider_id = provider.id
            if getattr(chunk, "usage", None) is not None:
                usage_obj = chunk.usage
            think = _reasoning_delta(chunk)
            if think and (think := thinking.feed(think)):
                yield {"type": "thinking", "text": think}
            try:
                delta = chunk.choices[0].delta.content
            except (AttributeError, IndexError):
                delta = None
            if delta:
                accumulated.append(delta)
                if rest := thinking.flush():
                    yield {"type": "thinking", "text": rest}
                if delta := content.feed(delta):
                    yield {"type": "chunk", "text": delta, "provider": provider_id}
    except asyncio.TimeoutError:
        await agen.aclose()
        body = error_payload("llm_first_token_timeout", limit_s=int(limit))
        yield {"type": "error", "message": body["detail"], "code": body["code"], "params": body["params"]}
        return
    except Exception as e:  # noqa: BLE001
        yield {"type": "error", "message": f"LLM streaming failed: {e}"}
        return

    if rest := thinking.flush():
        yield {"type": "thinking", "text": rest}
    if rest := content.flush():
        yield {"type": "chunk", "text": rest, "provider": provider_id}
    raw = "".join(accumulated)
    try:
        payload = masker.unmask(await parse_or_retry(raw, messages))
        fields = _payload_fields(payload)
    except ValueError as e:
        yield {"type": "error", "message": masker.resolve(f"LLM output is not parseable JSON: {e}")}
        return
    notes: list[str] = []

    async def note(text: str) -> None:
        notes.append(text)

    # Notes are collected and flushed after: an async generator cannot yield
    # from inside a callback.
    out = await _finish(*fields, messages, on_note=note, masker=masker)
    for n in notes:
        yield {"type": "chunk", "text": n, "provider": "validator"}
    yield {"type": "done", **out, "provider": provider_id, "kb_sources": sources,
           "usage": _usage_dict(usage_obj), "output_chars": len(raw)}


def _usage_dict(u: Any) -> dict | None:
    if u is None:
        return None
    try:
        return {"prompt_tokens": getattr(u, "prompt_tokens", None),
                "completion_tokens": getattr(u, "completion_tokens", None),
                "total_tokens": getattr(u, "total_tokens", None)}
    except Exception:  # noqa: BLE001
        return None


# ───────────────────────────── JSON parsing (shared) ─────────────────────────────


def _normalize_punct(s: str) -> str:
    """Full-width punctuation LLMs slip into JSON structure."""
    return (s.replace("，", ",").replace("：", ":").replace("；", ";")
            .replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'"))


def _balance(text: str) -> str:
    """Close whatever the model left open — an unterminated string, then any
    still-open `[` / `{` in reverse order. Only ever appends."""
    stack: list[str] = []
    in_str = False
    esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if stack and stack[-1] == ("{" if ch == "}" else "["):
                stack.pop()
    out = text + ('"' if in_str else "")
    for ch in reversed(stack):
        out += "}" if ch == "{" else "]"
    return out


def parse_json(text: str) -> dict:
    raw = text
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    candidate = text[start : end + 1] if start >= 0 and end > start else text
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass
    try:
        return json.loads(_normalize_punct(candidate))
    except json.JSONDecodeError:
        pass
    last: Exception | None = None
    # `\ "` (a space slipped between the backslash and the quote) is an invalid escape.
    spaced = re.sub(r'\\\s+"', r'\\"', text)
    for repaired in (_balance(text), _balance(_normalize_punct(text)), _balance(spaced)):
        try:
            return json.loads(repaired)
        except json.JSONDecodeError as e:
            last = e
    try:
        import ast
        obj = ast.literal_eval(candidate)
        if isinstance(obj, dict):
            return obj
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        pass
    raise ValueError(f"Cannot parse LLM output as JSON ({last}). "
                     f"Raw output (first 1500 chars):\n{raw[:1500]}")


_CONTRACT_KEYS = ("explanation", "confidence", "confidence_reason")


def lift_contract_keys(payload: dict, container: str) -> dict:
    """Move explanation/confidence back out of the container (`query`, or
    `rule` for detection rules) to the top level — models drop the closing
    brace of the container more often than the outer one."""
    inner = payload.get(container)
    if not isinstance(inner, dict):
        return payload
    for key in _CONTRACT_KEYS:
        if isinstance(inner.get(key), str):
            payload.setdefault(key, inner.pop(key))
    if not inner:
        payload[container] = None
    return payload


_REPARSE_PROMPT = """上一次输出不是合法 JSON，无法解析。

报错：{error}

请重新输出**完整**的 JSON，沿用同样的输出契约：只有一个顶层对象，顶层键为
query / explanation / confidence / confidence_reason。不要用 ``` 包裹，不要输出 JSON 以外的
任何文字，并确认每一个 {{、[、" 都已闭合。"""


async def parse_or_retry(raw: str, messages: list[dict[str, Any]]) -> dict:
    """Parse the model's output, re-asking once if it is beyond repair."""
    try:
        return lift_contract_keys(parse_json(raw), "query")
    except ValueError as first:
        payload = await _correct(messages, _REPARSE_PROMPT.format(error=str(first)[:400]), raw)
        if payload is None:
            raise first
        return payload
