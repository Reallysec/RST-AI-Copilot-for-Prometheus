#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Lab self-check against a running Prometheus (stdlib only).

    python lab/check.py [--prom http://localhost:19090] [--wait 240]

Retries until every check passes or --wait seconds elapse; exit 0 = all good.
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request

# (description, PromQL, predicate on the scalar result)
# Checks that fail by design while snmp_dead / unreachable are on; skipped with --allow-scenarios.
STRICT = {"没有 down 的采集目标", "probe_success 没有失败"}
MIN_UP = 30  # lowered by --allow-scenarios (snmp_dead + unreachable take out 2 snmp, 1 icmp)

CHECKS = [
    ("snmp 采集目标 up 数", 'count(up{job="snmp"} == 1)', lambda v: v >= MIN_UP),
    # blackbox up stays 1 even when the probe fails (probe_success carries that)
    ("blackbox icmp 目标 up 数", 'count(up{job="blackbox-icmp"} == 1)', lambda v: v >= 30),
    ("没有 down 的采集目标", 'count(up{job=~"snmp|blackbox.*"} == 0)', lambda v: v == 0),
    ("ifHCInOctets 有数据（序列数）", "count(ifHCInOctets)", lambda v: v > 100),
    ("ifHCInOctets 覆盖设备数", "count(count by (instance) (ifHCInOctets))", lambda v: v >= MIN_UP),
    ("ifOperStatus 有数据", "count(ifOperStatus)", lambda v: v > 100),
    ("ifHighSpeed 有数据", "count(ifHighSpeed)", lambda v: v > 100),
    ("计数器在增长（rate>0 的接口数）", "count(rate(ifHCInOctets[2m]) > 0)", lambda v: v > 50),
    ("probe_success 有数据", "count(probe_success)", lambda v: v >= 34),
    ("probe_success 没有失败", "count(probe_success == 0)", lambda v: v == 0),
    ("LLDP 邻居表有数据", "count(lldpRemSysName)", lambda v: v > 30),
    ("sysObjectID 有数据", "count(sysObjectID)", lambda v: v >= MIN_UP),
]

# one representative metric per vendor/generic module
MODULE_METRICS = [
    "hwEntityCpuUsage", "hwEntityFanState", "hwEntityPwrState", "hh3cEntityExtCpuUsage", "hh3cDevMFanStatus",
    "cpmCPUTotal5minRev", "ciscoEnvMonTemperatureStatusValue", "cfwConnectionStatValue", "cfwHardwareStatusValue",
    "jnxOperatingCPU", "jnxJsSPUMonitoringCurrentFlowSession", "fgSysCpuUsage", "fgSysSesCount",
    "fgHwSensorEntValue", "panSessionActive", "fwNumConn", "procUsage", "sensorsTemperatureValue",
    "hrProcessorLoad", "hrStorageUsed", "entPhySensorValue", "hwSecStatMonTotalSess", "hwVgmpGroupCfgState",
    "hh3cSessionStatCount", "ruijieCPUUtilization5Min", "ruijieSystemFanStatus", "sfSysCpuUsage",
    "sfSessionCount", "zxr10SystemCpuUtility5m", "mpCpuUsage5Min", "hillstoneSysCpuUtil",
    "hillstoneSysSessionCount", "ifType_info", "lldpLocPortId",
    "hh3cTransceiverCurRXPower", "entSensorValue", "entSensorThresholdValue", "bgpPeerState",
]


def query(prom, q):
    url = f"{prom}/api/v1/query?" + urllib.parse.urlencode({"query": q})
    with urllib.request.urlopen(url, timeout=10) as r:
        res = json.load(r)["data"]["result"]
    return float(res[0]["value"][1]) if res else 0.0


def run(prom, strict=True):
    rows = [(d, q, p) for d, q, p in CHECKS if strict or d not in STRICT]
    rows += [(f"指标存在: {m}", f"count({m})", lambda v: v > 0) for m in MODULE_METRICS]
    results = []
    for desc, q, pred in rows:
        try:
            v = query(prom, q)
            results.append((pred(v), desc, q, v))
        except Exception as e:  # report and keep going
            results.append((False, desc, q, f"ERR {e}"))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prom", default="http://localhost:19090")
    ap.add_argument("--wait", type=int, default=240)
    ap.add_argument("--allow-scenarios", action="store_true",
                    help="lab is shared and fault scenarios may be on: skip the all-up checks")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to GBK
    global MIN_UP
    if a.allow_scenarios:
        MIN_UP = 28
    deadline = time.time() + a.wait
    while True:
        results = run(a.prom, strict=not a.allow_scenarios)
        if all(r[0] for r in results) or time.time() > deadline:
            break
        print(f"... {sum(not r[0] for r in results)} 项未通过，15s 后重试", flush=True)
        time.sleep(15)
    for ok, desc, q, v in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {desc:40s} {q} = {v}")
    failed = sum(not r[0] for r in results)
    print(f"\n{len(results) - failed}/{len(results)} 通过")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
