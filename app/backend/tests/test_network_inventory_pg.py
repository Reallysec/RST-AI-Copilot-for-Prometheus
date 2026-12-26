# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Device inventory against a real PostgreSQL (skipped without RST_TEST_PG_URL)."""
from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from backend import main
from backend.network import context, store

CSV = (
    "hostname,vendor,role,site,model,mgmt_ip,sys_object_id,monitored,owner\n"
    "fw-01,huawei,firewall,dc1,USG6650E,10.0.0.1,1.3.6.1.4.1.2011.2.338.10,yes,alice\n"
    "acc-11,cisco,access,campus-b,C9200L-48P-4X,10.0.0.2,,no,\n"
)


def _discovered(inst, **kw):
    base = {"instance": inst, "hostname": inst, "vendor": "generic", "model": "", "role": "",
            "site": "", "sys_object_id": "", "sys_descr": ""}
    return {**base, **kw}


def test_discovery_respects_pinned_fields_and_never_blanks(pg):
    store.upsert_discovered([_discovered("sw1", vendor="cisco", site="dc1", model="C9300")])
    store.update_device("sw1", {"site": "bj-01", "owner": "bob"})
    store.upsert_discovered([_discovered("sw1", vendor="cisco", site="dc2", model="")])
    d = store.get_device("sw1")
    assert (d["site"], d["owner"], d["model"]) == ("bj-01", "bob", "C9300")
    assert set(d["pinned"]) == {"site", "owner"}
    assert d["source"] == "discovered" and d["last_seen"] is not None


def test_csv_roundtrip_and_metrics_export(pg):
    rows, errors = store.parse_csv(CSV)
    assert errors == []
    assert store.import_rows(rows) == {"created": 2, "updated": 0}
    d = store.get_device("acc-11")
    assert d["monitored"] is False and d["model"] == "C9200L-48P-4X"
    out = store.export_csv()
    assert out.splitlines()[0].startswith("hostname,vendor,role")
    assert "fw-01,huawei,firewall,dc1,USG6650E,10.0.0.1,1.3.6.1.4.1.2011.2.338.10,yes,alice" in out

    store.replace_interfaces("fw-01", [{"if_index": "1", "if_name": "GE0/1", "if_alias": ""},
                                       {"if_index": "2", "if_name": "GE0/2", "if_alias": "up"}])
    assert store.set_interface_policy("fw-01", "1", "critical")
    store.update_device("fw-01", {"ha_configured": True})

    c = TestClient(main.app)
    r = c.get("/metrics/inventory")
    assert r.status_code == 200
    assert 'rst_firewall_session_capacity{instance="fw-01"} 12000000' in r.text  # preset (D2)
    assert 'rst_interface_policy{instance="fw-01",ifIndex="1",ifName="GE0/1",policy="critical"} 1' in r.text
    assert 'rst_device_ha_configured{instance="fw-01"} 1' in r.text
    assert 'rst_device_ha_configured{instance="acc-11"} 0' in r.text
    # Access switch: no capacity series even though a model is set.
    assert 'session_capacity{instance="acc-11"}' not in r.text

    # Interfaces that vanished are dropped unless they carry a policy.
    store.replace_interfaces("fw-01", [])
    assert [i["if_index"] for i in store.list_interfaces("fw-01")] == ["1"]


def test_capacity_table_overrides_preset_case_insensitively(pg):
    store.set_capacity("usg6650e", 5)
    caps = {c["model"].lower(): c for c in store.list_capacities()}
    assert caps["usg6650e"]["max_sessions"] == 5 and caps["usg6650e"]["builtin"] is False
    assert store.delete_capacity("USG6650E")


def test_routes_crud_audit_and_context(pg, monkeypatch):
    from backend import audit

    events = []

    async def fake_write(action, **kw):
        events.append(action)

    monkeypatch.setattr(audit, "write_event", fake_write)
    c = TestClient(main.app)
    r = c.post("/api/network/inventory/devices", json={"instance": "core-01", "role": "core", "owner": "noc"})
    assert r.status_code == 200, r.text
    assert c.post("/api/network/inventory/devices", json={"instance": "core-01"}).status_code == 409
    assert c.patch("/api/network/inventory/devices/core-01", json={"role": "bogus"}).status_code == 400
    assert c.patch("/api/network/inventory/devices/core-01", json={"ha_configured": True}).status_code == 200
    assert c.put("/api/network/inventory/devices/core-01/interfaces/9/policy",
                 json={"policy": "critical"}).status_code == 404
    r = c.post("/api/network/inventory/import", content=CSV.encode(), headers={"Content-Type": "text/csv"})
    assert r.json()["created"] == 2
    assert c.get("/api/network/inventory/export.csv").text.count("\n") == 4
    assert c.get("/api/network/devices/core-01/context").json()["context"]["owner"] == "noc"
    ctx = asyncio.run(context.device_contexts(["core-01", "nope"]))
    assert set(ctx) == {"core-01"} and ctx["core-01"]["ha_configured"] is True
    assert c.delete("/api/network/inventory/devices/core-01").status_code == 200
    assert {"network_device_create", "network_device_update", "network_inventory_import",
            "network_device_delete"} <= set(events)


def test_inventory_without_database_is_a_clear_503():
    r = TestClient(main.app).get("/api/network/inventory/devices")
    assert r.status_code == 503 and r.json()["code"] == "network_db_required"
    assert asyncio.run(context.device_context("x")) is None


def test_scheduled_discovery_claims_once_per_interval_and_records_outcome(pg, monkeypatch):
    """D14: N replicas → one scheduled run per interval; manual always runs; outcome recorded."""
    from backend.network import discovery

    monkeypatch.setenv("RST_DISCOVERY_INTERVAL_SECONDS", "3600")
    calls = []

    async def fake_discover():
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("prometheus down")
        return {"devices": 2, "created": 1, "updated": 1, "interfaces": 5, "by_vendor": {"cisco": 2},
                "no_sysobjectid": [], "label_mismatch": []}

    monkeypatch.setattr(discovery, "discover", fake_discover)
    assert discovery.status()["last"] is None
    assert asyncio.run(discovery.run("scheduled"))["devices"] == 2
    assert asyncio.run(discovery.run("scheduled")) is None  # another replica / same hour: skipped
    assert asyncio.run(discovery.run("manual"))["created"] == 1
    try:
        asyncio.run(discovery.run("manual"))
    except RuntimeError:
        pass
    st = discovery.status()
    assert len(calls) == 3
    assert st["last"]["trigger"] == "manual" and st["last"]["ok"] is False
    assert "prometheus down" in st["last"]["error"]
    assert st["next_at"] is not None and st["interval_seconds"] == 3600

    r = TestClient(main.app).get("/api/network/inventory/discover/status")
    assert r.status_code == 200 and r.json()["last"]["error"] == "prometheus down"


def test_empty_or_failed_discovery_retries_after_five_minutes(pg, monkeypatch):
    """Fresh install: first run finds nothing → retry in RETRY_SECONDS, not the full hour."""
    from backend import db
    from backend.network import discovery

    monkeypatch.setenv("RST_DISCOVERY_INTERVAL_SECONDS", "3600")
    found = [0]

    async def fake_discover():
        return {"devices": found[0], "created": found[0], "interfaces": 0}

    def age(minutes):
        db.run("UPDATE net_discovery_state SET started_at = now() - make_interval(mins => %s) WHERE id = 1",
               (minutes,))

    monkeypatch.setattr(discovery, "discover", fake_discover)
    assert asyncio.run(discovery.run("scheduled"))["devices"] == 0
    assert asyncio.run(discovery.run("scheduled")) is None  # retry not due yet
    st = discovery.status()
    assert (st["next_at"] - st["last"]["started_at"]).total_seconds() == discovery.RETRY_SECONDS
    age(6)
    found[0] = 3
    assert asyncio.run(discovery.run("scheduled"))["devices"] == 3
    age(6)
    assert asyncio.run(discovery.run("scheduled")) is None  # devices found: back to hourly
    assert discovery.status()["interval_seconds"] == 3600
