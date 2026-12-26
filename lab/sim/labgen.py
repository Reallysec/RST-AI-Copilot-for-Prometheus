#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""RST network lab: simulated devices for snmpsim.

One source of truth: the DEVICES/LINKS topology and the per-vendor metric
specs below produce BOTH the snmprec files snmpsim serves AND the
snmp_exporter module config, so the two cannot drift apart.

Commands:
  run                      write snmprec files every tick, supervise snmpsim
  on <scenario>            enable a fault scenario  (see SCENARIOS)
  off <scenario>|all       disable a scenario
  list                     show scenarios and which are active
  gen-config <lab_dir>     regenerate snmp.yml / scrape-*.yml / inventory.csv
  selftest                 fast in-memory checks, no network
"""
import json
import math
import os
import random
import signal
import subprocess
import sys
import time
import zlib

SEED = int(os.environ.get("LAB_SEED", "20261005"))
DATA = os.environ.get("LAB_DATA_DIR", "/data")
STATE = os.environ.get("LAB_STATE_DIR", "/state")
TICK = float(os.environ.get("LAB_TICK_SECONDS", "5"))
SAT_HOURS = float(os.environ.get("LAB_SATURATION_HOURS", "4"))
SAT_FAST_MINUTES = float(os.environ.get("LAB_SATURATION_FAST_MINUTES", "15"))
OPTIC_MINUTES = float(os.environ.get("LAB_OPTIC_MINUTES", "48"))  # optic_decay: start -> loss of signal
UNREACHABLE = "acc-04"  # served by its own container (lab-acc-04) so it can vanish from the network
SNMP_PORT = 1161
TZ_OFFSET = 8 * 3600  # diurnal curve follows Asia/Shanghai working hours

# --------------------------------------------------------------------------
# Standard OIDs
# --------------------------------------------------------------------------
SYS = "1.3.6.1.2.1.1"
IF = "1.3.6.1.2.1.2.2.1"
IFX = "1.3.6.1.2.1.31.1.1.1"
ENT = "1.3.6.1.2.1.47.1.1.1.1"
ENT_NAME = ENT + ".7"
ENT_SENSOR = "1.3.6.1.2.1.99.1.1.1"
HR_CPU = "1.3.6.1.2.1.25.3.3.1.2"
HR_STORAGE = "1.3.6.1.2.1.25.2.3.1"
LLDP_LOC_PORT = "1.0.8802.1.1.2.1.3.7.1"
LLDP_REM = "1.0.8802.1.1.2.1.4.1.1"

# entPhysicalIndex layout shared by every simulated device
E_CHASSIS, E_BOARD, E_FANS, E_PSUS, E_TEMP = 1, 2, (11, 12), (21, 22), 31

# snmprec type tags
INT, STR, OIDT, IPA, C32, G32, TT, C64 = 2, 4, 6, 64, 65, 66, 67, 70


# --------------------------------------------------------------------------
# Metric spec helper.  rows: [(index_tuple, fn(h) -> value)], () = scalar, or a
# function of the device returning such a list (per-interface / per-peer tables).
# idx: index label names, or (name, snmp_exporter index type) for non-integer ones.
# lookup: (labelname, column_oid) resolved on the same index; lookups: raw
# snmp_exporter lookup list when that is not enough (other index, other type).
# --------------------------------------------------------------------------
def M(name, oid, rows, tag=G32, typ="gauge", idx=(), lookup=None, help="", metric=True, lookups=None):
    return dict(name=name, oid=oid, rows=rows, tag=tag, typ=typ, idx=idx,
                lookup=lookup, help=help, metric=metric, lookups=lookups)


def rows_of(m, d):
    return m["rows"](d) if callable(m["rows"]) else m["rows"]


def idx_name(n):
    return n if isinstance(n, str) else n[0]


def per_fan(idx_of, ok, bad):
    return [(idx_of(i), lambda h, i=i: ok if h["fan"][i] else bad) for i in range(2)]


def per_psu(idx_of, ok, bad):
    return [(idx_of(i), lambda h, i=i: ok if h["psu"][i] else bad) for i in range(2)]


def at_board(key):
    return [((E_BOARD,), lambda h: h[key])]


ENT_LOOKUP = ("entPhysicalName", ENT_NAME)
BGP = "1.3.6.1.2.1.15"
BGP_PEER = BGP + ".3.1"
BGP_IDX = (("bgpPeerRemoteAddr", "InetAddressIPv4"),)
BGP_LOOKUPS = [{"labels": ["bgpPeerRemoteAddr"], "labelname": "bgpPeerLocalAddr", "oid": BGP_PEER + ".5",
                "type": "InetAddressIPv4"}]
IF_IDX = ("ifIndex",)
IF_LOOKUPS = [{"labels": ["ifIndex"], "labelname": n, "oid": o, "type": "DisplayString"}
              for n, o in (("ifAlias", IFX + ".18"), ("ifDescr", IF + ".2"), ("ifName", IFX + ".1"))]


def bgp_rows(d, field):
    """Rows for one bgpPeerTable column; values are read from h["bgp"] at render time."""
    def get(h, remote):
        p = h["bgp"][remote]
        return {"local": p["local"], "state": 6 if p["up"] else 3, "admin": 2, "remote_as": p["remote_as"],
                "trans": p["trans"] % 2 ** 32, "time": p["time"]}[field]
    return [(tuple(int(x) for x in r.split(".")), lambda h, r=r: get(h, r)) for r in d.get("bgp_remotes", [])]


def optic_rows(d, field):
    """Rows indexed by ifIndex for every interface that has an optic (a cabled link)."""
    return [((itf["ifindex"],), lambda h, i=itf["ifindex"]: h["dom"][i][field]) for itf in d["ifs"] if itf["link"]]


# (severity, relation, dBm) per threshold row: severity 10=minor 20=major; relation 2=lessOrEqual 4=greaterOrEqual
CISCO_DOM_THRESHOLDS = {
    "rx": [(20, 4, 2.0), (10, 4, 1.0), (10, 2, -10.0), (20, 2, -12.0)],
    "tx": [(20, 4, 1.7), (10, 4, 0.7), (10, 2, -7.3), (20, 2, -8.2)],
}
# H3C thresholds are in tenths of a microwatt: -13.5 dBm = 44.7 uW, -15 dBm = 31.6 uW
H3C_RX_LO_WARN, H3C_RX_LO_ALARM = 447, 316


def cisco_sensor_rows(d, field):
    """CISCO-ENTITY-SENSOR-MIB rows: an rx and a tx power sensor per optic (entPhysicalIndex 1000+10*ifIndex+k)."""
    rows = []
    for itf in d["ifs"]:
        if not itf["link"]:
            continue
        for k, key in ((1, "rx"), (2, "tx")):
            e = 1000 + 10 * itf["ifindex"] + k
            if field == "value":
                rows.append(((e,), lambda h, i=itf["ifindex"], key=key: int(round(h["dom"][i][key] * 10))))
            elif field in ("threshold", "severity", "relation"):
                for n, (sev, rel, dbm) in enumerate(CISCO_DOM_THRESHOLDS[key], 1):
                    v = {"threshold": int(round(dbm * 10)), "severity": sev, "relation": rel}[field]
                    rows.append(((e, n), lambda h, v=v: v))
            else:
                rows.append(((e,), lambda h, v={"type": 14, "scale": 9, "precision": 1, "status": 1}[field]: v))
    return rows
CPU = lambda h: h["cpu"]
MEM = lambda h: h["mem"]
TEMP = lambda h: h["temp"]
SESS = lambda h: h["sess"]


# --------------------------------------------------------------------------
# Generic modules (also the fallback path for unknown vendors)
# --------------------------------------------------------------------------
GENERIC = {
    "hrDevice": [
        M("hrProcessorLoad", HR_CPU, [((E_BOARD,), CPU)], idx=("hrDeviceIndex",),
          help="Average CPU load over the last minute, percent (HOST-RESOURCES-MIB)"),
    ],
    "hrStorage": [
        M("hrStorageDescr", HR_STORAGE + ".3", [((1,), lambda h: "RAM" if h["vendor"] == "arista" else "Physical memory")],
          tag=STR, metric=False),
        M("hrStorageAllocationUnits", HR_STORAGE + ".4", [((1,), lambda h: 1024)], tag=INT,
          idx=("hrStorageIndex",), lookup=("hrStorageDescr", HR_STORAGE + ".3"),
          help="Bytes per allocation unit"),
        M("hrStorageSize", HR_STORAGE + ".5", [((1,), lambda h: h["mem_total"] // 1024)], tag=INT,
          idx=("hrStorageIndex",), lookup=("hrStorageDescr", HR_STORAGE + ".3"),
          help="Storage size in allocation units"),
        M("hrStorageUsed", HR_STORAGE + ".6", [((1,), lambda h: h["mem_total"] * h["mem"] // 100 // 1024)],
          tag=INT, idx=("hrStorageIndex",), lookup=("hrStorageDescr", HR_STORAGE + ".3"),
          help="Storage used in allocation units"),
    ],
    "entity_sensor": [
        # celsius(8) sensor on E_TEMP, rpm(10) sensors on the fans
        M("entPhySensorType", ENT_SENSOR + ".1",
          [((E_TEMP,), lambda h: 8)] + [((e,), lambda h: 10) for e in E_FANS], tag=INT,
          idx=("entPhysicalIndex",), lookup=ENT_LOOKUP,
          help="Sensor type: 8=celsius 10=rpm 3=voltsAC 6=amperes 7=watts"),
        M("entPhySensorScale", ENT_SENSOR + ".2",
          [((e,), lambda h: 9) for e in (E_TEMP,) + E_FANS], tag=INT,
          idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Scale exponent, 9=units"),
        M("entPhySensorPrecision", ENT_SENSOR + ".3",
          [((e,), lambda h: 0) for e in (E_TEMP,) + E_FANS], tag=INT,
          idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Decimal places in value"),
        M("entPhySensorValue", ENT_SENSOR + ".4",
          [((E_TEMP,), TEMP)] + [((e,), lambda h, i=i: 5200 + 40 * i if h["fan"][i] else 0)
                                 for i, e in enumerate(E_FANS)], tag=INT,
          idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Sensor reading"),
        M("entPhySensorOperStatus", ENT_SENSOR + ".5",
          [((E_TEMP,), lambda h: 1)] + [((e,), lambda h, i=i: 1 if h["fan"][i] else 3)
                                        for i, e in enumerate(E_FANS)], tag=INT,
          idx=("entPhysicalIndex",), lookup=ENT_LOOKUP,
          help="1=ok 2=unavailable 3=nonoperational"),
    ],
    # BGP4-MIB (RFC 4273): one row per peer, indexed by the peer's IPv4 address.
    "bgp": [
        M("bgpLocalAs", BGP + ".2", [((), lambda h: h["bgp_as"])], tag=INT, help="Local autonomous system number"),
        M("bgpPeerLocalAddr", BGP_PEER + ".5", lambda d: bgp_rows(d, "local"), tag=IPA, metric=False),
        M("bgpPeerState", BGP_PEER + ".2", lambda d: bgp_rows(d, "state"), tag=INT, idx=BGP_IDX,
          lookups=BGP_LOOKUPS, help="1=idle 2=connect 3=active 4=opensent 5=openconfirm 6=established"),
        M("bgpPeerAdminStatus", BGP_PEER + ".3", lambda d: bgp_rows(d, "admin"), tag=INT, idx=BGP_IDX,
          lookups=BGP_LOOKUPS, help="1=stop 2=start"),
        M("bgpPeerRemoteAs", BGP_PEER + ".9", lambda d: bgp_rows(d, "remote_as"), tag=INT, idx=BGP_IDX,
          lookups=BGP_LOOKUPS, help="Peer autonomous system number"),
        M("bgpPeerFsmEstablishedTransitions", BGP_PEER + ".15", lambda d: bgp_rows(d, "trans"), tag=C32,
          typ="counter", idx=BGP_IDX, lookups=BGP_LOOKUPS,
          help="Times the session went into established (counts flaps)"),
        M("bgpPeerFsmEstablishedTime", BGP_PEER + ".16", lambda d: bgp_rows(d, "time"), tag=G32,
          idx=BGP_IDX, lookups=BGP_LOOKUPS,
          help="Seconds in established, or since the session last left established"),
    ],
}

# --------------------------------------------------------------------------
# Vendor private modules.  OID provenance and confidence: see lab/README.md.
# --------------------------------------------------------------------------
HW = "1.3.6.1.4.1.2011.5.25.31.1.1"
H3C = "1.3.6.1.4.1.25506"
CS = "1.3.6.1.4.1.9.9"
CS_SENSOR = CS + ".91.1.1.1.1"  # entSensorValueEntry
CS_THRESH = CS + ".91.1.2.1.1"  # entSensorThresholdEntry
CS_THRESH_IDX = ("entPhysicalIndex", "entSensorThresholdIndex")
CS_THRESH_LOOKUPS = [{"labels": ["entPhysicalIndex"], "labelname": "entPhysicalName", "oid": ENT_NAME,
                      "type": "DisplayString"}]
JNX = "1.3.6.1.4.1.2636.3.1.13.1"
FGT = "1.3.6.1.4.1.12356.101"
CP = "1.3.6.1.4.1.2620.1.6.7"

HUAWEI = [
    M("hwEntityCpuUsage", HW + ".1.1.5", at_board("cpu"), idx=("entPhysicalIndex",),
      lookup=ENT_LOOKUP, help="CPU usage percent (HUAWEI-ENTITY-EXTENT-MIB)"),
    M("hwEntityMemUsage", HW + ".1.1.7", at_board("mem"), idx=("entPhysicalIndex",),
      lookup=ENT_LOOKUP, help="Memory usage percent"),
    M("hwEntityTemperature", HW + ".1.1.11", at_board("temp"), idx=("entPhysicalIndex",),
      lookup=ENT_LOOKUP, help="Temperature, celsius"),
    M("hwEntityCpuUsageThreshold", HW + ".1.1.6", [((E_BOARD,), lambda h: 80)], idx=("entPhysicalIndex",),
      lookup=ENT_LOOKUP, help="CPU usage alarm threshold percent"),
    M("hwEntityMemUsageThreshold", HW + ".1.1.8", [((E_BOARD,), lambda h: 85)], idx=("entPhysicalIndex",),
      lookup=ENT_LOOKUP, help="Memory usage alarm threshold percent"),
    M("hwEntityTemperatureThreshold", HW + ".1.1.12", [((E_BOARD,), lambda h: 70)], idx=("entPhysicalIndex",),
      lookup=ENT_LOOKUP, help="Temperature alarm threshold, celsius"),
    M("hwEntityFanSpeed", HW + ".10.1.5", per_fan(lambda i: (1, i + 1), 45, 0), tag=INT,
      idx=("hwEntityFanSlot", "hwEntityFanSn"), help="Fan speed, percent of max"),
    M("hwEntityFanState", HW + ".10.1.7", per_fan(lambda i: (1, i + 1), 1, 2), tag=INT,
      idx=("hwEntityFanSlot", "hwEntityFanSn"), help="Fan state: 1=normal 2=abnormal"),
    M("hwEntityPwrState", HW + ".18.1.6", per_psu(lambda i: (1, i + 1), 1, 2), tag=INT,
      idx=("hwEntityPwrSlot", "hwEntityPwrSn"),
      help="Power supply state: 1=supply 2=notSupply 3=sleep 4=unknown"),
]

# Huawei USG extras (scraped together with HUAWEI)
HUAWEI_USG = [
    M("hwSecStatMonTotalSess", "1.3.6.1.4.1.2011.5.25.11.1.2.1.4", [((), SESS)], tag=C64,
      help="Current total sessions (HUAWEI-SECSTAT-MIB)"),
    M("hwSecStatMonTcpSess", "1.3.6.1.4.1.2011.5.25.11.1.2.1.6", [((), lambda h: h["sess"] * 7 // 10)], tag=C64,
      help="Current TCP sessions"),
    M("hwSecStatMonUdpSess", "1.3.6.1.4.1.2011.5.25.11.1.2.1.7", [((), lambda h: h["sess"] * 28 // 100)], tag=C64,
      help="Current UDP sessions"),
    # No public HRP MIB; HUAWEI-VGMP-MIB group state is the pollable stand-in.
    M("hwVgmpGroupCfgState", "1.3.6.1.4.1.2011.5.25.122.2.1.1.10",
      [((1,), lambda h: 3 if h["ha_active"] else 4)], tag=INT, idx=("hwVgmpGroupCfgID",),
      help="VGMP (HRP) group state: 1=nouse 2=init 3=master 4=slave 5=master2slave 6=slave2master"),
]

H3C_DOM = H3C + ".2.70.1.1.1"  # hh3cTransceiverInfoEntry
H3C_IDX = ("hh3cEntityExtPhysicalIndex",)  # HH3C-ENTITY-EXT-MIB INDEX; values equal entPhysicalIndex
H3C_SW = [
    M("hh3cEntityExtCpuUsage", H3C + ".2.6.1.1.1.1.6", at_board("cpu"), idx=H3C_IDX,
      lookup=ENT_LOOKUP, help="CPU usage percent (HH3C-ENTITY-EXT-MIB)"),
    M("hh3cEntityExtMemUsage", H3C + ".2.6.1.1.1.1.8", at_board("mem"), idx=H3C_IDX,
      lookup=ENT_LOOKUP, help="Memory usage percent"),
    M("hh3cEntityExtTemperature", H3C + ".2.6.1.1.1.1.12", at_board("temp"), idx=H3C_IDX,
      lookup=ENT_LOOKUP, help="Temperature, celsius"),
    M("hh3cEntityExtCpuUsageThreshold", H3C + ".2.6.1.1.1.1.7", [((E_BOARD,), lambda h: 80)],
      idx=H3C_IDX, lookup=ENT_LOOKUP, help="CPU usage alarm threshold percent"),
    M("hh3cEntityExtMemUsageThreshold", H3C + ".2.6.1.1.1.1.9", [((E_BOARD,), lambda h: 85)],
      idx=H3C_IDX, lookup=ENT_LOOKUP, help="Memory usage alarm threshold percent"),
    M("hh3cEntityExtTemperatureThreshold", H3C + ".2.6.1.1.1.1.13", [((E_BOARD,), lambda h: 75)],
      idx=H3C_IDX, lookup=ENT_LOOKUP, help="Temperature alarm threshold, celsius"),
    M("hh3cEntityExtErrorStatus", H3C + ".2.6.1.1.1.1.19", [((E_BOARD,), lambda h: 2)], tag=INT,
      idx=H3C_IDX, lookup=ENT_LOOKUP, help="Entity error status: 2=normal (see README)"),
    M("hh3cDevMFanStatus", H3C + ".8.35.9.1.1.1.2", per_fan(lambda i: (i + 1,), 1, 2), tag=INT,
      idx=("hh3cDevMFanNum",), help="Fan status: 1=active 2=deactive 3=not-install 4=unsupport"),
    M("hh3cDevMPowerStatus", H3C + ".8.35.9.1.2.1.2", per_psu(lambda i: (i + 1,), 1, 2), tag=INT,
      idx=("hh3cDevMPowerNum",), help="Power status: 1=active 2=deactive 3=not-install 4=unsupport"),
    # HH3C-TRANSCEIVER-INFO-MIB (hh3cTransceiverInfoTable, INDEX ifIndex)
    M("hh3cTransceiverCurRXPower", H3C_DOM + ".12", lambda d: optic_rows(d, "rx_h3c"), tag=INT, idx=IF_IDX,
      lookups=IF_LOOKUPS, help="Received optical power, hundredths of dBm"),
    M("hh3cTransceiverCurTXPower", H3C_DOM + ".9", lambda d: optic_rows(d, "tx_h3c"), tag=INT, idx=IF_IDX,
      lookups=IF_LOOKUPS, help="Transmitted optical power, hundredths of dBm"),
    M("hh3cTransceiverRcvPwrLoWarn", H3C_DOM + ".37", lambda d: optic_rows(d, "rx_lo_warn"), tag=INT, idx=IF_IDX,
      lookups=IF_LOOKUPS, help="Receive power low warning threshold, tenths of microwatts"),
    M("hh3cTransceiverRcvPwrLoAlarm", H3C_DOM + ".35", lambda d: optic_rows(d, "rx_lo_alarm"), tag=INT, idx=IF_IDX,
      lookups=IF_LOOKUPS, help="Receive power low alarm threshold, tenths of microwatts"),
]

# H3C SecPath firewall extras (scraped together with H3C_SW)
H3C_FW = [
    M("hh3cSessionStatCount", H3C + ".2.149.1.1.1.4", [((1, 0, 0), SESS)], tag=G32,
      idx=("hh3cSessionStatChassis", "hh3cSessionStatSlot", "hh3cSessionStatCPUID"),
      help="Current sessions per chassis/slot/CPU (HH3C-SESSION-MIB)"),
]

RJ = "1.3.6.1.4.1.4881.1.1.10.2"
RUIJIE = [
    M("ruijieCPUUtilization5Min", RJ + ".36.1.2.1.5", [((1,), CPU)], idx=("ruijieNodeCPUTotalIndex",),
      help="CPU utilization percent, 5 minutes (RUIJIE-PROCESS-MIB)"),
    M("ruijieMemoryPoolCurrentUtilization", RJ + ".35.1.1.1.3", [((1,), MEM)], idx=("ruijieMemoryPoolIndex",),
      help="Memory pool utilization percent (RUIJIE-MEMORY-MIB)"),
    M("ruijieSystemTemperatureCurrent", RJ + ".1.1.44.1.5", [((1, 0, 1), TEMP)],
      idx=("ruijieSystemMultipleTemperatureDeviceIndex", "ruijieSystemMultipleTemperatureSlotIndex",
           "ruijieSystemMultipleTemperatureIndex"),
      help="Temperature, celsius (RUIJIE-SYSTEM-MIB ruijieSystemMultipleTemperatureCurrent)"),
    M("ruijieSystemFanStatus", RJ + ".1.1.43.1.4", per_fan(lambda i: (1, 1, i + 1), 4, 5), tag=INT,
      idx=("ruijieSystemFanStatusDeviceIndex", "ruijieSystemFanStatusFanIndex", "ruijieSystemFanStatusIndex"),
      help="1=noexist 2=existnopower 3=existreadypower 4=normal 5=powerbutabnormal 6=unknown"),
    M("ruijieSystemPowerStatus", RJ + ".1.1.41.1.3", per_psu(lambda i: (1, i + 1), 4, 5), tag=INT,
      idx=("ruijieSystemElectricalInformationDeviceIndex", "ruijieSystemElectricalInformationIndex"),
      help="1=noexist 2=existnopower 3=existreadypower 4=normal 5=powerbutabnormal 6=unknow (ruijieSystemElectricalInformationStatus)"),
]

# Sangfor AF: community-sourced OIDs (no public vendor MIB); temperature/fan/power/HA unknown,
# so the device also carries ENTITY-SENSOR / HOST-RESOURCES.
SANGFOR = [
    M("sfSysCpuUsage", "1.3.6.1.4.1.35047.1.3", [((), CPU)], help="CPU usage percent (Sangfor AF, unverified)"),
    M("sfSysMemUsage", "1.3.6.1.4.1.35047.1.13.5", [((), MEM)], help="Memory usage percent (unverified)"),
    M("sfSessionCount", "1.3.6.1.4.1.35047.1.27.1", [((), SESS)], help="Current sessions (unverified)"),
    M("sfSessionMax", "1.3.6.1.4.1.35047.1.27.2", [((), lambda h: h["sess_max"])],
      help="Session capacity (unverified)"),
]

ZTE_MEM = 1_073_741_824  # zxr10SystemMem* are 32-bit INTEGER bytes, keep < 2^31
ZTE = [
    M("zxr10SystemCpuUtility5m", "1.3.6.1.4.1.3902.3.3.1.1.12", [((1,), CPU)], idx=("zxr10SystemUnitIndex",),
      help="CPU utilization percent, 5 minutes (ZXR10-MIB)"),
    M("zxr10SystemMemSize", "1.3.6.1.4.1.3902.3.3.1.1.3", [((1,), lambda h: ZTE_MEM)], tag=INT,
      idx=("zxr10SystemUnitIndex",), help="Physical memory size, bytes (ZXR10-MIB)"),
    M("zxr10SystemMemUsed", "1.3.6.1.4.1.3902.3.3.1.1.4", [((1,), lambda h: ZTE_MEM * h["mem"] // 100)], tag=INT,
      idx=("zxr10SystemUnitIndex",), help="Memory used, bytes (ZXR10-MIB: 'described by Octets')"),
    M("zxr10SystemTemperature", "1.3.6.1.4.1.3902.3.2.3.1.10", [((1, 1, 1), TEMP)],
      idx=("zxr10RackNo", "zxr10ShelfNo", "zxr10PosInRack"),
      help="Slot temperature, celsius (ZXR10-MIB zxr10SlotTemperature)"),
]

MAIPU = [
    M("mpCpuUsage5Min", "1.3.6.1.4.1.5651.3.20.1.1.3.5.1.10", [((1,), CPU)], idx=("cpuUtilCpuId",),
      help="CPU utilization percent (MPIOS-MIB cpuUtilCurrentUtil; switch support unverified)"),
    M("mpMemUsage", "1.3.6.1.4.1.5651.3.20.1.1.1.9", [((), MEM)],
      help="Memory allocated percent (MPIOS-MIB allocBytesPercent)"),
    M("mpTemperature", "1.3.6.1.4.1.5651.3.20.1.1.4.1", [((), TEMP)],
      help="CPU temperature, celsius (MPIOS-MIB)"),
]

HS = "1.3.6.1.4.1.28557.2"
HILLSTONE = [
    M("hillstoneSysCpuUtil", HS + ".2.1.3", [((), CPU)], help="CPU utilization percent (HILLSTONE-SYSTEM-MIB)"),
    M("hillstoneSysMemTotal", HS + ".2.1.4", [((), lambda h: h["mem_total"] // 1024)],
      help="Memory total, KB"),
    M("hillstoneSysMemUsed", HS + ".2.1.5", [((), lambda h: h["mem_total"] * h["mem"] // 100 // 1024)],
      help="Memory in use, KB"),
    M("hillstoneSysSessionMax", HS + ".2.1.6", [((), lambda h: h["sess_max"])], help="Session capacity"),
    M("hillstoneSysSessionCount", HS + ".2.1.7", [((), SESS)], help="Current sessions"),
    M("hillstoneSysHAStatus", HS + ".2.1.8", [((), lambda h: 0)], tag=INT,
      help="HA: 0=none 1=init 2=hello 3=backup 4=master 5=slave 6=AA-mode"),
    M("hillstoneSysTemperature", HS + ".28.1.2.1.3", [((1,), TEMP)], idx=("hillstoneTemperatureIndex",),
      help="Temperature, celsius"),
    M("hillstoneFanStatus", HS + ".26.1.2.1.5", per_fan(lambda i: (i + 1,), 0, 3), tag=INT,
      idx=("hillstoneFanIndex",), help="0=fine 1=absent 2=warning 3=fail 4=fail-or-nopower"),
    M("hillstonePowerStatus", HS + ".27.1.2.1.3", per_psu(lambda i: (i + 1,), 0, 3), tag=INT,
      idx=("hillstonePowerIndex",), help="0=fine 1=absent 2=warning 3=fail 4=fail-or-nopower 5=unsupport"),
]

CISCO_POOL = 1_600_000_000  # processor pool bytes; ciscoMemoryPool* are Gauge32, must stay < 2^32
CISCO_POOL_LOOKUP = ("ciscoMemoryPoolName", CS + ".48.1.1.1.2")
CISCO_CPU_MEM = [
    M("cpmCPUTotal5secRev", CS + ".109.1.1.1.1.6", [((1,), CPU)], idx=("cpmCPUTotalIndex",),
      help="CPU busy percent, 5 seconds"),
    M("cpmCPUTotal1minRev", CS + ".109.1.1.1.1.7", [((1,), CPU)], idx=("cpmCPUTotalIndex",),
      help="CPU busy percent, 1 minute (CISCO-PROCESS-MIB)"),
    M("cpmCPUTotal5minRev", CS + ".109.1.1.1.1.8", [((1,), CPU)], idx=("cpmCPUTotalIndex",),
      help="CPU busy percent, 5 minutes"),
    M("cpmCPUMemoryUsed", CS + ".109.1.1.1.1.12", [((1,), lambda h: h["mem_total"] * h["mem"] // 100 // 1024)],
      idx=("cpmCPUTotalIndex",), help="Memory used by this CPU, KB"),
    M("cpmCPUMemoryFree", CS + ".109.1.1.1.1.13",
      [((1,), lambda h: h["mem_total"] * (100 - h["mem"]) // 100 // 1024)],
      idx=("cpmCPUTotalIndex",), help="Memory free for this CPU, KB"),
    M("ciscoMemoryPoolName", CS + ".48.1.1.1.2", [((1,), lambda h: "Processor")], tag=STR, metric=False),
    M("ciscoMemoryPoolUsed", CS + ".48.1.1.1.5",
      [((1,), lambda h: CISCO_POOL * h["mem"] // 100)], idx=("ciscoMemoryPoolType",), lookup=CISCO_POOL_LOOKUP,
      help="Processor pool (type 1) bytes used (CISCO-MEMORY-POOL-MIB)"),
    M("ciscoMemoryPoolFree", CS + ".48.1.1.1.6",
      [((1,), lambda h: CISCO_POOL * (100 - h["mem"]) // 100)], idx=("ciscoMemoryPoolType",), lookup=CISCO_POOL_LOOKUP,
      help="Processor pool (type 1) bytes free"),
]

CISCO_SW = CISCO_CPU_MEM + [
    M("ciscoEnvMonTemperatureStatusDescr", CS + ".13.1.3.1.2", [((1,), lambda h: "Inlet Temp Sensor")],
      tag=STR, metric=False),
    M("ciscoEnvMonTemperatureStatusValue", CS + ".13.1.3.1.3", [((1,), TEMP)],
      idx=("ciscoEnvMonTemperatureStatusIndex",),
      lookup=("ciscoEnvMonTemperatureStatusDescr", CS + ".13.1.3.1.2"),
      help="Temperature, celsius (CISCO-ENVMON-MIB)"),
    M("ciscoEnvMonTemperatureThreshold", CS + ".13.1.3.1.4", [((1,), lambda h: 56)],
      idx=("ciscoEnvMonTemperatureStatusIndex",),
      lookup=("ciscoEnvMonTemperatureStatusDescr", CS + ".13.1.3.1.2"), help="Shutdown threshold, celsius"),
    M("ciscoEnvMonTemperatureState", CS + ".13.1.3.1.6", [((1,), lambda h: 1 if h["temp"] < 56 else 3)],
      tag=INT, idx=("ciscoEnvMonTemperatureStatusIndex",),
      lookup=("ciscoEnvMonTemperatureStatusDescr", CS + ".13.1.3.1.2"),
      help="1=normal 2=warning 3=critical 4=shutdown 5=notPresent 6=notFunctioning"),
    M("ciscoEnvMonFanStatusDescr", CS + ".13.1.4.1.2",
      [((i + 1,), lambda h, i=i: f"Switch 1 - FAN {i + 1}") for i in range(2)], tag=STR, metric=False),
    M("ciscoEnvMonFanState", CS + ".13.1.4.1.3", per_fan(lambda i: (i + 1,), 1, 6), tag=INT,
      idx=("ciscoEnvMonFanStatusIndex",), lookup=("ciscoEnvMonFanStatusDescr", CS + ".13.1.4.1.2"),
      help="1=normal 2=warning 3=critical 4=shutdown 5=notPresent 6=notFunctioning"),
    M("ciscoEnvMonSupplyStatusDescr", CS + ".13.1.5.1.2",
      [((i + 1,), lambda h, i=i: f"Switch 1 - Power Supply {'AB'[i]}") for i in range(2)],
      tag=STR, metric=False),
    M("ciscoEnvMonSupplyState", CS + ".13.1.5.1.3", per_psu(lambda i: (i + 1,), 1, 6), tag=INT,
      idx=("ciscoEnvMonSupplyStatusIndex",), lookup=("ciscoEnvMonSupplyStatusDescr", CS + ".13.1.5.1.2"),
      help="1=normal 2=warning 3=critical 4=shutdown 5=notPresent 6=notFunctioning"),
    # CISCO-ENTITY-SENSOR-MIB: transceiver power sensors (entSensorType 14 = dBm, scale 9 = units)
    M("entSensorType", CS_SENSOR + ".1", lambda d: cisco_sensor_rows(d, "type"), tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Sensor data type: 8=celsius 14=dBm"),
    M("entSensorScale", CS_SENSOR + ".2", lambda d: cisco_sensor_rows(d, "scale"), tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Scale exponent, 9=units"),
    M("entSensorPrecision", CS_SENSOR + ".3", lambda d: cisco_sensor_rows(d, "precision"), tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Decimal places in entSensorValue"),
    M("entSensorValue", CS_SENSOR + ".4", lambda d: cisco_sensor_rows(d, "value"), tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Sensor reading (apply scale and precision)"),
    M("entSensorStatus", CS_SENSOR + ".5", lambda d: cisco_sensor_rows(d, "status"), tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="1=ok 2=unavailable 3=nonoperational"),
    M("entSensorThresholdSeverity", CS_THRESH + ".2", lambda d: cisco_sensor_rows(d, "severity"), tag=INT,
      idx=CS_THRESH_IDX, lookups=CS_THRESH_LOOKUPS, help="1=other 10=minor 20=major 30=critical"),
    M("entSensorThresholdRelation", CS_THRESH + ".3", lambda d: cisco_sensor_rows(d, "relation"), tag=INT,
      idx=CS_THRESH_IDX, lookups=CS_THRESH_LOOKUPS,
      help="1=lessThan 2=lessOrEqual 3=greaterThan 4=greaterOrEqual 5=equalTo 6=notEqualTo"),
    M("entSensorThresholdValue", CS_THRESH + ".4", lambda d: cisco_sensor_rows(d, "threshold"), tag=INT,
      idx=CS_THRESH_IDX, lookups=CS_THRESH_LOOKUPS, help="Threshold, same encoding as entSensorValue"),
]

CISCO_ASA = CISCO_CPU_MEM + [
    M("entSensorType", CS + ".91.1.1.1.1.1",
      [((E_TEMP,), lambda h: 8)] + [((e,), lambda h: 10) for e in E_FANS], tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP,
      help="CISCO-ENTITY-SENSOR-MIB type: 8=celsius 10=rpm"),
    M("entSensorValue", CS + ".91.1.1.1.1.4",
      [((E_TEMP,), TEMP)] + [((e,), lambda h, i=i: 7800 if h["fan"][i] else 0)
                             for i, e in enumerate(E_FANS)], tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="Sensor reading (celsius / rpm)"),
    M("entSensorStatus", CS + ".91.1.1.1.1.5",
      [((E_TEMP,), lambda h: 1)] + [((e,), lambda h, i=i: 1 if h["fan"][i] else 3)
                                    for i, e in enumerate(E_FANS)], tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP, help="1=ok 2=unavailable 3=nonoperational"),
    M("cefcFRUPowerOperStatus", CS + ".117.1.1.2.1.2",
      [((e,), lambda h, i=i: 2 if h["psu"][i] else 8) for i, e in enumerate(E_PSUS)], tag=INT,
      idx=("entPhysicalIndex",), lookup=ENT_LOOKUP,
      help="CISCO-ENTITY-FRU-CONTROL-MIB: 2=on 8=failed (see README for full enum)"),
    M("cfwConnectionStatValue", CS + ".147.1.2.2.2.1.5",
      [((40, 6), SESS), ((40, 7), lambda h: h["sess_max"])], tag=G32,
      idx=("cfwConnectionStatService", "cfwConnectionStatType"),
      help="Connections; service 40=protoIp, type 6=currentInUse 7=high"),
    M("cfwHardwareStatusValue", CS + ".147.1.2.1.1.1.3",
      [((6,), lambda h: 9 if h["ha_primary_active"] else 10),
       ((7,), lambda h: 3 if h["ha_secondary_down"] else 10 if h["ha_primary_active"] else 9)], tag=INT,
      idx=("cfwHardwareType",),
      help="Failover unit state; type 6=primaryUnit 7=secondaryUnit; 9=active 10=standby"),
]

# jnxOperatingTable rows: (contents, L1, L2, L3) -> description
JNX_ROWS = {
    (2, 1, 0, 0): "PEM 0", (2, 2, 0, 0): "PEM 1",
    (4, 1, 1, 0): "Fan Tray 0 Fan 0", (4, 1, 2, 0): "Fan Tray 0 Fan 1",
    (7, 1, 0, 0): "FPC: MPC @ 0/*/*", (9, 1, 0, 0): "Routing Engine 0",
}


def _jnx_state(h, k):
    if k[0] == 2:
        return 2 if h["psu"][k[1] - 1] else 6
    if k[0] == 4:
        return 2 if h["fan"][k[2] - 1] else 6
    return 2


JNX_IDX = ("jnxOperatingContentsIndex", "jnxOperatingL1Index", "jnxOperatingL2Index", "jnxOperatingL3Index")
JNX_LOOKUP = ("jnxOperatingDescr", JNX + ".5")
JUNIPER = [
    M("jnxOperatingDescr", JNX + ".5", [(k, lambda h, v=v: v) for k, v in JNX_ROWS.items()],
      tag=STR, metric=False),
    M("jnxOperatingState", JNX + ".6", [(k, lambda h, k=k: _jnx_state(h, k)) for k in JNX_ROWS],
      tag=INT, idx=JNX_IDX, lookup=JNX_LOOKUP,
      help="1=unknown 2=running 3=ready 4=reset 5=runningAtFullSpeed 6=down 7=standby"),
    M("jnxOperatingTemp", JNX + ".7",
      [((7, 1, 0, 0), TEMP), ((9, 1, 0, 0), lambda h: h["temp"] - 6)], idx=JNX_IDX,
      lookup=JNX_LOOKUP, help="Temperature, celsius"),
    M("jnxOperatingCPU", JNX + ".8", [((7, 1, 0, 0), lambda h: max(1, h["cpu"] - 7)), ((9, 1, 0, 0), CPU)],
      idx=JNX_IDX, lookup=JNX_LOOKUP, help="CPU utilization percent"),
    M("jnxOperatingBuffer", JNX + ".11", [((7, 1, 0, 0), MEM), ((9, 1, 0, 0), MEM)],
      idx=JNX_IDX, lookup=JNX_LOOKUP, help="Memory (buffer) utilization percent"),
    M("jnxRedundancySwitchoverCount", "1.3.6.1.4.1.2636.3.1.14.1.8", [((9, 1, 0, 0), lambda h: 0)],
      tag=C32, typ="counter",
      idx=("jnxRedundancyContentsIndex", "jnxRedundancyL1Index", "jnxRedundancyL2Index", "jnxRedundancyL3Index"),
      help="Routing Engine mastership switchovers (JUNIPER-MIB jnxRedundancyTable)"),
]

# SRX extras (scraped together with JUNIPER).  Chassis-cluster RG state / switchover
# count are trap-only in JUNIPER-CHASSIS-CLUSTER-MIB, so nothing to poll for HA.
SPU = "1.3.6.1.4.1.2636.3.39.1.12.1"
JUNIPER_SRX = [
    M("jnxJsSPUMonitoringCPUUsage", SPU + ".1.1.4", [((0,), CPU)], idx=("jnxJsSPUMonitoringIndex",),
      help="SPU CPU percent (JUNIPER-SRX5000-SPU-MONITORING-MIB)"),
    M("jnxJsSPUMonitoringCurrentFlowSession", SPU + ".1.1.6", [((0,), SESS)], idx=("jnxJsSPUMonitoringIndex",),
      help="Current flow sessions per SPU"),
    M("jnxJsSPUMonitoringMaxFlowSession", SPU + ".1.1.7", [((0,), lambda h: h["sess_max"])],
      idx=("jnxJsSPUMonitoringIndex",), help="Max flow sessions per SPU"),
    M("jnxJsSPUMonitoringCurrentTotalSession", SPU + ".2", [((), SESS)], help="Current sessions, all SPUs"),
]

FORTINET = [
    M("fgSysCpuUsage", FGT + ".4.1.3", [((), CPU)], help="CPU usage percent (FORTINET-FORTIGATE-MIB)"),
    M("fgSysMemUsage", FGT + ".4.1.4", [((), MEM)], help="Memory usage percent"),
    M("fgSysSesCount", FGT + ".4.1.8", [((), SESS)], help="Active IPv4 sessions"),
    M("fgSysSesRate1", FGT + ".4.1.11", [((), lambda h: h["sess"] // 300)],
      help="New IPv4 sessions per second, 1-minute average"),
    M("fgHwSensorEntName", FGT + ".4.3.2.1.2",
      [((1,), lambda h: "CPU ON-DIE Temperature"), ((2,), lambda h: "FAN1"), ((3,), lambda h: "FAN2"),
       ((4,), lambda h: "PS1 Status"), ((5,), lambda h: "PS2 Status")], tag=STR, metric=False),
    M("fgHwSensorEntValue", FGT + ".4.3.2.1.3",
      [((1,), lambda h: str(h["temp"])), ((2,), lambda h: "5600" if h["fan"][0] else "0"),
       ((3,), lambda h: "5640" if h["fan"][1] else "0"),
       ((4,), lambda h: "1" if h["psu"][0] else "0"), ((5,), lambda h: "1" if h["psu"][1] else "0")],
      tag=STR, typ="float_string", idx=("fgHwSensorEntIndex",),
      lookup=("fgHwSensorEntName", FGT + ".4.3.2.1.2"), help="Hardware sensor reading"),
    M("fgHwSensorEntAlarmStatus", FGT + ".4.3.2.1.4",
      [((1,), lambda h: int(h["temp"] >= 75)), ((2,), lambda h: int(not h["fan"][0])),
       ((3,), lambda h: int(not h["fan"][1])), ((4,), lambda h: int(not h["psu"][0])),
       ((5,), lambda h: int(not h["psu"][1]))], tag=INT, idx=("fgHwSensorEntIndex",),
      lookup=("fgHwSensorEntName", FGT + ".4.3.2.1.2"), help="0=normal 1=alarm"),
    M("fgHaSystemMode", FGT + ".13.1.1", [((), lambda h: 3)], tag=INT,
      help="HA mode: 1=standalone 2=activeActive 3=activePassive"),
    M("fgHaStatsSyncStatus", FGT + ".13.2.1.1.12", [((1,), lambda h: 1), ((2,), lambda h: 1)], tag=INT,
      idx=("fgHaStatsIndex",), help="HA member config sync: 0=unsynchronized 1=synchronized"),
    M("fgHaStatsCpuUsage", FGT + ".13.2.1.1.3", [((1,), CPU), ((2,), lambda h: max(1, h["cpu"] // 3))],
      idx=("fgHaStatsIndex",), help="HA member CPU usage percent"),
]

PALOALTO = [
    M("panSysHAState", "1.3.6.1.4.1.25461.2.1.2.1.11", [((), lambda h: "disabled")], tag=STR,
      typ="DisplayString", help="HA state string (active/passive/disabled...)"),
    M("panSessionUtilization", "1.3.6.1.4.1.25461.2.1.2.3.1",
      [((), lambda h: h["sess"] * 100 // h["sess_max"])], help="Session table utilization percent"),
    M("panSessionMax", "1.3.6.1.4.1.25461.2.1.2.3.2", [((), lambda h: h["sess_max"])],
      help="Session table capacity"),
    M("panSessionActive", "1.3.6.1.4.1.25461.2.1.2.3.3", [((), SESS)], help="Active sessions"),
]

CHECKPOINT = [
    M("fwNumConn", "1.3.6.1.4.1.2620.1.1.25.3", [((), SESS)], help="Current connections (CHECKPOINT-MIB)"),
    M("fwPeakNumConn", "1.3.6.1.4.1.2620.1.1.25.4", [((), lambda h: h["sess_max"] * 6 // 10)],
      help="Peak connections"),
    M("fwConnTableLimit", "1.3.6.1.4.1.2620.1.1.25.10", [((), lambda h: h["sess_max"])],
      help="Connection table limit"),
    M("procUsage", CP + ".2.4", [((), CPU)], help="Overall CPU usage percent"),
    M("multiProcUsage", CP + ".5.1.5", [((1,), CPU), ((2,), lambda h: max(1, h["cpu"] - 5))],
      idx=("multiProcIndex",), help="Per-core CPU usage percent"),
    M("memTotalReal64", CP + ".4.3", [((), lambda h: h["mem_total"])], tag=C64,
      help="Total real memory, bytes"),
    M("memActiveReal64", CP + ".4.4", [((), lambda h: h["mem_total"] * h["mem"] // 100)], tag=C64,
      help="Active real memory, bytes"),
    M("tempertureSensorName", CP + ".8.1.1.2", [((1,), lambda h: "CPU Temperature")], tag=STR, metric=False),
    M("sensorsTemperatureValue", CP + ".8.1.1.3", [((1,), lambda h: str(h["temp"]))], tag=STR,
      typ="float_string", idx=("tempertureSensorIndex",),
      lookup=("tempertureSensorName", CP + ".8.1.1.2"), help="Temperature, celsius"),
    M("haState", "1.3.6.1.4.1.2620.1.5.6", [((), lambda h: "active")], tag=STR, typ="DisplayString",
      help="ClusterXL HA state string (active/standby)"),
]

VENDOR_MODULES = {
    "huawei": HUAWEI, "huawei_usg": HUAWEI_USG, "h3c": H3C_SW, "h3c_fw": H3C_FW,
    "cisco": CISCO_SW, "cisco_asa": CISCO_ASA, "ruijie": RUIJIE,
    "juniper": JUNIPER, "juniper_srx": JUNIPER_SRX, "fortigate": FORTINET, "sangfor": SANGFOR,
    "zte": ZTE, "maipu": MAIPU, "paloalto": PALOALTO, "hillstone": HILLSTONE, "checkpoint": CHECKPOINT,
}

# vendor -> enterprise number, private modules, interface naming(kind, n) -> (ifDescr, ifName)
VENDORS = {
    "huawei": dict(ent=2011, name="Huawei",
                   ifn=lambda k, n: (f"100GE1/0/{n}",) * 2 if k == "hs" else (f"10GE1/0/{n}",) * 2),
    "huawei_usg": dict(ent=2011, name="Huawei",
                       ifn=lambda k, n: (f"GigabitEthernet1/0/{n}",) * 2),
    "h3c": dict(ent=25506, name="H3C",
                ifn=lambda k, n: (f"HundredGigE1/0/{n}", f"HGE1/0/{n}") if k == "hs"
                else (f"Ten-GigabitEthernet1/0/{n}", f"XGE1/0/{n}")),
    "cisco": dict(ent=9, name="Cisco",
                  ifn=lambda k, n: (f"TenGigabitEthernet1/1/{n}", f"Te1/1/{n}") if k == "hs"
                  else (f"GigabitEthernet1/0/{n}", f"Gi1/0/{n}")),
    "cisco_asa": dict(ent=9, name="Cisco", ifn=lambda k, n: (f"TenGigabitEthernet0/{n}", f"Te0/{n}")),
    "ruijie": dict(ent=4881, name="Ruijie",
                   ifn=lambda k, n: (f"TenGigabitEthernet 0/{n}",) * 2 if k == "hs"
                   else (f"GigabitEthernet 0/{n}",) * 2),
    "juniper": dict(ent=2636, name="Juniper",
                    ifn=lambda k, n: (f"xe-0/0/{n}",) * 2 if k == "hs" else (f"ge-0/0/{n}",) * 2),
    "fortinet": dict(ent=12356, name="Fortinet", ifn=lambda k, n: (f"port{n}",) * 2),
    "sangfor": dict(ent=35047, name="Sangfor", ifn=lambda k, n: (f"eth{n}",) * 2),
    "zte": dict(ent=3902, name="ZTE",
                ifn=lambda k, n: (f"xgei-1/1/0/{n}",) * 2 if k == "hs" else (f"gei-1/1/0/{n}",) * 2),
    "maipu": dict(ent=5651, name="Maipu",
                  ifn=lambda k, n: (f"tengigabitethernet0/{n}",) * 2 if k == "hs"
                  else (f"gigabitethernet0/{n}",) * 2),
    "arista": dict(ent=30065, name="Arista", ifn=lambda k, n: (f"Ethernet{n}",) * 2),
    "paloalto": dict(ent=25461, name="Palo Alto Networks", ifn=lambda k, n: (f"ethernet1/{n}",) * 2),
    "hillstone": dict(ent=28557, name="Hillstone",
                      ifn=lambda k, n: (f"xethernet2/{n}",) * 2 if k == "hs" else (f"ethernet0/{n}",) * 2),
    "checkpoint": dict(ent=2620, name="Check Point", ifn=lambda k, n: (f"eth{n}",) * 2),
    "netsnmp": dict(ent=8072, name="(unknown)", ifn=lambda k, n: (f"swp{n}",) * 2),
}

# --------------------------------------------------------------------------
# Topology
# --------------------------------------------------------------------------
# name, vendor key, role, model, sysObjectID, sysDescr, snmp_exporter modules (beyond system/if_mib/lldp)
DEVICES = [
    ("wan-01", "juniper", "border", "MX204", "1.3.6.1.4.1.2636.1.1.1.2.150",
     "Juniper Networks, Inc. mx204 internet router, kernel JUNOS 22.4R3-S2.11", ["juniper"]),
    ("core-01", "huawei", "core", "CE12804", "1.3.6.1.4.1.2011.2.239.40",
     "Huawei Versatile Routing Platform Software\r\nVRP (R) software, Version 8.220 (CE12800 V200R022C00SPC500)\r\nCopyright (C) 2012-2023 Huawei Technologies Co., Ltd.\r\nHUAWEI CE12804", ["huawei", "bgp"]),
    ("core-02", "huawei", "core", "CE12804", "1.3.6.1.4.1.2011.2.239.40",
     "Huawei Versatile Routing Platform Software\r\nVRP (R) software, Version 8.220 (CE12800 V200R022C00SPC500)\r\nCopyright (C) 2012-2023 Huawei Technologies Co., Ltd.\r\nHUAWEI CE12804", ["huawei", "bgp"]),
    ("fw-01", "huawei_usg", "firewall", "USG6650E", "1.3.6.1.4.1.2011.2.338.10",
     "Huawei Versatile Routing Platform Software\r\nVRP (R) software, Version 5.170 (USG6650E V600R007C20SPC600)\r\nHUAWEI USG6650E", ["huawei", "huawei_usg"]),
    ("fw-02", "huawei_usg", "firewall", "USG6650E", "1.3.6.1.4.1.2011.2.338.10",
     "Huawei Versatile Routing Platform Software\r\nVRP (R) software, Version 5.170 (USG6650E V600R007C20SPC600)\r\nHUAWEI USG6650E", ["huawei", "huawei_usg"]),
    ("fw-03", "cisco_asa", "firewall", "ASA5525-X", "1.3.6.1.4.1.9.1.1408",
     "Cisco Adaptive Security Appliance Version 9.16(4)", ["cisco_asa"]),
    ("fw-04", "juniper", "firewall", "SRX1500", "1.3.6.1.4.1.2636.1.1.1.2.133",
     "Juniper Networks, Inc. srx1500 internet router, kernel JUNOS 21.4R3-S5.4", ["juniper", "juniper_srx"]),
    ("fw-05", "fortinet", "firewall", "FortiGate-600F", "1.3.6.1.4.1.12356.101.1.6005",
     "FortiGate-600F v7.2.8,build1639,240313 (GA.M)", ["fortigate"]),
    ("fw-06", "sangfor", "firewall", "AF-1000-B1350", "1.3.6.1.4.1.35047.1",
     "Sangfor NGAF AF8.0.85", ["sangfor", "hrDevice", "hrStorage", "entity_sensor"]),
    ("fw-07", "paloalto", "firewall", "PA-3220", "1.3.6.1.4.1.25461.2.3.38",
     "Palo Alto Networks PA-3200 series firewall", ["paloalto", "hrDevice", "hrStorage", "entity_sensor"]),
    ("fw-08", "hillstone", "firewall", "SG-6000-E3960", "1.3.6.1.4.1.28557.1.71",
     "Hillstone Networks StoneOS software Version 5.5R10", ["hillstone"]),
    ("fw-09", "checkpoint", "firewall", "Check Point 6600", "1.3.6.1.4.1.2620.1.6.123.1.61",
     "Linux gw-6600 3.10.0-957.21.3cpx86_64 #1 SMP Gaia R81.20", ["checkpoint"]),
    ("fw-10", "h3c", "firewall", "SecPath F1000-AI-55", "1.3.6.1.4.1.25506.1.2215",
     "H3C Comware Platform Software\r\nComware Software, Version 7.1.064, Release 9628P29\r\nCopyright (c) 2004-2023 New H3C Technologies Co., Ltd. All rights reserved.\r\nH3C SecPath F1000-AI-55", ["h3c", "h3c_fw"]),
    ("agg-01", "h3c", "aggregation", "S10506", "1.3.6.1.4.1.25506.1.1053",
     "H3C Comware Platform Software\r\nComware Software, Version 7.1.070, Release 7625P07\r\nCopyright (c) 2004-2023 New H3C Technologies Co., Ltd. All rights reserved.\r\nH3C S10506", ["h3c", "bgp"]),
    ("agg-02", "h3c", "aggregation", "S10506", "1.3.6.1.4.1.25506.1.1053",
     "H3C Comware Platform Software\r\nComware Software, Version 7.1.070, Release 7625P07\r\nCopyright (c) 2004-2023 New H3C Technologies Co., Ltd. All rights reserved.\r\nH3C S10506", ["h3c", "bgp"]),
    ("agg-03", "h3c", "aggregation", "S6850-56HF", "1.3.6.1.4.1.25506.1.1594",
     "H3C Comware Platform Software\r\nComware Software, Version 7.1.070, Release 6710\r\nCopyright (c) 2004-2023 New H3C Technologies Co., Ltd. All rights reserved.\r\nH3C S6850-56HF", ["h3c", "bgp"]),
    ("agg-04", "h3c", "aggregation", "S6850-56HF", "1.3.6.1.4.1.25506.1.1594",
     "H3C Comware Platform Software\r\nComware Software, Version 7.1.070, Release 6710\r\nCopyright (c) 2004-2023 New H3C Technologies Co., Ltd. All rights reserved.\r\nH3C S6850-56HF", ["h3c", "bgp"]),
    ("agg-05", "ruijie", "aggregation", "RG-S6250-48XS8CQ", "1.3.6.1.4.1.4881.1.1.10.1.240",
     "Ruijie Networks RG-S6250-48XS8CQ, RGOS 11.0(5)B9P59", ["ruijie"]),
    ("agg-06", "arista", "aggregation", "DCS-7050SX3-48YC8", "1.3.6.1.4.1.30065.1.3011.7050.3741.48.8",
     "Arista Networks EOS version 4.30.2F running on an Arista DCS-7050SX3-48YC8",
     ["hrDevice", "hrStorage", "entity_sensor"]),
    ("acc-01", "cisco", "access", "C9300-48P", "1.3.6.1.4.1.9.1.2494",
     "Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4a, RELEASE SOFTWARE (fc3)", ["cisco"]),
    ("acc-02", "cisco", "access", "C9300-48P", "1.3.6.1.4.1.9.1.2494",
     "Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4a, RELEASE SOFTWARE (fc3)", ["cisco"]),
    ("acc-03", "cisco", "access", "C9300-24T", "1.3.6.1.4.1.9.1.2495",
     "Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_IOSXE), Version 17.9.4a, RELEASE SOFTWARE (fc3)", ["cisco"]),
    ("acc-04", "cisco", "access", "C9200L-48P-4X", "1.3.6.1.4.1.9.1.2685",
     "Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_LITE_IOSXE), Version 17.9.4a, RELEASE SOFTWARE (fc3)", ["cisco"]),
    ("acc-05", "cisco", "access", "C9200L-48P-4X", "1.3.6.1.4.1.9.1.2685",
     "Cisco IOS Software [Cupertino], Catalyst L3 Switch Software (CAT9K_LITE_IOSXE), Version 17.9.4a, RELEASE SOFTWARE (fc3)", ["cisco"]),
    ("acc-06", "h3c", "access", "S5130S-52S-EI", "1.3.6.1.4.1.25506.1.1407",
     "H3C Comware Platform Software\r\nComware Software, Version 7.1.070, Release 6126P20\r\nCopyright (c) 2004-2023 New H3C Technologies Co., Ltd. All rights reserved.\r\nH3C S5130S-52S-EI", ["h3c"]),
    ("acc-07", "ruijie", "access", "RG-S2910-48GT4XS-E", "1.3.6.1.4.1.4881.1.1.10.1.209",
     "Ruijie Networks RG-S2910-48GT4XS-E, RGOS 11.4(1)B12P12", ["ruijie"]),
    ("acc-08", "zte", "access", "ZXR10 5960-52TM-HD", "1.3.6.1.4.1.3902.3.100.1065",
     "ZXR10 5960-52TM-HD, ZTE ZXR10 Software Version: V4.00.10.B03", ["zte"]),
    ("acc-09", "maipu", "access", "S4320-28TP-AC", "1.3.6.1.4.1.5651.1.102.290",
     "Maipu Communication Technology Co.,Ltd. MyPower S4320-28TP-AC, Software Version 7.6.2.1", ["maipu"]),
    ("acc-10", "juniper", "access", "EX4300-48T", "1.3.6.1.4.1.2636.1.1.1.2.63",
     "Juniper Networks, Inc. ex4300-48t Ethernet Switch, kernel JUNOS 21.4R3-S4.9", ["juniper"]),
    ("oob-01", "netsnmp", "access", "whitebox", "1.3.6.1.4.1.8072.3.2.10",
     "Linux oob-01 5.10.0-28-amd64 #1 SMP Debian 5.10.209-2 x86_64",
     ["hrDevice", "hrStorage", "entity_sensor"]),
]

# In the inventory CSV but deliberately absent from snmpsim and every scrape config,
# so the monitoring-coverage feature has a gap to find.
INVENTORY_ONLY = [("acc-11", "cisco", "access", "C9200L-48P-4X", "10.10.30.21")]

# (a, b, speed_mbps, base utilisation a->b, base utilisation b->a)
LINKS = [
    ("wan-01", "core-01", 100000, 0.22, 0.31), ("wan-01", "core-02", 100000, 0.18, 0.27),
    ("core-01", "core-02", 100000, 0.12, 0.12),
    ("wan-01", "fw-01", 10000, 0.20, 0.15), ("wan-01", "fw-02", 10000, 0.01, 0.01),
    ("fw-01", "fw-02", 10000, 0.02, 0.02),
    ("fw-01", "core-01", 10000, 0.15, 0.20), ("fw-02", "core-02", 10000, 0.01, 0.01),
    ("fw-03", "core-01", 10000, 0.10, 0.12), ("fw-04", "core-02", 10000, 0.14, 0.11),
    ("fw-05", "core-01", 10000, 0.18, 0.21), ("fw-06", "core-02", 10000, 0.09, 0.08),
    ("fw-07", "core-01", 10000, 0.12, 0.10), ("fw-08", "core-02", 10000, 0.07, 0.09),
    ("fw-09", "core-01", 10000, 0.11, 0.06), ("fw-10", "core-02", 10000, 0.08, 0.10),
] + [
    (agg, core, 100000, 0.20 + 0.03 * i, 0.30 + 0.02 * i)
    for i, agg in enumerate(["agg-01", "agg-02", "agg-03", "agg-04", "agg-05", "agg-06"])
    for core in ("core-01", "core-02")
] + [
    (acc, agg, 10000, 0.12 + 0.02 * (i % 4), 0.25 + 0.03 * (i % 3))
    for i, (acc, agg) in enumerate([
        ("acc-01", "agg-01"), ("acc-02", "agg-01"), ("acc-03", "agg-02"), ("acc-04", "agg-02"),
        ("acc-05", "agg-03"), ("acc-06", "agg-03"), ("acc-07", "agg-05"), ("acc-08", "agg-04"),
        ("acc-09", "agg-04"), ("acc-10", "agg-06"), ("oob-01", "agg-01")])
]

TIER = {"border": 0, "core": 1, "firewall": 2, "aggregation": 2, "access": 3}

# --------------------------------------------------------------------------
# Scenarios: fixed targets so that runs are reproducible
# --------------------------------------------------------------------------
SCENARIOS = {
    "link_down": "agg-01 <-> core-01 上行链路 down（两端 ifOperStatus=2，LLDP 邻居消失）",
    "flap": "acc-03 <-> agg-02 上行链路每分钟 up/down 翻转",
    "errors": "acc-05 上行口(接 agg-03)入方向错包约 1.5%，agg-03 对端出方向丢包约 1.2%",
    "saturation": f"agg-02 <-> core-02 链路利用率从当前值线性增长到 97%（{SAT_HOURS:g} 小时，LAB_SATURATION_HOURS 可调）",
    "cpu_high": "agg-04 CPU 92~97%",
    "temp_high": "core-02 温度 78~84°C",
    "hw_fault": "core-01 电源 2 故障 + acc-01 风扇 2 故障",
    "ha_failover": "fw-01/fw-02 主备切换（fw-02 变为主），fw-03 ASA 主备切换",
    "saturation_fast": f"agg-05 <-> core-01 链路利用率 {SAT_FAST_MINUTES:g} 分钟内涨到约 97%（LAB_SATURATION_FAST_MINUTES 可调；独立链路，可与 saturation 同时开）",
    "ha_unit_down": "fw-03（ASA）备单元 down（cfwHardwareStatusValue{cfwHardwareType=\"7\"}=3）",
    "snmp_dead": "acc-06 SNMP 无响应（ICMP 仍通）",
    "unreachable": f"{UNREACHABLE} 整机不可达：ICMP 与 SNMP 都不通（由 scenario.sh 停掉 lab-{UNREACHABLE} 容器实现）",
    "optic_decay": f"agg-03 上行口(接 core-01)收光功率在 {OPTIC_MINUTES:g} 分钟内从约 -2.4 dBm 衰减到失光："
                   "-7 dBm 起入方向 CRC 错包，-11.5 dBm 起间歇失光（接口与 BGP 会话抖动、流量绕到 agg-03↔core-02），"
                   "-13.5 dBm 越过设备预警下限（约 7 分钟后失光，够收光告警的 for: 5m），-15.5 dBm 失光（LAB_OPTIC_MINUTES 可调）",
}
LINK_DOWN = ("agg-01", "core-01")
FLAP = ("acc-03", "agg-02")
ERRORS = ("acc-05", "agg-03")
SATURATION = ("agg-02", "core-02")
SATURATION_FAST = ("agg-05", "core-01")
OPTIC = ("agg-03", "core-01")            # the decaying optic sits on agg-03 (side a), receive direction
OPTIC_REROUTE = ("agg-03", "core-02")    # where traffic goes while BGP dampens the flapping path
MARGINAL_OPTIC = ("acc-02", "uplink-to-agg-01")  # always a little low (-9.6 dBm) but stable: a red herring
OPTIC_START, OPTIC_ERRORS, OPTIC_FLAP, OPTIC_WARN, OPTIC_LOS = -2.4, -7.0, -11.5, -13.5, -15.5
NO_LIGHT = -40.0
BGP_HOLD_DOWN = 20  # seconds from the link coming back to the session re-establishing
BGP_AS = {"core-01": 65000, "core-02": 65000}  # aggregation switches: 65100 + number


# --------------------------------------------------------------------------
# Model building
# --------------------------------------------------------------------------
def _crc(*parts):
    return zlib.crc32(("|".join(map(str, (SEED,) + parts))).encode())


def _mac(dev, ifindex):
    return "00e0fc" + f"{_crc(dev, ifindex) & 0xffffff:06x}"


def build_topology():
    devs = {}
    for name, vendor, role, model, sysoid, descr, mods in DEVICES:
        devs[name] = dict(name=name, vendor=vendor, role=role, model=model, sysoid=sysoid, descr=descr,
                          modules=["system", "if_mib", "lldp"] + mods, ifs=[], counts={"hs": 0, "ls": 0})

    def add_if(dev, kind, speed, alias, link=None, side=None, util=0.0, admin_up=True):
        d = devs[dev]
        d["counts"][kind] += 1
        n = d["counts"][kind] + (48 if kind == "hs" and d["role"] == "access" else 0)
        descr, name = VENDORS[d["vendor"]]["ifn"](kind, n)
        ifindex = len(d["ifs"]) + 1
        d["ifs"].append(dict(ifindex=ifindex, descr=descr, name=name, alias=alias, speed=speed,
                             link=link, side=side, util=util, admin_up=admin_up))
        return ifindex

    def alias(a, b):
        ta, tb = TIER[devs[a]["role"]], TIER[devs[b]["role"]]
        return ("uplink-to-" if tb < ta else "downlink-to-" if tb > ta else "peer-link-to-") + b

    links = []
    for a, b, speed, uab, uba in LINKS:
        lk = dict(a=a, b=b, speed=speed, util=(uab, uba))
        lk["ia"] = add_if(a, "hs", speed, alias(a, b), lk, 0)
        lk["ib"] = add_if(b, "hs", speed, alias(b, a), lk, 1)
        links.append(lk)
    # edge ports on access switches: one with no description (coverage gap), one admin-down spare
    for d in devs.values():
        if d["role"] != "access":
            continue
        for i, al in enumerate([f"AP-{d['name']}-01", f"PC-{d['name']}-area-A", "", "spare"]):
            add_if(d["name"], "ls", 1000, al, util=0.03 + 0.02 * i, admin_up=(al != "spare"))
    return devs, links


# --------------------------------------------------------------------------
# Simulation
# --------------------------------------------------------------------------
def diurnal(t):
    hour = ((t + TZ_OFFSET) % 86400) / 3600.0
    return 0.35 + 0.65 * max(0.0, math.sin(math.pi * (hour - 7) / 14)) if 7 <= hour <= 21 else 0.35


def noise(amp, *key):
    return random.Random(_crc(*key)).uniform(-amp, amp)


def link_up(lk, sc, t):
    pair = (lk["a"], lk["b"])
    if "link_down" in sc and pair == LINK_DOWN:
        return False
    if "flap" in sc and pair == FLAP:
        return int((t - sc["flap"]) // 60) % 2 == 1
    if "optic_decay" in sc and pair == OPTIC:
        since = t - sc["optic_decay"]
        if since >= optic_secs(OPTIC_LOS):
            return False
        if since >= optic_secs(OPTIC_FLAP):  # loses light about 45 s out of every 150 s
            return (since - optic_secs(OPTIC_FLAP)) % 150 >= 45
    return True


def saturation_growth(lk, sc, t):
    """0..1 progress of the saturation ramp on this link, None if not ramping."""
    for key, pair, secs in (("saturation", SATURATION, SAT_HOURS * 3600),
                            ("saturation_fast", SATURATION_FAST, SAT_FAST_MINUTES * 60)):
        if key in sc and (lk["a"], lk["b"]) == pair:
            return min(1.0, (t - sc[key]) / secs)
    return None


def if_rate_bps(d, itf, sc, t):
    """bits/s received (in) and sent (out) on this interface right now."""
    minute = int(t // 60)
    lk = itf["link"]
    if lk is None:
        u_in = u_out = itf["util"]
    else:
        u_ab, u_ba = lk["util"]
        grow = saturation_growth(lk, sc, t)
        if grow is not None:
            u_ab = u_ab + (0.97 - u_ab) * grow
            u_ba = u_ba + (0.97 - u_ba) * grow
        if optic_rerouted(sc, t) and (lk["a"], lk["b"]) == OPTIC_REROUTE:
            u_ab, u_ba = 0.88, 0.88
        elif optic_rerouted(sc, t) and (lk["a"], lk["b"]) == OPTIC:
            u_ab, u_ba = 0.02, 0.02
        # side 0 (a) sends a->b, receives b->a
        u_out, u_in = (u_ab, u_ba) if itf["side"] == 0 else (u_ba, u_ab)
    sat = lk is not None and (saturation_growth(lk, sc, t) is not None
                              or (optic_rerouted(sc, t) and (lk["a"], lk["b"]) in (OPTIC, OPTIC_REROUTE)))
    shape, amp = (1.0, 0.01) if sat else (diurnal(t), 0.06)
    r_in = itf["speed"] * 1e6 * min(0.99, max(0.0, u_in * shape * (1 + noise(amp, d, itf["ifindex"], "i", minute))))
    r_out = itf["speed"] * 1e6 * min(0.99, max(0.0, u_out * shape * (1 + noise(amp, d, itf["ifindex"], "o", minute))))
    return r_in, r_out


def optic_secs(level):
    """Seconds after optic_decay starts at which the decaying optic reaches `level` dBm."""
    return (OPTIC_START - level) / (OPTIC_START - OPTIC_LOS) * OPTIC_MINUTES * 60


def optic_rx(sc, t):
    """Receive power (dBm) of the decaying optic; None when optic_decay is off."""
    if "optic_decay" not in sc:
        return None
    p = OPTIC_START - (OPTIC_START - OPTIC_LOS) * (t - sc["optic_decay"]) / (OPTIC_MINUTES * 60)
    return p if p > OPTIC_LOS else NO_LIGHT


def optic_rerouted(sc, t):
    """True once the flapping starts: BGP dampening keeps traffic off agg-03 <-> core-01."""
    return "optic_decay" in sc and t - sc["optic_decay"] >= optic_secs(OPTIC_FLAP)


def optic_error_ratio(sc, t):
    rx = optic_rx(sc, t)
    if rx is None or rx > OPTIC_ERRORS or rx == NO_LIGHT:
        return 0.0
    return min(0.03, 0.0015 * 10 ** ((OPTIC_ERRORS - rx) / 2.5))


def dom(d, itf, sc, t):
    """Transceiver readings of one cabled interface, dBm."""
    name, i = d["name"], itf["ifindex"]
    minute = int(t // 60)
    r = random.Random(_crc(name, i, "dom"))
    rx, tx = r.uniform(-4.2, -1.6), r.uniform(-2.2, -0.6)
    if (name, itf["alias"]) == MARGINAL_OPTIC:
        rx = -9.6
    lk = itf["link"]
    pair = (lk["a"], lk["b"])
    decay = optic_rx(sc, t) if pair == OPTIC and itf["side"] == 0 else None
    if decay is not None:
        rx = decay
    elif not link_up(lk, sc, t):
        rx = NO_LIGHT  # the far end is dark
    if rx != NO_LIGHT:
        rx += noise(0.05, name, i, "rx", minute)
    tx += noise(0.03, name, i, "tx", minute)
    return {"rx": round(rx, 2), "tx": round(tx, 2), "rx_h3c": int(round(rx * 100)), "tx_h3c": int(round(tx * 100)),
            "rx_lo_warn": H3C_RX_LO_WARN, "rx_lo_alarm": H3C_RX_LO_ALARM}


def health(d, sc, t, base):
    name = d["name"]
    minute = int(t // 60)
    cpu = base["cpu"] + 12 * diurnal(t) + noise(3, name, "cpu", minute)
    temp = base["temp"] + 3 * diurnal(t) + noise(0.8, name, "temp", minute)
    if "cpu_high" in sc and name == "agg-04":
        cpu = 94.5 + noise(2.5, name, "cpuh", minute)
    if "temp_high" in sc and name == "core-02":
        temp = 81 + noise(3, name, "temph", minute)
    fan, psu = [True, True], [True, True]
    if "hw_fault" in sc:
        if name == "core-01":
            psu[1] = False
        if name == "acc-01":
            fan[1] = False
    failover = "ha_failover" in sc
    return dict(cpu=int(max(1, min(100, cpu))), mem=int(base["mem"] + noise(1, name, "mem", minute // 10)),
                temp=int(temp), fan=fan, psu=psu, mem_total=base["mem_total"],
                sess=int(base["sess_max"] * (0.12 + 0.35 * diurnal(t)) * (1 + noise(0.04, name, "s", minute))),
                sess_max=base["sess_max"],
                ha_active=(name == "fw-01") != failover if name in ("fw-01", "fw-02") else True,
                ha_primary_active=not failover,
                ha_secondary_down="ha_unit_down" in sc and name == "fw-03",
                vendor=d["vendor"],
                dom={itf["ifindex"]: dom(d, itf, sc, t) for itf in d["ifs"] if itf["link"]})


def base_of(name):
    r = random.Random(_crc(name, "base"))
    return dict(cpu=r.randint(8, 30), mem=r.randint(35, 65), temp=r.randint(36, 50),
                mem_total=r.choice([4, 8, 16, 32]) * 1024 ** 3, sess_max=r.choice([2, 4, 8]) * 1000000,
                boot=1_700_000_000 + r.randint(0, 10_000_000))


class Lab:
    def __init__(self, counters=None):
        self.devs, self.links = build_topology()
        self.c = counters or {}  # "dev/ifindex/field" -> float ; "dev/ifindex/last" status memory
        self.base = {n: base_of(n) for n in self.devs}
        # BGP4-MIB peers: every aggregation <-> core link between two devices running the bgp module
        k = 0
        for lk in self.links:
            a, b = self.devs[lk["a"]], self.devs[lk["b"]]
            if "bgp" not in a["modules"] or "bgp" not in b["modules"]:
                continue
            k += 1
            ip = {lk["a"]: f"10.255.{k}.2", lk["b"]: f"10.255.{k}.1"}
            for d, other, side in ((a, b, "ia"), (b, a, "ib")):
                d.setdefault("bgp_peers", []).append(dict(remote=ip[other["name"]], local=ip[d["name"]],
                                                          remote_as=BGP_AS.get(other["name"], 65100 + int(other["name"][-2:])),
                                                          ifindex=lk[side]))
            for d in (a, b):
                d["bgp_remotes"] = [p["remote"] for p in d["bgp_peers"]]

    def bgp_peer(self, name, p, t):
        """Session state for one peer: follows the link, re-establishes BGP_HOLD_DOWN s after it returns."""
        key, ikey = f"bgp/{name}/{p['remote']}", f"{name}/{p['ifindex']}"
        if_up = self.c[ikey + "/up"]
        if key + "/up" not in self.c:  # first sight: established for a while, a few historic flaps
            self.c[key + "/up"], self.c[key + "/since"] = if_up, t - 86400 * (3 + _crc(key) % 25)
            self.c[key + "/trans"] = float(1 + _crc(key, "n") % 3)
        prev = self.c[key + "/up"]
        up = if_up and (prev or t - self.c[ikey + "/change"] >= BGP_HOLD_DOWN)
        if up != prev:
            self.c[key + "/up"], self.c[key + "/since"] = up, t
            if up:
                self.c[key + "/trans"] += 1
        return dict(p, up=up, trans=int(self.c[key + "/trans"]), time=int(t - self.c[key + "/since"]))

    def step(self, t, dt, sc):
        """Advance counters by dt seconds ending at t; returns {dev: records}."""
        out = {}
        for name, d in self.devs.items():
            b = self.base[name]
            h = health(d, sc, t, b)
            for itf in d["ifs"]:
                key = f"{name}/{itf['ifindex']}"
                up = itf["admin_up"] and (itf["link"] is None or link_up(itf["link"], sc, t))
                if self.c.get(key + "/up") != up:
                    self.c[key + "/up"] = up
                    self.c[key + "/change"] = t
                for f in ("in", "out", "pin", "pout", "ein", "eout", "din", "dout"):
                    self.c.setdefault(key + "/" + f, float(_crc(key, f) % 10 ** 12) if f in ("in", "out") else 0.0)
                if not up:
                    continue
                r_in, r_out = if_rate_bps(name, itf, sc, t)
                o_in, o_out = r_in / 8 * dt, r_out / 8 * dt
                p_in, p_out = o_in / 720, o_out / 760
                e_in = e_out = d_in = d_out = 0.0
                lk = itf["link"]
                pair = (lk["a"], lk["b"]) if lk else None
                if "errors" in sc and pair == ERRORS:
                    if name == ERRORS[0]:
                        e_in = p_in * 0.015
                    else:
                        d_out = p_out * 0.012
                elif "optic_decay" in sc and pair == OPTIC and name == OPTIC[0]:
                    e_in = p_in * optic_error_ratio(sc, t)
                else:  # background noise: rare errors on the busiest links
                    e_in = p_in * 2e-9
                self.c[key + "/in"] += o_in
                self.c[key + "/out"] += o_out
                self.c[key + "/pin"] += p_in
                self.c[key + "/pout"] += p_out
                self.c[key + "/ein"] += e_in
                self.c[key + "/eout"] += e_out
                self.c[key + "/din"] += d_in
                self.c[key + "/dout"] += d_out
            h["bgp_as"] = BGP_AS.get(name, 65100 + int(name[-2:]))
            h["bgp"] = {p["remote"]: self.bgp_peer(name, p, t) for p in d.get("bgp_peers", [])}
            out[name] = records(self, d, h, t, sc)
        return out


def records(lab, d, h, t, sc):
    name = d["name"]
    b = lab.base[name]
    uptime = int((t - b["boot"]) * 100)
    recs = [
        (SYS + ".1.0", STR, d["descr"]), (SYS + ".2.0", OIDT, d["sysoid"]),
        (SYS + ".3.0", TT, uptime % 2 ** 32), (SYS + ".4.0", STR, "noc@example.net"),
        (SYS + ".5.0", STR, name), (SYS + ".6.0", STR, "DC1 / Row " + ("ABCD"[_crc(name) % 4])),
        (SYS + ".7.0", INT, 6),
        ("1.3.6.1.2.1.2.1.0", INT, len(d["ifs"])),
    ]
    c = lab.c
    for itf in d["ifs"]:
        i, key = itf["ifindex"], f"{name}/{itf['ifindex']}"
        up = c[key + "/up"]
        last = max(0, int((c[key + "/change"] - b["boot"]) * 100)) % 2 ** 32
        sp = itf["speed"] * 1_000_000
        g = lambda f: int(c[key + "/" + f])
        recs += [
            (f"{IF}.1.{i}", INT, i), (f"{IF}.2.{i}", STR, itf["descr"]), (f"{IF}.3.{i}", INT, 6),
            (f"{IF}.4.{i}", INT, 9216 if itf["link"] else 1500), (f"{IF}.5.{i}", G32, min(sp, 2 ** 32 - 1)),
            (f"{IF}.6.{i}", "4x", _mac(name, i)), (f"{IF}.7.{i}", INT, 1 if itf["admin_up"] else 2),
            (f"{IF}.8.{i}", INT, 1 if up else 2), (f"{IF}.9.{i}", TT, last),
            (f"{IF}.10.{i}", C32, g("in") % 2 ** 32), (f"{IF}.11.{i}", C32, g("pin") % 2 ** 32),
            (f"{IF}.13.{i}", C32, g("din") % 2 ** 32), (f"{IF}.14.{i}", C32, g("ein") % 2 ** 32),
            (f"{IF}.16.{i}", C32, g("out") % 2 ** 32), (f"{IF}.17.{i}", C32, g("pout") % 2 ** 32),
            (f"{IF}.19.{i}", C32, g("dout") % 2 ** 32), (f"{IF}.20.{i}", C32, g("eout") % 2 ** 32),
            (f"{IFX}.1.{i}", STR, itf["name"]), (f"{IFX}.6.{i}", C64, g("in")),
            (f"{IFX}.7.{i}", C64, g("pin")), (f"{IFX}.10.{i}", C64, g("out")),
            (f"{IFX}.11.{i}", C64, g("pout")), (f"{IFX}.15.{i}", G32, itf["speed"]),
            (f"{IFX}.8.{i}", C64, g("pin") // 200), (f"{IFX}.9.{i}", C64, g("pin") // 500),
            (f"{IFX}.12.{i}", C64, g("pout") // 200), (f"{IFX}.13.{i}", C64, g("pout") // 500),
            (f"{IFX}.18.{i}", STR, itf["alias"]),
            (f"{LLDP_LOC_PORT}.2.{i}", INT, 5), (f"{LLDP_LOC_PORT}.3.{i}", STR, itf["name"]),
            (f"{LLDP_LOC_PORT}.4.{i}", STR, itf["descr"]),
        ]
        lk = itf["link"]
        if lk and up:
            peer = lk["b"] if itf["side"] == 0 else lk["a"]
            pidx = lk["ib"] if itf["side"] == 0 else lk["ia"]
            pd = lab.devs[peer]
            pif = pd["ifs"][pidx - 1]
            ri = f"0.{i}.1"
            recs += [
                (f"{LLDP_REM}.4.{ri}", INT, 4), (f"{LLDP_REM}.5.{ri}", "4x", _mac(peer, 0)),
                (f"{LLDP_REM}.6.{ri}", INT, 5), (f"{LLDP_REM}.7.{ri}", STR, pif["name"]),
                (f"{LLDP_REM}.8.{ri}", STR, pif["alias"]), (f"{LLDP_REM}.9.{ri}", STR, peer),
                (f"{LLDP_REM}.10.{ri}", STR, pd["descr"].split("\r\n")[-1][:200]),
            ]
    # ENTITY-MIB (every device): chassis, board, fans, psus, temperature sensor
    ents = [(E_CHASSIS, 3, f"{d['model']} chassis", d["model"]), (E_BOARD, 9, "MPU board 0", "MPU 0")]
    ents += [(e, 7, f"Fan module {k + 1}", f"FAN {k + 1}") for k, e in enumerate(E_FANS)]
    ents += [(e, 6, f"Power supply {k + 1}", f"PWR {k + 1}") for k, e in enumerate(E_PSUS)]
    ents += [(E_TEMP, 8, "Inlet temperature sensor", "TEMP 1")]
    if "cisco" in d["modules"]:  # transceiver power sensors, named the way IOS-XE names them
        ents += [(1000 + 10 * itf["ifindex"] + k, 8, f"{itf['name']} {what} Power Sensor", f"{itf['name']} {what} Power Sensor")
                 for itf in d["ifs"] if itf["link"] for k, what in ((1, "Receive"), (2, "Transmit"))]
    for e, cls, descr, ename in ents:
        recs += [(f"{ENT}.2.{e}", STR, descr), (f"{ENT}.4.{e}", INT, 0 if e == E_CHASSIS else E_CHASSIS),
                 (f"{ENT}.5.{e}", INT, cls), (f"{ENT}.7.{e}", STR, ename),
                 (f"{ENT}.11.{e}", STR, f"SN{_crc(name, e) % 10 ** 10:010d}" if e <= E_BOARD else ""),
                 (f"{ENT}.13.{e}", STR, d["model"] if e == E_CHASSIS else "")]
    # vendor + generic health modules
    for mod in d["modules"]:
        for m in GENERIC.get(mod, []) + VENDOR_MODULES.get(mod, []):
            for idx, fn in rows_of(m, d):
                suffix = ".".join(map(str, idx)) if idx else "0"
                recs.append((f"{m['oid']}.{suffix}", m["tag"], fn(h)))
    return recs


def oid_key(oid):
    return tuple(int(x) for x in oid.split("."))


def render_snmprec(recs):
    lines = []
    for oid, tag, val in sorted(recs, key=lambda r: oid_key(r[0])):
        if isinstance(val, str) and tag == STR and any(ord(ch) < 32 or ord(ch) > 126 for ch in val):
            tag, val = "4x", val.encode().hex()
        lines.append(f"{oid}|{tag}|{val}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# State + scenarios
# --------------------------------------------------------------------------
def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def scenarios_path():
    return os.path.join(STATE, "scenarios.json")


def write_files(out, sc):
    for name, recs in out.items():
        path = os.path.join(DATA, name + ".snmprec")
        if "snmp_dead" in sc and name == "acc-06":
            if os.path.exists(path):
                os.remove(path)
            continue
        tmp = path + ".tmp"
        with open(tmp, "w", newline="\n") as f:
            f.write(render_snmprec(recs))
        os.replace(tmp, path)


def cmd_run():
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(STATE, exist_ok=True)
    lab = Lab(_load(os.path.join(STATE, "counters.json"), {}))
    t = time.time()
    # first pass always writes every device so snmpsim registers all communities
    write_files(lab.step(t, 0.0, {}), {})
    proc = subprocess.Popen([sys.executable, __file__, "snmpsim", f"--data-dir={DATA}",
                             f"--agent-udpv4-endpoint=0.0.0.0:{SNMP_PORT}",
                             f"--log-level={os.environ.get('LAB_SNMPSIM_LOG_LEVEL', 'error')}"])
    print(f"labgen: {len(lab.devs)} devices, snmpsim pid {proc.pid}, tick {TICK}s", flush=True)

    def on_term(*_):  # keep counters monotonic across `docker compose up` recreations
        _save(os.path.join(STATE, "counters.json"), lab.c)
        proc.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, on_term)
    last, saved = t, t
    while proc.poll() is None:
        time.sleep(TICK)
        now = time.time()
        sc = _load(scenarios_path(), {})
        write_files(lab.step(now, now - last, sc), sc)
        last = now
        if now - saved > 60:
            _save(os.path.join(STATE, "counters.json"), lab.c)
            saved = now
    sys.exit(f"snmpsim exited with {proc.returncode}")


def cmd_serve():
    """Standalone responder for devices that need their own network identity (UNREACHABLE).

    Reads the snmprec files lab-snmpsim writes into the shared volume; waits for
    them first because snmpsim only registers communities found at start-up.
    """
    while not os.path.exists(os.path.join(DATA, UNREACHABLE + ".snmprec")):
        time.sleep(1)
    cmd_snmpsim([f"--data-dir={DATA}", f"--agent-udpv4-endpoint=0.0.0.0:{SNMP_PORT}",
                 f"--log-level={os.environ.get('LAB_SNMPSIM_LOG_LEVEL', 'error')}"])


def cmd_snmpsim(argv):
    """snmpsim-command-responder with a fix for snmpsim 1.1.7's handle queue.

    Every re-index (our files change each tick) re-appends the same DataFile to
    DataFile.opened_queue; past 31 entries it closes an already-closed index,
    raises, and from then on every request times out.  Keep one entry per file
    and never evict (2 fds per device is nothing).
    """
    from snmpsim import datafile
    from snmpsim.commands import responder
    df = datafile.DataFile
    df.max_queue_entries = 10 ** 9
    orig = df.get_handles

    def get_handles(self):
        if not self._record_index.is_open() and self in df.opened_queue:
            df.opened_queue.remove(self)
        return orig(self)

    df.get_handles = get_handles
    sys.argv = ["snmpsim-command-responder"] + argv
    sys.exit(responder.main())


def cmd_scenario(on, name, quiet=False):
    sc = _load(scenarios_path(), {})
    if name == "all" and not on:
        sc = {}
    elif name not in SCENARIOS:
        sys.exit(f"unknown scenario {name!r}; choose from: {', '.join(SCENARIOS)}")
    elif on:
        sc.setdefault(name, time.time())
    else:
        sc.pop(name, None)
    os.makedirs(STATE, exist_ok=True)
    _save(scenarios_path(), sc)
    if not quiet:
        cmd_list()


def cmd_list():
    sc = _load(scenarios_path(), {})
    for k, v in SCENARIOS.items():
        mark = "ON " if k in sc else "off"
        print(f"[{mark}] {k:12s} {v}")


# --------------------------------------------------------------------------
# Config generation (snmp_exporter, Prometheus scrape files, inventory)
# --------------------------------------------------------------------------
def to_yaml(obj, ind=0):
    pad = "  " * ind
    if isinstance(obj, dict):
        out = []
        for k, v in obj.items():
            k = k or '""'
            if isinstance(v, (dict, list)) and v:
                out.append(f"{pad}{k}:\n{to_yaml(v, ind + 1)}")
            else:
                out.append(f"{pad}{k}: {_scalar(v)}")
        return "\n".join(out)
    if isinstance(obj, list):
        out = []
        for v in obj:
            if isinstance(v, (dict, list)) and v:
                body = to_yaml(v, ind + 1)
                out.append(f"{pad}- {body.lstrip()}")
            else:
                out.append(f"{pad}- {_scalar(v)}")
        return "\n".join(out)
    return pad + _scalar(obj)


def _scalar(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if v == {} or v == []:
        return json.dumps(v)
    return json.dumps(str(v))


def _metric_cfg(m):
    cfg = {"name": m["name"], "oid": m["oid"], "type": "gauge" if m["typ"] == "float_string" else m["typ"],
           "help": f"{m['help']} - {m['oid']}"}
    if m["typ"] == "float_string":  # numeric value carried in an OCTET STRING
        cfg["type"] = "DisplayString"
        cfg["regex_extracts"] = {"": [{"regex": "^\\s*(-?[0-9.]+).*$", "value": "$1"}]}
    if m["idx"]:
        cfg["indexes"] = [{"labelname": n, "type": "gauge"} if isinstance(n, str) else {"labelname": n[0], "type": n[1]}
                          for n in m["idx"]]
    if m.get("lookups"):
        cfg["lookups"] = m["lookups"]
    elif m["lookup"]:
        cfg["lookups"] = [{"labels": list(m["idx"]), "labelname": m["lookup"][0],
                           "oid": m["lookup"][1], "type": "DisplayString"}]
    return cfg


IF_METRICS = [
    ("ifAdminStatus", IF + ".7", "gauge", "1=up 2=down 3=testing"),
    ("ifOperStatus", IF + ".8", "gauge", "1=up 2=down 3=testing 4=unknown 5=dormant 6=notPresent 7=lowerLayerDown"),
    ("ifLastChange", IF + ".9", "gauge", "sysUpTime (centiseconds) at last status change"),
    ("ifMtu", IF + ".4", "gauge", "MTU bytes"),
    ("ifSpeed", IF + ".5", "gauge", "Bandwidth bits/s (caps at 4294967295, use ifHighSpeed)"),
    ("ifInDiscards", IF + ".13", "counter", "Inbound packets discarded"),
    ("ifInErrors", IF + ".14", "counter", "Inbound packets with errors"),
    ("ifOutDiscards", IF + ".19", "counter", "Outbound packets discarded"),
    ("ifOutErrors", IF + ".20", "counter", "Outbound packets with errors"),
    ("ifHCInOctets", IFX + ".6", "counter", "Octets received (64-bit)"),
    ("ifInOctets", IF + ".10", "counter", "Octets received (32-bit, wraps; prefer ifHCInOctets)"),
    ("ifOutOctets", IF + ".16", "counter", "Octets sent (32-bit, wraps; prefer ifHCOutOctets)"),
    ("ifHCInUcastPkts", IFX + ".7", "counter", "Unicast packets received (64-bit)"),
    ("ifHCInMulticastPkts", IFX + ".8", "counter", "Multicast packets received (64-bit)"),
    ("ifHCInBroadcastPkts", IFX + ".9", "counter", "Broadcast packets received (64-bit)"),
    ("ifHCOutMulticastPkts", IFX + ".12", "counter", "Multicast packets sent (64-bit)"),
    ("ifHCOutBroadcastPkts", IFX + ".13", "counter", "Broadcast packets sent (64-bit)"),
    ("ifHCOutOctets", IFX + ".10", "counter", "Octets sent (64-bit)"),
    ("ifHCOutUcastPkts", IFX + ".11", "counter", "Unicast packets sent (64-bit)"),
    ("ifHighSpeed", IFX + ".15", "gauge", "Bandwidth in Mbit/s"),
]


def snmp_exporter_config(devs):
    modules = {
        "system": {"walk": [SYS + ".1", SYS + ".2", SYS + ".3", SYS + ".5", SYS + ".6"], "metrics": [
            {"name": "sysDescr", "oid": SYS + ".1", "type": "DisplayString", "help": "System description - " + SYS + ".1"},
            {"name": "sysObjectID", "oid": SYS + ".2", "type": "OctetString",
             "help": "Vendor OID, use enterprise number (1.3.6.1.4.1.<ent>) to identify vendor - " + SYS + ".2"},
            {"name": "sysUpTime", "oid": SYS + ".3", "type": "gauge", "help": "Centiseconds since agent start - " + SYS + ".3"},
            {"name": "sysName", "oid": SYS + ".5", "type": "DisplayString", "help": "Hostname - " + SYS + ".5"},
            {"name": "sysLocation", "oid": SYS + ".6", "type": "DisplayString", "help": "Location - " + SYS + ".6"},
        ]},
        "if_mib": {"walk": [IF, IFX], "metrics": [
            {"name": n, "oid": o, "type": t, "help": f"{h} - {o}", "indexes": [{"labelname": "ifIndex", "type": "gauge"}],
             "lookups": IF_LOOKUPS} for n, o, t, h in IF_METRICS] + [
            {"name": "ifType", "oid": IF + ".3", "type": "EnumAsInfo", "help": "Interface type - " + IF + ".3",
             "indexes": [{"labelname": "ifIndex", "type": "gauge"}], "lookups": IF_LOOKUPS,
             "enum_values": {1: "other", 6: "ethernetCsmacd", 24: "softwareLoopback", 53: "propVirtual",
                             131: "tunnel", 135: "l2vlan", 136: "l3ipvlan", 161: "ieee8023adLag"}}]},
        "lldp": {"walk": [LLDP_LOC_PORT + ".3", LLDP_REM + ".5", LLDP_REM + ".7", LLDP_REM + ".8", LLDP_REM + ".9"],
                 "metrics": [
            {"name": n, "oid": o, "type": t, "help": f"{h} - {o}",
             "indexes": [{"labelname": "lldpRemTimeMark", "type": "gauge"},
                         {"labelname": "lldpRemLocalPortNum", "type": "gauge"},
                         {"labelname": "lldpRemIndex", "type": "gauge"}]}
            for n, o, t, h in (("lldpRemSysName", LLDP_REM + ".9", "DisplayString", "Neighbor system name"),
                               ("lldpRemPortId", LLDP_REM + ".7", "DisplayString", "Neighbor port id (interface name)"),
                               ("lldpRemPortDesc", LLDP_REM + ".8", "DisplayString", "Neighbor port description"),
                               ("lldpRemChassisId", LLDP_REM + ".5", "PhysAddress48", "Neighbor chassis MAC"))] + [
            {"name": "lldpLocPortId", "oid": LLDP_LOC_PORT + ".3", "type": "DisplayString",
             "help": "Local port id (= ifName here; lldpLocPortNum = ifIndex) - " + LLDP_LOC_PORT + ".3",
             "indexes": [{"labelname": "lldpLocPortNum", "type": "gauge"}]}]},
    }
    for mod, specs in list(GENERIC.items()) + list(VENDOR_MODULES.items()):
        walk = []
        for m in specs:
            if m["metric"]:
                walk.append(m["oid"])
                for oid in [m["lookup"][1]] if m["lookup"] else [lk["oid"] for lk in m.get("lookups") or []]:
                    if oid not in walk:
                        walk.append(oid)
        modules[mod] = {"walk": walk, "metrics": [_metric_cfg(m) for m in specs if m["metric"]]}
    auths = {n: {"community": n, "security_level": "noAuthNoPriv", "version": 2} for n in devs}
    return {"auths": auths, "modules": modules}


def vendor_id(v):
    """`vendor` label value, matching app/backend/content/network/vendors.yaml ids."""
    return {"huawei_usg": "huawei", "cisco_asa": "cisco", "netsnmp": "generic"}.get(v, v)


def site_of(d):
    if d["role"] != "access":
        return "dc1"
    return "campus-a" if d["name"] < "acc-06" else "campus-b"


def target_labels(d):
    return {"vendor": vendor_id(d["vendor"]), "role": d["role"], "site": site_of(d), "model": d["model"]}


def scrape_snmp(devs):
    # instance = device name in both the snmp and blackbox jobs (content-pack convention)
    return {"scrape_configs": [{
        "job_name": "snmp",
        "scrape_interval": "30s", "scrape_timeout": "25s",
        "metrics_path": "/snmp",
        "static_configs": [{"targets": [f"{n}:{SNMP_PORT}"],
                            "labels": {"device": n, **target_labels(d), "__param_auth": n,
                                       "__param_module": ",".join(d["modules"])}}
                           for n, d in devs.items()],
        "relabel_configs": [
            {"source_labels": ["__address__"], "target_label": "__param_target"},
            {"source_labels": ["device"], "target_label": "instance"},
            {"target_label": "__address__", "replacement": "lab-snmp-exporter:9116"},
        ],
    }]}


def scrape_blackbox(devs):
    relabel = [
        {"source_labels": ["__address__"], "target_label": "__param_target"},
        {"source_labels": ["__param_target"], "target_label": "instance"},
        {"target_label": "__address__", "replacement": "lab-blackbox:9115"},
    ]
    return {"scrape_configs": [
        {"job_name": "blackbox-icmp", "metrics_path": "/probe", "params": {"module": ["icmp"]},
         "static_configs": [{"targets": [n], "labels": {"device": n, **target_labels(d)}}
                            for n, d in devs.items()],
         "relabel_configs": relabel},
        {"job_name": "blackbox-tcp", "metrics_path": "/probe", "params": {"module": ["tcp_connect"]},
         "static_configs": [{"targets": ["lab-alertmanager:9093", "lab-snmp-exporter:9116"]}],
         "relabel_configs": relabel},
        {"job_name": "blackbox-http", "metrics_path": "/probe", "params": {"module": ["http_2xx"]},
         "static_configs": [{"targets": ["http://lab-prometheus:9090/-/healthy",
                                         "http://lab-alertmanager:9093/-/healthy"]}],
         "relabel_configs": relabel},
    ]}


def cmd_gen_config(lab_dir):
    devs, _ = build_topology()
    hdr = "# GENERATED by lab/sim/labgen.py gen-config -- edit labgen.py, not this file.\n"
    files = {
        "snmp_exporter/snmp.yml": snmp_exporter_config(devs),
        "prometheus/scrape-snmp.yml": scrape_snmp(devs),
        "prometheus/scrape-blackbox.yml": scrape_blackbox(devs),
    }
    for rel, obj in files.items():
        path = os.path.join(lab_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", newline="\n", encoding="utf-8") as f:
            f.write(hdr + to_yaml(obj) + "\n")
    with open(os.path.join(lab_dir, "inventory.csv"), "w", newline="\n", encoding="utf-8") as f:
        f.write("hostname,vendor,role,site,model,mgmt_ip,sys_object_id,monitored\n")
        for i, (n, d) in enumerate(devs.items()):
            t = target_labels(d)
            f.write(f"{n},{t['vendor']},{d['role']},{t['site']},{d['model']},10.10.0.{11 + i},{d['sysoid']},yes\n")
        for n, v, role, model, ip in INVENTORY_ONLY:
            f.write(f"{n},{vendor_id(v)},{role},campus-b,{model},{ip},,no\n")
    readme = os.path.join(lab_dir, "README.md")
    if os.path.exists(readme):
        with open(readme, encoding="utf-8") as f:
            text = f.read()
        for tag, body in (("DEVICES", devices_md(devs)), ("METRICS", metrics_md(devs))):
            b, e = f"<!-- {tag}:BEGIN -->", f"<!-- {tag}:END -->"
            if b in text and e in text:
                text = text[:text.index(b) + len(b)] + "\n" + body + "\n" + text[text.index(e):]
        with open(readme, "w", newline="\n", encoding="utf-8") as f:
            f.write(text)
    print("wrote", ", ".join(list(files) + ["inventory.csv", "README.md tables"]))


def devices_md(devs):
    rows = ["| 设备 | vendor | role | site | 型号 | sysObjectID | snmp_exporter 模块 |", "|---|---|---|---|---|---|---|"]
    for n, d in devs.items():
        t = target_labels(d)
        rows.append(f"| {n} | {t['vendor']} | {d['role']} | {t['site']} | {d['model']} | `{d['sysoid']}` | "
                    f"{', '.join(d['modules'])} |")
    for n, v, role, model, ip in INVENTORY_ONLY:
        rows.append(f"| {n} | {vendor_id(v)} | {role} | campus-b | {model} | — | **不采集**（只在 inventory.csv） |")
    return "\n".join(rows)


def metrics_md(devs):
    cfg = snmp_exporter_config(devs)
    users = {}
    for n, d in devs.items():
        for mod in d["modules"]:
            users.setdefault(mod, []).append(n)
    out = []
    for mod, body in cfg["modules"].items():
        if mod not in users:
            continue
        out.append(f"\n**`{mod}`**（{', '.join(users[mod])}）\n")
        out.append("| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |")
        out.append("|---|---|---|---|---|")
        for m in body["metrics"]:
            labels = [i["labelname"] for i in m.get("indexes", [])] + [l["labelname"] for l in m.get("lookups", [])]
            if m["type"] in ("DisplayString", "OctetString", "PhysAddress48") and "regex_extracts" not in m:
                kind = "info（值=1，读数在同名标签）"
                labels.append(m["name"])
            elif m["type"] == "EnumAsInfo":
                kind, labels = "info", labels + [m["name"].rsplit("_info", 1)[0]]
            elif "regex_extracts" in m:
                kind = "gauge（字符串经 regex_extracts 转数值）"
            else:
                kind = m["type"]
            name = m["name"] + ("_info" if m["type"] == "EnumAsInfo" else "")
            desc = m["help"].rsplit(" - ", 1)[0].replace("|", "/")
            out.append(f"| `{name}` | {kind} | {', '.join(labels) or '—'} | `{m['oid']}` | {desc} |")
    return "\n".join(out)


# --------------------------------------------------------------------------
# Self-test (no network): python labgen.py selftest
# --------------------------------------------------------------------------
def cmd_selftest():
    t0 = 1_791_000_000.0  # a weekday afternoon in Asia/Shanghai
    lab = Lab()

    def val(out, dev, oid):
        return next(v for o, _, v in out[dev] if o == oid)

    sc = {}
    o1 = lab.step(t0, 0, sc)
    o2 = lab.step(t0 + 30, 30, sc)
    a_if = lab.devs["agg-01"]["ifs"][0]
    assert a_if["alias"] == "uplink-to-core-01", a_if
    hc = f"{IFX}.6.{a_if['ifindex']}"
    assert val(o2, "agg-01", hc) > val(o1, "agg-01", hc), "counter must grow"
    rate = (val(o2, "agg-01", hc) - val(o1, "agg-01", hc)) * 8 / 30 / (a_if["speed"] * 1e6)
    assert 0.05 < rate < 0.9, rate

    # every snmp_exporter metric oid has data on every device that uses the module
    cfg = snmp_exporter_config(lab.devs)
    for name, d in lab.devs.items():
        oids = [o for o, _, _ in o2[name]]
        for mod in d["modules"]:
            assert mod in cfg["modules"], (name, mod)
            for m in cfg["modules"][mod]["metrics"]:
                assert any(o.startswith(m["oid"] + ".") for o in oids), (name, mod, m["name"])
        assert len(set(oids)) == len(oids), f"duplicate oid on {name}"
        assert not any(v is None for _, _, v in o2[name]), name
        bad = [(o, v) for o, tag, v in o2[name] if tag in (G32, C32, TT) and not 0 <= int(v) < 2 ** 32]
        assert not bad, (name, bad)  # snmpsim rejects out-of-range 32-bit values

    # link_down: both ends down, counters frozen, lldp neighbour gone
    sc = {"link_down": t0}
    o3 = lab.step(t0 + 60, 30, sc)
    ia = a_if["ifindex"]
    lk = a_if["link"]
    assert val(o3, "agg-01", f"{IF}.8.{ia}") == 2 and val(o3, "core-01", f"{IF}.8.{lk['ib']}") == 2
    o4 = lab.step(t0 + 90, 30, sc)
    assert val(o4, "agg-01", hc) == val(o3, "agg-01", hc)
    assert not any(o == f"{LLDP_REM}.9.0.{ia}.1" for o, _, _ in o4["agg-01"])
    assert val(o4, "agg-01", f"{IF}.9.{ia}") > 0

    # flap toggles every minute
    flap_if = next(i for i in lab.devs["acc-03"]["ifs"] if i["alias"] == "uplink-to-agg-02")
    states = {val(lab.step(t0 + k * 60 + 1, 1, {"flap": t0}), "acc-03", f"{IF}.8.{flap_if['ifindex']}")
              for k in range(4)}
    assert states == {1, 2}, states

    # saturation reaches ~97 %
    sat_if = next(i for i in lab.devs["agg-02"]["ifs"] if i["alias"] == "uplink-to-core-02")
    r_in, r_out = if_rate_bps("agg-02", sat_if, {"saturation": t0}, t0 + SAT_HOURS * 3600 + 10)
    assert r_out / (sat_if["speed"] * 1e6) > 0.9
    # saturation_fast: >= 95 % (both directions) once the fast ramp completes, on its own link
    sat_if = next(i for i in lab.devs["agg-05"]["ifs"] if i["alias"] == "uplink-to-core-01")
    for k in range(5):
        r_in, r_out = if_rate_bps("agg-05", sat_if, {"saturation_fast": t0}, t0 + SAT_FAST_MINUTES * 60 + 60 * k)
        assert min(r_in, r_out) / (sat_if["speed"] * 1e6) >= 0.95, (r_in, r_out)

    # errors scenario: ifInErrors on acc-05 uplink, >1 % ifOutDiscards on the agg-03 side
    e_if = next(i for i in lab.devs["acc-05"]["ifs"] if i["alias"] == "uplink-to-agg-03")
    d_if = next(i for i in lab.devs["agg-03"]["ifs"] if i["alias"] == "downlink-to-acc-05")
    s1 = lab.step(t0 + 200, 1, {"errors": t0})
    s2 = lab.step(t0 + 230, 30, {"errors": t0})
    e1, e2 = (val(o, "acc-05", f"{IF}.14.{e_if['ifindex']}") for o in (s1, s2))
    assert e2 - e1 > 1000, (e1, e2)
    dd = val(s2, "agg-03", f"{IF}.19.{d_if['ifindex']}") - val(s1, "agg-03", f"{IF}.19.{d_if['ifindex']}")
    dp = val(s2, "agg-03", f"{IFX}.11.{d_if['ifindex']}") - val(s1, "agg-03", f"{IFX}.11.{d_if['ifindex']}")
    assert dd / dp > 0.01, dd / dp

    # ASA: PSU failure is 8 (failed), ha_unit_down puts the secondary unit at 3 (down)
    o = lab.step(t0 + 260, 30, {"ha_unit_down": t0})
    assert val(o, "fw-03", f"{CS}.147.1.2.1.1.1.3.7") == 3 and val(o, "fw-03", f"{CS}.147.1.2.1.1.1.3.6") == 9
    h = health(lab.devs["fw-03"], {}, t0, lab.base["fw-03"])
    h["psu"][0] = False
    assert next(fn(h) for idx, fn in next(m for m in CISCO_ASA if m["name"] == "cefcFRUPowerOperStatus")["rows"]
                if idx == (E_PSUS[0],)) == 8
    # Arista reports its memory as "RAM"
    assert val(o, "agg-06", HR_STORAGE + ".3.1") == "RAM" and val(o, "oob-01", HR_STORAGE + ".3.1") == "Physical memory"

    # optics: H3C hundredths of dBm, Cisco tenths (entSensorType 14); acc-02 sits low but steady
    up3 = next(i for i in lab.devs["agg-03"]["ifs"] if i["alias"] == "uplink-to-core-01")
    assert -420 <= val(o2, "agg-03", f"{H3C_DOM}.12.{up3['ifindex']}") <= -160
    assert val(o2, "agg-03", f"{H3C_DOM}.37.{up3['ifindex']}") == H3C_RX_LO_WARN
    up2 = next(i for i in lab.devs["acc-02"]["ifs"] if i["alias"] == "uplink-to-agg-01")
    rx_e = 1000 + 10 * up2["ifindex"] + 1
    assert -97 <= val(o2, "acc-02", f"{CS_SENSOR}.4.{rx_e}") <= -95 and val(o2, "acc-02", f"{CS_SENSOR}.1.{rx_e}") == 14
    assert val(o2, "acc-02", f"{ENT}.7.{rx_e}") == f"{up2['name']} Receive Power Sensor"
    assert val(o2, "acc-02", f"{CS_THRESH}.4.{rx_e}.3") == -100
    # BGP: agg-03 peers both cores, established, by peer address
    peers = {p["remote"]: p for p in lab.devs["agg-03"]["bgp_peers"]}
    assert len(peers) == 2 and all(val(o2, "agg-03", f"{BGP_PEER}.2.{r}") == 6 for r in peers)
    assert val(o2, "agg-03", f"{BGP}.2.0") == 65103 and val(o2, "core-01", f"{BGP}.2.0") == 65000

    # optic_decay: errors, then intermittent loss of light with BGP flaps and a reroute, then dark
    od = {"optic_decay": t0}
    rr = next(i for i in lab.devs["agg-03"]["ifs"] if i["alias"] == "uplink-to-core-02")
    assert optic_error_ratio(od, t0 + optic_secs(OPTIC_ERRORS) + 120) > 0.001
    assert optic_error_ratio(od, t0 + optic_secs(OPTIC_ERRORS) - 60) == 0
    lk3 = up3["link"]
    flap_states = {link_up(lk3, od, t0 + optic_secs(OPTIC_FLAP) + s) for s in range(0, 600, 10)}
    assert flap_states == {True, False}, flap_states
    assert not link_up(lk3, od, t0 + optic_secs(OPTIC_LOS) + 1)
    assert optic_rx(od, t0 + optic_secs(OPTIC_WARN) + 30) < OPTIC_WARN
    assert optic_secs(OPTIC_LOS) - optic_secs(OPTIC_WARN) >= 6.5 * 60  # rx-low alert (for: 5m) fires before LOS
    _, r_out = if_rate_bps("agg-03", rr, od, t0 + optic_secs(OPTIC_FLAP) + 60)
    assert r_out / (rr["speed"] * 1e6) > 0.85
    lab2 = Lab()
    remote = next(p["remote"] for p in lab2.devs["agg-03"]["bgp_peers"] if p["ifindex"] == up3["ifindex"])
    trans = []
    for k in range(int(optic_secs(OPTIC_LOS) // 5) + 24):
        o = lab2.step(t0 + k * 5, 5, od)
        trans.append(val(o, "agg-03", f"{BGP_PEER}.15.{remote}"))
    assert trans[-1] - trans[0] >= 3, trans[::60]
    assert val(o, "agg-03", f"{BGP_PEER}.2.{remote}") != 6  # dark at the end

    # health scenarios
    h = health(lab.devs["agg-04"], {"cpu_high": t0}, t0, lab.base["agg-04"])
    assert h["cpu"] >= 90
    h = health(lab.devs["core-02"], {"temp_high": t0}, t0, lab.base["core-02"])
    assert h["temp"] >= 76
    assert render_snmprec(o2["core-01"]).count("\n") == len(o2["core-01"])

    # snmp_dead removes the file
    import tempfile
    global DATA
    DATA = tempfile.mkdtemp()
    write_files(o2, {})
    write_files(o2, {"snmp_dead": t0})
    assert not os.path.exists(os.path.join(DATA, "acc-06.snmprec"))
    assert os.path.exists(os.path.join(DATA, "acc-05.snmprec"))
    print(f"selftest ok: {len(lab.devs)} devices, {sum(len(d['ifs']) for d in lab.devs.values())} interfaces, "
          f"{len(lab.links)} links")


if __name__ == "__main__":
    a = sys.argv[1:] or ["run"]
    if a[0] == "run":
        cmd_run()
    elif a[0] == "serve":
        cmd_serve()
    elif a[0] == "snmpsim":
        cmd_snmpsim(a[1:])
    elif a[0] in ("on", "off") and len(a) >= 2:
        for name in a[1:]:
            cmd_scenario(a[0] == "on", name, quiet=True)
        cmd_list()
    elif a[0] == "list":
        cmd_list()
    elif a[0] == "gen-config" and len(a) == 2:
        cmd_gen_config(a[1])
    elif a[0] == "selftest":
        cmd_selftest()
    else:
        sys.exit(__doc__)
