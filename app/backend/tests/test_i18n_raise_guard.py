# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Guard: exception messages written in Chinese must go through output_lang.t().

About 60 call sites do `ApiError(..., reason=e)`, which puts the exception text into the
English error template as-is. A bare Chinese literal in a `raise` would leak into the
English UI, so every Chinese string inside a raised exception has to sit in a t(zh, en) call.
ApiError itself is exempt: its code maps to templates in both languages.
"""
import ast
import pathlib
import re

BACKEND = pathlib.Path(__file__).resolve().parents[1]
CJK = re.compile(r"[一-鿿]")


def _is_t_call(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and (
        getattr(node.func, "id", None) == "t" or getattr(node.func, "attr", None) == "t"
    )


def _has_bare_cjk(node: ast.AST) -> bool:
    if _is_t_call(node):
        return False
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value):
        return True
    return any(_has_bare_cjk(c) for c in ast.iter_child_nodes(node))


def test_no_untranslated_chinese_in_raised_exceptions():
    offenders = []
    for path in BACKEND.rglob("*.py"):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)):
                continue
            func = node.exc.func
            if (getattr(func, "id", None) or getattr(func, "attr", None)) == "ApiError":
                continue
            if _has_bare_cjk(node.exc):
                offenders.append(f"{path.relative_to(BACKEND)}:{node.lineno}")
    assert not offenders, "wrap these messages in output_lang.t(zh, en): " + ", ".join(offenders)
