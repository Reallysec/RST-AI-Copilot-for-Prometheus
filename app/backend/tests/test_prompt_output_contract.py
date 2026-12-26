# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Every JSON-emitting prompt must carry the same output contract.

These are the rules whose ABSENCE is invisible until a customer sees it: a
prompt without the half-width-punctuation clause parses fine in testing and then
returns "AI 返回格式错误" the first time the model reaches for a full-width ，.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend import prompts  # noqa: E402
from conftest import premium_core  # noqa: E402

# The four that declare a JSON schema inline and share _JSON_ONLY +
# _OUTPUT_DISCIPLINE. SYSTEM_PROMPT and the detection-rule prompt use the
# numbered "严格遵守：" form and carry their own copy of these rules — they are
# deliberately excluded (SYSTEM_PROMPT in particular is pinned by the NL→DSL
# eval gate, so it does not get edited for tidiness).
#
# Read through the getters, not the constants: the investigate and triage
# prompts live in their engines, not in prompts.py.
SCHEMA_PROMPTS = [
    ("explain", None, prompts.explain_system_prompt),
    ("explain_result", None, prompts.explain_result_system_prompt),
    ("investigate", "alert_investigation", prompts.investigate_system_prompt),
    ("triage", "alert_triage", prompts.triage_system_prompt),
]
_IDS = [p[0] for p in SCHEMA_PROMPTS]


def _text(feature, getter):
    if feature:
        premium_core(feature)
    return getter()


@pytest.mark.parametrize("name,feature,getter", SCHEMA_PROMPTS, ids=_IDS)
def test_schema_prompts_forbid_full_width_json_punctuation(name, feature, getter):
    assert "半角" in _text(feature, getter)


@pytest.mark.parametrize("name,feature,getter", SCHEMA_PROMPTS, ids=_IDS)
def test_schema_prompts_carry_the_output_discipline(name, feature, getter):
    text = _text(feature, getter)
    for rule in ("不复述输入", "不含糊其辞", "不硬凑"):
        assert rule in text, f"{name} lost «{rule}»"


@pytest.mark.parametrize("name,feature,getter", SCHEMA_PROMPTS, ids=_IDS)
def test_the_shared_language_rule_is_not_also_duplicated_per_prompt(name, feature, getter):
    """It used to be four near-copies with different example terms."""
    assert _text(feature, getter).count("中文输出，技术术语保留英文") == 1
