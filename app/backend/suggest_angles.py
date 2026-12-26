# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""「让 AI 再想几个角度」—— 把一句笼统的问题（「网络是不是有问题？」）翻成几条
具体的、一条 PromQL 能答的问法，给首页示例卡的选项面板追加。

只出问句，不出 PromQL：真正生成查询仍走 /api/generate，这里只负责「还能从哪几个
角度看」。指标名传进来是为了让模型只提这台网关上真有数据的角度。

流式逐条出：模型一行一条（不要 JSON，JSON 得等整段闭合才能解析），这边攒到换行
就吐一条，面板上一条条冒出来，不用等 60 秒一起到。
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from .llm_router import get_router
from .network.context import label_masker

logger = logging.getLogger("rst.suggest_angles")

_MAX_ANGLES = 5

_SYSTEM = {
    "zh": (
        "你是一位网络运维工程师（交换机、路由器、防火墙），帮不熟悉 PromQL 的同事把一个笼统的问题"
        "拆成几个具体的查询角度。要求：每条必须是一条 PromQL 查询就能回答的问句"
        "（明确的设备/接口范围 + 要看的指标，如带宽利用率、错包、接口状态、CPU、温度、会话数、"
        "可达性），口语、简短、不带查询术语；只提给定指标里真有数据的角度；"
        "不要重复给定的已有角度；只读查询，不要提变更操作；最多 {n} 条。"
        "输出格式：一行一条，不编号、不加符号、不解释、不要 JSON。"
    ),
    "en": (
        "You are a network operations engineer (switches, routers, firewalls) helping a "
        "colleague who does not know PromQL turn a vague question into a few concrete query "
        "angles. Each angle must be answerable by ONE PromQL query (explicit devices / "
        "interfaces + the metric to look at: bandwidth utilization, errors, interface "
        "status, CPU, temperature, sessions, reachability), phrased plainly and briefly, "
        "no query jargon; only angles the given metrics actually hold data for; read-only, "
        "no change operations; do not repeat the angles already given; at most {n}. "
        "Output format: one per line, no numbering, no bullets, no explanation, no JSON."
    ),
}


def _user_prompt(question: str, indices: list[str], existing: list[str], lang: str) -> str:
    """`indices` carries metric names / device hints from the client (the
    ES-era field name is kept so the request schema stays stable)."""
    idx = ", ".join(indices[:40]) if indices else ("（未知）" if lang == "zh" else "(unknown)")
    have = "\n".join(f"- {e}" for e in existing) or ("（无）" if lang == "zh" else "(none)")
    if lang == "zh":
        return f"问题：{question}\n可用指标/设备：{idx}\n已有角度：\n{have}"
    return f"Question: {question}\nAvailable metrics / devices: {idx}\nExisting angles:\n{have}"


async def _stream(system: str, user_prompt: str) -> AsyncIterator[str]:
    """模型的文本增量。单独一层，测试直接替掉。"""
    async for _provider, chunk in get_router().chat_completion_stream(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.7,
        # 5 句口语问句，不需要推理。实测 ark-code-latest 开思考首条 80–144s，
        # 关掉 1–2s（2026-09-14）。翻译成各家参数的事在 llm_reasoning.py。
        reasoning="none",
    ):
        try:
            delta = chunk.choices[0].delta.content
        except (AttributeError, IndexError):
            delta = None
        if delta:
            yield delta


def _clean(line: str) -> str:
    # 模型偶尔还是会编号或加圆点，剥掉。
    s = line.strip().lstrip("-•*·").strip()
    while s[:1].isdigit() or s[:1] in "（(":
        # "1. xxx" / "1、xxx" / "(1) xxx"
        head, sep, rest = s.partition(" ")
        if not sep:
            break
        if head.rstrip(".、)）:：").strip("（(").isdigit():
            s = rest.strip()
        else:
            break
    return s[:200]


async def suggest(
    question: str,
    indices: list[str],
    existing: list[str],
    lang: str = "zh",
) -> AsyncIterator[str]:
    """逐条产出新角度（去重、去掉已有的、最多 _MAX_ANGLES 条）。"""
    lang = "en" if lang == "en" else "zh"
    system = _SYSTEM[lang].format(n=_MAX_ANGLES)
    seen = {e.strip() for e in existing}
    count = 0
    buf = ""

    def take(line: str) -> str | None:
        nonlocal count
        text = _clean(masker.resolve(line))
        if not text or text in seen:
            return None
        seen.add(text)
        count += 1
        return text

    masker = await label_masker(reversible=True)
    masker.learn_text(question, *indices, *existing)
    prompt = _user_prompt(masker.mask_text(question), [masker.mask_text(i) for i in indices],
                          [masker.mask_text(e) for e in existing], lang)
    if masker.note():
        prompt = f"{masker.note()}\n\n{prompt}"
    async for delta in _stream(system, prompt):
        buf += delta
        while "\n" in buf and count < _MAX_ANGLES:
            line, buf = buf.split("\n", 1)
            got = take(line)
            if got:
                yield got
        if count >= _MAX_ANGLES:
            return
    if buf.strip() and count < _MAX_ANGLES:
        got = take(buf)
        if got:
            yield got
