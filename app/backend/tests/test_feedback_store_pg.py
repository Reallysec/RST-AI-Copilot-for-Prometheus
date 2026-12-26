# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""feedback_store on PostgreSQL + the admin endpoints that read it."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import feedback_store as fs


@pytest.mark.asyncio
async def test_failed_cases_newest_first_delete_and_cap(pg, monkeypatch):
    monkeypatch.setattr(fs, "MAX_CASES", 3)
    for i in range(5):
        await fs.add_failed_case({"question": f"q{i}", "correct": False}, owner="alice")
    page = await fs.list_failed_cases(limit=10)
    assert page["total"] == 3
    assert [c["question"] for c in page["cases"]] == ["q4", "q3", "q2"]
    newest = page["cases"][0]["id"]
    assert await fs.delete_failed_case(newest)
    assert not await fs.delete_failed_case(newest)
    assert (await fs.list_failed_cases())["total"] == 2


@pytest.mark.asyncio
async def test_corrections_are_logged_with_outcome(pg):
    await fs.record_correction("rejected", "再试一次", owner="bob")
    await fs.record_correction("captured", "核心交换机看 ifHCInOctets", owner="bob",
                               title="t", content="c", kb_doc_id="kb-1")
    page = await fs.list_corrections()
    assert page["total"] == 2
    assert [r["outcome"] for r in page["items"]] == ["captured", "rejected"]
    assert page["items"][0]["kb_doc_id"] == "kb-1"


@pytest.mark.asyncio
async def test_legacy_es_keys_read_as_promql(pg):
    await fs.add_failed_case({"question": "q", "index": "logs-*", "dsl": {"expr": "up"},
                              "suggested_dsl": {"expr": "up == 0"}, "dsl_was_edited": True})
    case = (await fs.list_failed_cases())["cases"][0]
    assert case["promql"] == {"expr": "up"} and case["suggested_promql"] == {"expr": "up == 0"}
    assert case["promql_was_edited"] is True
    assert not {"index", "dsl", "suggested_dsl", "dsl_was_edited"} & case.keys()


@pytest.mark.asyncio
async def test_no_database_degrades_to_nothing_recorded():
    await fs.add_failed_case({"question": "q"})
    assert await fs.list_failed_cases() == {"total": 0, "cases": []}
    assert await fs.list_corrections() == {"total": 0, "items": []}


def test_feedback_endpoint_writes_and_admin_reads_back(pg, monkeypatch):
    from backend import auth
    from backend.main import app
    # The empty user table knows no admin; the role check is not under test here.
    monkeypatch.setattr(auth, "is_admin", lambda request: True)
    c = TestClient(app)
    r = c.post("/api/feedback", json={"question": "上行口带宽", "promql": {"expr": "up"},
                                       "correct": False, "comment": None})
    assert r.status_code == 200, r.text
    r = c.get("/api/feedback/failed-cases")
    assert r.status_code == 200, r.text
    cases = r.json()
    assert cases["total"] == 1 and cases["cases"][0]["question"] == "上行口带宽"
    assert cases["cases"][0]["promql"] == {"expr": "up"}
    assert c.delete(f"/api/feedback/failed-cases/{cases['cases'][0]['id']}").json() == {"ok": True}
    assert c.delete("/api/feedback/failed-cases/999999").status_code == 404
    assert c.get("/api/feedback/corrections").json()["total"] == 0
