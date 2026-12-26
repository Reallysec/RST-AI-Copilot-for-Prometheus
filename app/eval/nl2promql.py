# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""NL→PromQL eval: generate a query for every item in the content pack's
`eval/nl2promql.yaml`, run it and the expected PromQL against the same
Prometheus (the network lab), and compare.

Verdict per item (first that applies):
  result     expected returns data and the generated query returns the same
             result set: same label sets (exact, or after projecting both onto
             their common label names) and values within tolerance (item
             `rel_tol`, default 1e-3); when the question names no unit, a
             uniform x100 / x1000 scale also counts (fraction vs %, s vs ms)
  expr       expected returns no data / fails here; the generated expression
             equals one of the expected ones as text, or after dropping label
             matchers that select nothing extra here + Prometheus formatting
  relaxed    expected returns no data; both sides are `A op c`, the A sides
             return the same result set and the op and threshold agree
  fail       anything else (reason recorded)

Each item belongs to a fixed split (`tune` ~60% / `holdout` ~40%, by id hash):
prompt tuning looks only at tune failures, holdout is the headline number.
`--rejudge old.json` re-scores stored generations without calling the model.

Both sides are evaluated as instant queries at one shared timestamp, so a
range query and its instant form compare equal.

Generation uses the product path (backend.llm.generate_promql): the configured
LLM, or — no provider configured — the keyword heuristic over the metric
dictionary. The report says which.

Usage (from app/):
    python -m eval.nl2promql                       # all items
    python -m eval.nl2promql --ids bw-001,bw-002   # some
    python -m eval.nl2promql --limit 20 --out /tmp/report.json
    python -m eval.nl2promql --gate 0.6            # exit 1 below 60%
Env: PROMETHEUS_URL (default the lab, http://127.0.0.1:19090).
"""
from __future__ import annotations

import argparse
import asyncio
import contextvars
import hashlib
import json
import logging
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("PROMETHEUS_URL", "http://127.0.0.1:19090")

from backend import llm_usage, prom_client  # noqa: E402
from backend.llm import generate_promql, llm_available  # noqa: E402
from backend.metric_dict import content_dir  # noqa: E402

REL_TOL = 1e-3

# Per-item token usage: llm_router reports every completion to llm_usage.track;
# each item runs in its own task, so a ContextVar collects that item's calls.
_usage_sink: contextvars.ContextVar[list | None] = contextvars.ContextVar("eval_usage", default=None)
_orig_track = llm_usage.track


def _track(provider: str, model: str, usage: Any) -> None:
    sink = _usage_sink.get()
    if sink is not None:
        sink.append((llm_usage._tokens(usage, "prompt_tokens"), llm_usage._tokens(usage, "completion_tokens")))
    _orig_track(provider, model, usage)


llm_usage.track = _track


def split_of(item_id: str) -> str:
    """Fixed tune/holdout split by id hash (~60/40). Tuning looks only at `tune`
    failures; `holdout` is the headline number."""
    return "tune" if hashlib.sha256(item_id.encode()).digest()[0] < 154 else "holdout"


def load_items(path: Path) -> list[dict[str, Any]]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [i for i in doc.get("items") or [] if i.get("question") and i.get("promql")]


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def result_set(res: dict[str, Any]) -> dict[frozenset, float | None]:
    rows = res.get("result") or []
    if res.get("resultType") == "scalar":
        return {frozenset(): _num(rows[1])}
    out = {}
    # __name__ only matters when the result mixes metrics ({__name__=~"a|b"}):
    # dropping it there would collapse a's and b's series into one key.
    keep_name = len({(s.get("metric") or {}).get("__name__") for s in rows}) > 1
    for s in rows:
        labels = frozenset((k, v) for k, v in (s.get("metric") or {}).items()
                           if k != "__name__" or keep_name)
        out[labels] = _num((s.get("value") or [None, None])[1])
    return out


def _close(a: float | None, b: float | None, tol: float = REL_TOL) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=tol, abs_tol=1e-9)


def _same(a: dict, b: dict, tol: float = REL_TOL) -> bool:
    return a.keys() == b.keys() and all(_close(a[k], b[k], tol) for k in a)


# Unit choices the question leaves open: fraction vs percent, s vs ms.
_SCALES = (100.0, 0.01, 1000.0, 0.001)
# A question that names its unit does not get the scale leniency.
UNIT_WORDS = re.compile(r"毫秒|秒|百分比|%|percent|\bms\b|bps|字节|bytes?\b|比例|ratio|fraction", re.I)


def _scale(expected: dict, got: dict, tol: float = REL_TOL) -> float | None:
    """k such that got == k * expected on every series (same key sets)."""
    if expected.keys() != got.keys() or not any(expected.values()):
        return None
    for k in _SCALES:
        if all(_close(None if e is None else e * k, got[lbl], tol) for lbl, e in expected.items()):
            return k
    return None


def _project(rs: dict[frozenset, float | None], keep: set[str]) -> dict[frozenset, float | None] | None:
    out: dict[frozenset, float | None] = {}
    for labels, v in rs.items():
        k = frozenset((n, x) for n, x in labels if n in keep)
        if k in out:
            return None  # projection collapses series: not comparable this way
        out[k] = v
    return out


def compare(expected: dict, got: dict, allow_scale: bool = False,
            tol: float = REL_TOL) -> tuple[bool, str]:
    """(equivalent, how) for two non-empty result sets. `allow_scale` also
    accepts got == k * expected for k in _SCALES (how = "scaled xK")."""
    if _same(expected, got, tol):
        return True, "exact"
    if len(expected) != len(got):
        return False, f"series count {len(got)} != expected {len(expected)}"
    pe, pg = expected, got
    if expected.keys() != got.keys():
        common = {n for k in expected for n, _ in k} & {n for k in got for n, _ in k}
        pe, pg = _project(expected, common), _project(got, common)
        if pe is None or pg is None:
            return False, "values or label sets differ"
        if _same(pe, pg, tol):
            return True, "labels-projected"
    if allow_scale and (k := _scale(pe, pg, tol)):
        return True, f"scaled x{k:g}"
    return False, "values or label sets differ"


def norm_expr(e: str) -> str:
    e = re.sub(r"\s+", "", e or "").replace("'", '"')
    return e


_CMP = re.compile(r"==|!=|>=|<=|>|<")


def split_comparison(expr: str) -> tuple[str, str, float] | None:
    """`A <op> <number>` as the outermost operation (not inside any bracket, no
    top-level and/or/unless in A, no `bool`) → (A, op, number); else None."""
    depth, i, quote, last = 0, 0, "", None
    top: list[str] = []
    while i < len(expr):
        ch = expr[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in "\"'`":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and (m := _CMP.match(expr, i)):
            last = (i, m.group(), len(top))
            top.append(" " * len(m.group()))
            i = m.end()
            continue
        top.append(ch if depth == 0 and not quote else " ")
        i += 1
    if not last:
        return None
    pos, op, ntop = last
    try:
        value = float(expr[pos + len(op):].strip())
    except ValueError:
        return None
    if re.search(r"\b(and|or|unless)\b", "".join(top[:ntop])):
        return None
    return expr[:pos].strip(), op, value


_SELECTOR = re.compile(r"([A-Za-z_:][\w:]*)\s*\{([^{}]*)\}")
_MATCHER = re.compile(r"""\s*([A-Za-z_]\w*)\s*(=~|!~|!=|=)\s*("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')\s*,?""")


async def _count(sel: str, at: float) -> int:
    try:
        rs = result_set(await prom_client.query(f"count({sel})", time=at))
    except prom_client.SourceError:
        return -1
    return int(next(iter(rs.values())) or 0) if rs else 0


async def drop_redundant_matchers(expr: str, at: float) -> str:
    """Remove label matchers that select nothing extra here (e.g. {vendor="fortinet"}
    on a FortiGate-only metric, {job="snmp"} on an SNMP-only one) and sort the
    rest, so redundant-but-harmless filters do not decide an expression match."""
    out, pos = [], 0
    for m in _SELECTOR.finditer(expr):
        name, body = m.group(1), m.group(2)
        matchers = sorted((a, op, v.replace("'", '"')) for a, op, v in _MATCHER.findall(body))
        if not matchers or name in ("by", "without", "on", "ignoring"):
            continue
        sel = lambda ms: name + ("{" + ",".join(f"{a}{op}{v}" for a, op, v in ms) + "}" if ms else "")  # noqa: E731
        full = await _count(sel(matchers), at)
        if full > 0:
            for mt in list(matchers):
                rest = [x for x in matchers if x != mt]
                if await _count(sel(rest), at) == full:
                    matchers = rest
        out.append(expr[pos:m.start()])
        out.append(sel(matchers))
        pos = m.end()
    out.append(expr[pos:])
    return "".join(out)


_SET_OP = re.compile(r"\b(and|or|unless)\b")
_MATCHING = ("on", "ignoring", "group_left", "group_right")


def _match_paren(s: str, i: int) -> int:
    """Index of the ')' closing the '(' at i (strings skipped); -1 if none."""
    depth, quote, j = 0, "", i
    while j < len(s):
        ch = s[j]
        if quote:
            if ch == "\\":
                j += 1
            elif ch == quote:
                quote = ""
        elif ch in "\"'`":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


def _top_level(s: str) -> str:
    """s with everything inside brackets/strings blanked out."""
    out, depth, quote = [], 0, ""
    for ch in s:
        if quote:
            quote = "" if ch == quote else quote
            out.append(" ")
            continue
        if ch in "\"'`":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        out.append(ch if depth == 0 and ch not in ")]}" else " ")
    return "".join(out)


def strip_set_operand_parens(expr: str) -> str:
    """Drop grouping parens around an operand of and/or/unless (or around the
    whole expression) when the operand has no set operator of its own:
    comparisons bind tighter than set operators, so `(a == 3) and on(i) (b == 10)`
    is `a == 3 and on(i) b == 10`."""
    s = expr.strip()
    changed = True
    while changed:
        changed = False
        i = 0
        while (i := s.find("(", i)) >= 0:
            j = _match_paren(s, i)
            if j < 0:
                break
            before, after = s[:i].rstrip(), s[j + 1:].lstrip()
            if before.endswith(")"):  # on(...)/ignoring(...) (x)  vs  by (...) (x)
                k = before.rfind("(")
                word = re.findall(r"[A-Za-z_]\w*$", before[:k].rstrip())
                ok_before = bool(word) and word[0] in _MATCHING
            else:
                word = re.findall(r"[A-Za-z_]\w*$", before)
                ok_before = not before or (bool(word) and word[0] in ("and", "or", "unless"))
            ok_after = not after or bool(re.match(r"(and|or|unless)\b", after))
            if ok_before and ok_after and not _SET_OP.search(_top_level(s[i + 1:j])):
                s = s[:i] + s[i + 1:j] + s[j + 1:]
                changed = True
                break
            i += 1
    return s


async def canonical(expr: str, at: float) -> str:
    """Comparable text: redundant matchers dropped, Prometheus' own formatting
    (durations normalised, 7d == 1w), whitespace and parens around a bare
    selector removed."""
    expr = await drop_redundant_matchers(expr, at)
    try:
        expr = (await prom_client.validate(expr)).get("formatted") or expr
    except prom_client.SourceError:
        pass
    s = norm_expr(strip_set_operand_parens(expr))
    return re.sub(r"(?<![\w)])\(([\w:]+(?:\{[^{}()]*\})?(?:\[[^\]]*\])?)\)", r"\1", s)


async def relaxed_threshold(expected: list[str], gen: str, at: float, tol: float) -> str | None:
    """Both sides are `A op c` and the lab has no series past the threshold:
    compare the A sides instead, and require the same op and the same threshold
    (after the same unit scale)."""
    g = split_comparison(gen)
    if not g:
        return None
    for exp in expected:
        e = split_comparison(exp)
        if not e or e[1] != g[1]:
            continue
        try:
            es = result_set(await prom_client.query(e[0], time=at))
            gs = result_set(await prom_client.query(g[0], time=at))
        except prom_client.SourceError:
            continue
        if not es or not gs:
            continue
        ok, how = compare(es, gs, allow_scale=True, tol=tol)
        k = float(how.split("x")[1]) if how.startswith("scaled") else 1.0
        if ok and _close(e[2] * k, g[2], tol):
            return how
    return None


async def judge(item: dict[str, Any], gen_expr: str, at: float) -> dict[str, Any]:
    """Verdict fields for one generated expression (see module docstring)."""
    rec: dict[str, Any] = {}
    tol = float(item.get("rel_tol") or REL_TOL)
    allow_scale = not UNIT_WORDS.search(item["question"])
    expected_sets = []
    for exp in item["promql"]:
        try:
            expected_sets.append(result_set(await prom_client.query(exp, time=at)))
        except prom_client.SourceError as e:
            expected_sets.append(None)
            rec.setdefault("expected_errors", []).append(str(e)[:200])
    try:
        got = result_set(await prom_client.query(gen_expr, time=at))
    except prom_client.SourceError as e:
        got = None
        rec["generated_error"] = str(e)[:200]

    with_data = [s for s in expected_sets if s]
    rec["expected_has_data"] = bool(with_data)
    if with_data:
        if not got:
            return {**rec, "verdict": "fail",
                    "reason": "generated query failed" if got is None else "generated query returned no data"}
        reasons = []
        for s in with_data:
            ok, how = compare(s, got, allow_scale=allow_scale, tol=tol)
            if ok:
                return {**rec, "verdict": "result", "how": how}
            reasons.append(how)
        return {**rec, "verdict": "fail", "reason": "; ".join(sorted(set(reasons)))}
    # Expected has no data in this Prometheus: expression equality, then the
    # pre-threshold comparison.
    if any(norm_expr(gen_expr) == norm_expr(e) for e in item["promql"]):
        return {**rec, "verdict": "expr", "how": "text"}
    if got is not None:
        cg = await canonical(gen_expr, at)
        for e in item["promql"]:
            if await canonical(e, at) == cg:
                return {**rec, "verdict": "expr", "how": "canonical"}
        how = await relaxed_threshold(item["promql"], gen_expr, at, tol)
        if how:
            return {**rec, "verdict": "relaxed", "how": how}
    return {**rec, "verdict": "fail",
            "reason": "expected has no data here and expression differs"}


async def evaluate(item: dict[str, Any], at: float, pregen: dict[str, Any] | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    rec: dict[str, Any] = {"id": item["id"], "category": item.get("category"), "lang": item.get("lang"),
                           "lab_expect": item.get("lab_expect"), "split": split_of(item["id"]),
                           "difficulty": item.get("difficulty"), "question": item["question"],
                           "expected": item["promql"]}
    if pregen is not None:  # --rejudge: score a stored generation again, no model call
        keep = ("generated", "confidence", "provider", "gen_ms", "repaired", "llm_calls",
                "prompt_tokens", "completion_tokens")
        rec.update({k: pregen.get(k) for k in keep})
        if pregen.get("generated") is None:
            return {**rec, "verdict": "fail", "reason": pregen.get("reason") or "no query (refused)"}
    else:
        calls: list[tuple[int, int]] = []
        _usage_sink.set(calls)
        try:
            gen = await generate_promql(item["question"])
        except Exception as e:  # noqa: BLE001
            return {**rec, "verdict": "fail", "reason": f"generation error: {e}"[:300]}
        q = gen.get("query")
        rec.update(generated=q["expr"] if q else None, confidence=gen.get("confidence"),
                   provider=gen.get("provider"), gen_ms=int((time.perf_counter() - t0) * 1000),
                   repaired=gen.get("repaired"), llm_calls=len(calls),
                   prompt_tokens=sum(c[0] for c in calls), completion_tokens=sum(c[1] for c in calls))
        if not q:
            return {**rec, "verdict": "fail", "reason": "no query (refused)"}
    return {**rec, **await judge(item, rec["generated"], at)}


async def run(items: list[dict[str, Any]], concurrency: int,
              pregen: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    at = time.time()
    sem = asyncio.Semaphore(concurrency)

    async def one(it):
        async with sem:
            return await evaluate(it, at, None if pregen is None else pregen.get(it["id"], {}))

    return await asyncio.gather(*(one(i) for i in items))


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(results)
    verdicts = Counter(r["verdict"] for r in results)
    passed = n - verdicts["fail"]
    by_cat: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in results:
        by_cat[r.get("category") or "?"][1] += 1
        if r["verdict"] != "fail":
            by_cat[r.get("category") or "?"][0] += 1
    no_data = sum(1 for r in results if r.get("expected_has_data") is False)
    with_data = [r for r in results if r.get("expected_has_data")]
    # Content pack's lab_expect: nonempty / scenario (needs lab/scenario.sh) / empty (no such data in lab).
    by_expect: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in results:
        k = r.get("lab_expect") or "nonempty"  # the pack's default when omitted
        by_expect[k][1] += 1
        by_expect[k][0] += r["verdict"] != "fail"
    by_split: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in results:
        by_split[r.get("split") or "?"][1] += 1
        by_split[r.get("split") or "?"][0] += r["verdict"] != "fail"
    timed = [r for r in results if r.get("gen_ms") is not None]

    def avg(key: str) -> float | None:
        return round(sum(r.get(key) or 0 for r in timed) / len(timed), 1) if timed else None

    return {"total": n, "passed": passed, "pass_rate": round(passed / n, 4) if n else 0.0,
            "by_split": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_split.items())},
            "by_lab_expect": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_expect.items())},
            "avg_gen_ms": avg("gen_ms"), "avg_llm_calls": avg("llm_calls"),
            "avg_prompt_tokens": avg("prompt_tokens"), "avg_completion_tokens": avg("completion_tokens"),
            "result_set_pass_rate_on_items_with_data":
                round(sum(r["verdict"] == "result" for r in with_data) / len(with_data), 4) if with_data else None,
            "by_verdict": dict(verdicts),
            "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_cat.items())},
            "expected_without_data_here": no_data,
            "generator": "llm" if llm_available() else "heuristic (no LLM provider configured)"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--file", default=str(content_dir() / "eval" / "nl2promql.yaml"))
    ap.add_argument("--ids", default="")
    ap.add_argument("--lab-expect", default="",
                    help="comma list of lab_expect values to keep (e.g. nonempty)")
    ap.add_argument("--split", default="", choices=["", "tune", "holdout"],
                    help="only the fixed tuning or holdout subset")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--rejudge", default="",
                    help="re-score the generations stored in an earlier --out report (no model calls)")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--out", default="")
    ap.add_argument("--gate", type=float, default=0.0)
    args = ap.parse_args()

    class _WithError(logging.Formatter):  # show why a provider / repair call failed
        def format(self, record: logging.LogRecord) -> str:
            extra = {k: record.__dict__[k] for k in ("error", "duration_ms") if k in record.__dict__}
            return f"{super().format(record)} {extra}" if extra else super().format(record)

    handler = logging.StreamHandler()
    handler.setFormatter(_WithError("%(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])

    items = load_items(Path(args.file))
    if args.ids:
        want = set(args.ids.split(","))
        items = [i for i in items if i["id"] in want]
    if args.lab_expect:
        keep = set(args.lab_expect.split(","))
        items = [i for i in items if (i.get("lab_expect") or "nonempty") in keep]
    if args.split:
        items = [i for i in items if split_of(i["id"]) == args.split]
    if args.limit:
        items = items[: args.limit]
    pregen = None
    if args.rejudge:
        old = json.loads(Path(args.rejudge).read_text(encoding="utf-8"))["results"]
        pregen = {r["id"]: r for r in old}
        items = [i for i in items if i["id"] in pregen]
    results = asyncio.run(run(items, args.concurrency, pregen))
    summary = summarize(results)
    report = {"summary": summary, "failures": [r for r in results if r["verdict"] == "fail"],
              "results": results}
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nfailures ({len(report['failures'])}):")
    for r in report["failures"]:
        print(f"  {r['id']:<10} {r.get('reason', '')[:70]:<70} | gen: {(r.get('generated') or '-')[:80]}")
    return 1 if args.gate and summary["pass_rate"] < args.gate else 0


if __name__ == "__main__":
    sys.exit(main())
