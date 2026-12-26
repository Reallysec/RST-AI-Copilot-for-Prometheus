# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Notify config + outbox on PostgreSQL: CAS on the config document, idempotent
enqueue, delivery / retry / dead-letter, lease guard, requeue, and the generic
webhook channel's signature."""
from __future__ import annotations

import hashlib
import hmac

import pytest
from cryptography.fernet import Fernet

from backend.api_errors import ApiError
from backend.notify import channels, config, outbox, secret_box, webhook
from backend.notify.errors import ChannelError

HOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/abc-secret"


@pytest.fixture
def store(pg, monkeypatch):
    monkeypatch.setenv("RST_SECRET_KEY", Fernet.generate_key().decode())
    secret_box.reset_cache()
    yield pg
    secret_box.reset_cache()


async def _target(**over):
    t = {"channel": "feishu", "name": "网络值班", "webhook_url": HOOK, "periods": ["daily"],
         "findings": True, "finding_severity": "critical"}
    t.update(over)
    cfg = await config.upsert_target(t)
    return cfg["targets"][-1]


@pytest.mark.asyncio
async def test_config_round_trip_redacts_and_subscribes(store):
    t = await _target()
    assert t["webhook_set"] and t["webhook_host"] == "open.feishu.cn" and "webhook_url_enc" not in t
    assert "abc-secret" not in str(store.rows("SELECT doc FROM rst_notify_config"))
    assert [x["id"] for x in await config.targets_for_period("daily")] == [t["id"]]
    assert await config.targets_for_period("weekly") == []
    # Subscribed at critical: a warning finding does not reach it.
    assert await config.targets_for_finding("warning") == []
    assert (await config.targets_for_finding("critical"))[0]["webhook_url"] == HOOK


@pytest.mark.asyncio
async def test_a_stale_version_cannot_overwrite(store):
    await _target()
    cfg, ver = await config._read_doc()
    await _target(name="second")                     # someone else saved meanwhile
    with pytest.raises(ApiError) as ei:
        await config._write_doc({**cfg, "targets": []}, ver)
    assert ei.value.code == "notify_config_conflict"
    assert len((await config.get_config())["targets"]) == 2


@pytest.mark.asyncio
async def test_delivery_success_retry_dead_and_requeue(store, monkeypatch):
    t = await config.get_target_raw((await _target())["id"])
    assert await outbox.enqueue("report", "daily-2026-10-05", t, {"msg": 1}) is True
    assert await outbox.enqueue("report", "daily-2026-10-05", t, {"msg": 1}) is False  # idempotent

    calls = []

    async def flaky(kind, target, body):
        calls.append(target["webhook_url"])
        raise ChannelError(f"timeout to {target['webhook_url']}", retryable=True)

    monkeypatch.setattr(channels, "send", flaky)
    assert await outbox.tick() == 1 and calls == [HOOK]
    row = (await outbox.list_deliveries())[0]
    assert row["status"] == "failed" and row["attempts"] == 1
    assert "abc-secret" not in row["last_error"] and "open.feishu.cn" in row["last_error"]
    assert await outbox.tick() == 0, "backoff: not due yet"

    async def rejected(kind, target, body):
        raise ChannelError("sign not match", retryable=False)

    monkeypatch.setattr(channels, "send", rejected)
    store.run("UPDATE rst_notify_deliveries SET next_attempt_at = now()")
    await outbox.tick()
    assert (await outbox.list_deliveries(status="dead"))[0]["attempts"] == 2
    assert await outbox.requeue(row["id"]) is True

    async def ok(kind, target, body):
        return None

    monkeypatch.setattr(channels, "send", ok)
    await outbox.tick()
    assert (await outbox.list_deliveries())[0]["status"] == "sent"
    assert await outbox.requeue("nope") is False


@pytest.mark.asyncio
async def test_a_sender_that_lost_its_lease_cannot_write(store):
    t = await config.get_target_raw((await _target())["id"])
    await outbox.enqueue("finding", "r1", t, {})
    (mine,) = await outbox._claim_due()
    # Lease expired and another worker took the row.
    store.run("UPDATE rst_notify_deliveries SET claimed_at = now() - interval '1 hour'")
    (theirs,) = await outbox._claim_due()
    await outbox._finish(theirs, ok=True)
    await outbox._finish(mine, ok=False, error="late", retryable=True)
    assert (await outbox.list_deliveries())[0]["status"] == "sent"


@pytest.mark.asyncio
async def test_dispatch_finding_masks_and_renders_per_channel(store, monkeypatch):
    await _target(finding_severity="warning")
    await _target(channel="webhook", name="ITSM", webhook_url="https://itsm.corp/hook", secret="k",
                  finding_severity="warning")
    n = await outbox.dispatch_finding({"severity": "warning", "title": "Uplink flapping",
                                       "instance": "core-01"}, "investigate:1")
    assert n == 2
    bodies = {r["channel"]: r["body"] for r in store.rows("SELECT channel, body FROM rst_notify_deliveries")}
    assert bodies["feishu"]["msg_type"] == "interactive"
    assert bodies["webhook"]["kind"] == "finding" and bodies["webhook"]["source"] == "rst_prometheus_ai_copilot"


@pytest.mark.asyncio
async def test_escalation_push_respects_the_target_switch(store):
    on = await _target(finding_severity="warning")
    assert on["escalations"] is True                       # default on
    await _target(name="no-escalations", finding_severity="warning", escalations=False)
    assert len(await config.targets_for_finding("warning")) == 2   # plain findings: both
    assert [t["id"] for t in await config.targets_for_finding("warning", escalation=True)] == [on["id"]]
    n = await outbox.dispatch_finding({"severity": "warning", "title": "[升级] X"}, "escalate:1", escalation=True)
    assert n == 1


@pytest.mark.asyncio
async def test_escalations_and_findings_are_independent_switches(store):
    """D32: each push type is decided by its own switch."""
    esc_only = await _target(name="esc-only", findings=False, escalations=True)
    findings_only = await _target(name="findings-only", findings=True, finding_severity="critical", escalations=False)
    ids = lambda ts: sorted(t["id"] for t in ts)  # noqa: E731
    # Escalation: only the escalation switch counts, and no severity filter (a person decided).
    assert ids(await config.targets_for_finding("warning", escalation=True)) == [esc_only["id"]]
    # Investigation finding: only the findings switch (and its severity).
    assert ids(await config.targets_for_finding("critical")) == [findings_only["id"]]
    assert await config.targets_for_finding("warning") == []


@pytest.mark.asyncio
async def test_independent_switch_migration_keeps_old_behaviour(store):
    """Before D32 a findings-off target never got escalations; the migration keeps it that way."""
    from pathlib import Path

    a = await _target(name="reports-only", findings=False)
    b = await _target(name="findings", findings=True)
    assert a["escalations"] is True
    sql = (Path(store.MIGRATIONS_DIR) / "delivery" / "003_notify_escalations_independent.sql").read_text(
        encoding="utf-8")
    store.run(sql)
    by = {t["id"]: t for t in store.rows("SELECT doc FROM rst_notify_config")[0]["doc"]["targets"]}
    assert by[a["id"]]["escalations"] is False and by[b["id"]]["escalations"] is True


@pytest.mark.asyncio
async def test_escalations_migration_backfills_old_targets(store):
    from pathlib import Path

    await _target()
    doc = store.rows("SELECT doc FROM rst_notify_config")[0]["doc"]
    for t in doc["targets"]:
        t.pop("escalations")
    store.run("UPDATE rst_notify_config SET doc = %s", (store.Json(doc),))
    sql = (Path(store.MIGRATIONS_DIR) / "delivery" / "002_notify_escalations.sql").read_text(encoding="utf-8")
    store.run(sql)
    assert store.rows("SELECT doc FROM rst_notify_config")[0]["doc"]["targets"][0]["escalations"] is True


def test_webhook_signature_is_hmac_of_the_raw_body():
    raw = b'{"a":1}'
    assert webhook.sign("k", raw) == "sha256=" + hmac.new(b"k", raw, hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_a_batch_that_outlives_its_lease_is_not_sent_twice(store, monkeypatch):
    t = await config.get_target_raw((await _target())["id"])
    for ref in ("r1", "r2", "r3"):
        await outbox.enqueue("finding", ref, t, {"ref": ref})
    sent = []

    async def slow(kind, target, body):
        sent.append(body["ref"])
        if len(sent) == 1:  # this send takes longer than the lease; another replica ticks meanwhile
            store.run("UPDATE rst_notify_deliveries SET claimed_at = now() - interval '1 hour'"
                      " WHERE status = 'sending' AND body->>'ref' <> %s", (body["ref"],))
            await outbox.tick()

    monkeypatch.setattr(channels, "send", slow)
    await outbox.tick()
    assert sorted(sent) == ["r1", "r2", "r3"]
    assert {r["status"] for r in await outbox.list_deliveries()} == {"sent"}


@pytest.mark.asyncio
async def test_the_lease_restarts_before_each_send(store, monkeypatch):
    t = await config.get_target_raw((await _target())["id"])
    await outbox.enqueue("finding", "r1", t, {})
    (row,) = await outbox._claim_due()
    store.run("UPDATE rst_notify_deliveries SET claimed_at = now() - interval '100 seconds'")
    assert await outbox._still_ours(row) is True
    age = store.rows("SELECT extract(epoch FROM now() - claimed_at) AS s FROM rst_notify_deliveries")[0]["s"]
    assert age < 10
