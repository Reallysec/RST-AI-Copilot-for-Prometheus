# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Network metric dictionary — the content pack's `metric_dictionary/*.yaml`,
`vendors.yaml` and the rule pack's recording rules, loaded once and served to:

  * NL→PromQL prompts (`prompt_context`): the metrics relevant to a question,
    the vendor table and the shared label conventions, so the model writes
    queries against names that exist instead of guessing;
  * the metric-dictionary page (`entries`, `live_presence`).

The pack is plain data maintained by the network-content stream; this module
only reads it. Location: `RST_NETWORK_CONTENT_DIR` (defaults to the bundled
`content/network`). Not `RST_CONTENT_DIR`: that one is content_store's signed-pack
directory (/app/state/content in the shipped compose), which holds packs/ and
current.json, not this pack — reading it here left the dictionary, the prompt
context and the runbooks empty on every deployment (found by the e2e stack).
"""

from __future__ import annotations

import logging
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from . import prom_client
from .field_masking import LabelMasker

logger = logging.getLogger("rst.metric_dict")

_DEFAULT_DIR = Path(__file__).parent / "content" / "network"

# Shared label conventions (lab README + content README). Values the model may
# filter on; live values are appended by `label_values_block` when Prometheus answers.
LABEL_CONVENTIONS_ZH = """公共标签约定：
- instance：设备名（如 core-01），snmp 与 blackbox 两侧相同，可直接 on(instance) 关联；device 与 instance 相同
- job：SNMP 采集是 snmp（或以 snmp 开头），ICMP 探测以 blackbox 开头（blackbox-icmp）
- vendor：厂商 id（huawei/h3c/cisco/ruijie/juniper/fortinet/sangfor/zte/maipu/arista/paloalto/hillstone/checkpoint/generic）
- role：设备角色 core=核心 aggregation=汇聚 access=接入 border=出口路由器 firewall=防火墙
- site：机房；model：设备型号
- vendor/role/site/model 是采集目标标签，snmp 和 blackbox 的每条序列都带，直接在选择器里过滤，不需要再和 up 关联
- 所有 IF-MIB 指标带 ifIndex/ifName/ifDescr/ifAlias；ifAlias 是管理员写的接口描述，本环境命名为
  uplink-to-<对端设备名>（上行口）、downlink-to-<对端设备名>（下联口）、peer-link-to-<对端>（互联口），运营商链路含 isp；
  「连到 X / 下联 X 的接口」按 ifAlias 里的对端名匹配，如 `ifAlias=~".*-to-X.*"`
- 聚合口（LAG）按 ifName 识别：Eth-Trunk（华为）、Bridge-Aggregation/Route-Aggregation（H3C）、Port-channel（Cisco/Arista）、
  AggregatePort（锐捷）、ae（Juniper）；「聚合口」指这类接口，不是 role="aggregation"
- 以 entPhysicalIndex 为索引的私有指标带 entPhysicalName（如 MPU 0、FAN 1）
- 枚举一律是数字 gauge（ifOperStatus 1=up 2=down 7=lowerLayerDown），用 == 比较；各指标取值含义见下方清单的「取值:」"""


def content_dir() -> Path:
    raw = os.environ.get("RST_NETWORK_CONTENT_DIR", "").strip()
    return Path(raw) if raw else _DEFAULT_DIR


@lru_cache(maxsize=4)
def _load(root: str) -> dict[str, Any]:
    base = Path(root)
    files: list[dict[str, Any]] = []
    for p in sorted((base / "metric_dictionary").glob("*.yaml")):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception as e:  # noqa: BLE001 — one bad file must not hide the rest
            logger.warning("metric_dict_file_failed", extra={"file": p.name, "error": str(e)[:200]})
            continue
        doc["_file"] = p.name
        files.append(doc)
    vendors: dict[str, Any] = {}
    try:
        vendors = yaml.safe_load((base / "vendors.yaml").read_text(encoding="utf-8")) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning("vendors_yaml_failed", extra={"error": str(e)[:200]})
    records: list[dict[str, str]] = []
    alerts: list[str] = []
    try:
        rules = yaml.safe_load((base / "rule_pack" / "network.rules.yml").read_text(encoding="utf-8")) or {}
        for g in rules.get("groups") or []:
            for r in g.get("rules") or []:
                if r.get("record"):
                    records.append({"name": r["record"], "expr": str(r.get("expr", "")).strip()})
                elif r.get("alert") and r["alert"] not in alerts:
                    alerts.append(r["alert"])
    except Exception as e:  # noqa: BLE001
        logger.warning("rule_pack_failed", extra={"error": str(e)[:200]})

    entries: list[dict[str, Any]] = []
    for f in files:
        src = f.get("source")
        source = ", ".join(src) if isinstance(src, list) else str(src or f["_file"])
        for m in f.get("metrics") or []:
            if not isinstance(m, dict) or not m.get("name"):
                continue
            entries.append({
                "name": m["name"],
                "file": f["_file"],
                "source": source,
                "type": m.get("type") or "",
                "unit": m.get("unit") or "",
                "description_zh": m.get("description_zh") or "",
                "description_en": m.get("description_en") or "",
                "labels": list(m.get("labels") or []),
                "vendors": list(m.get("vendors") or f.get("vendors") or []),
                "enum": m.get("enum") or None,
                "promql": [p for p in (m.get("promql") or []) if isinstance(p, dict)],
                "notes_zh": m.get("notes_zh") or "",
                "notes_en": m.get("notes_en") or "",
                "placeholder": bool(m.get("placeholder")),
                "needs_lab_alignment": bool(f.get("needs_lab_alignment")),
            })
    return {"entries": entries, "vendors": vendors, "records": records, "alerts": alerts,
            "files": [{"file": f["_file"], "source": f.get("source"),
                       "vendors": f.get("vendors") or [], "tier": f.get("tier")} for f in files]}


def data() -> dict[str, Any]:
    return _load(str(content_dir()))


def entries() -> list[dict[str, Any]]:
    return data()["entries"]


def vendors() -> list[dict[str, Any]]:
    v = data()["vendors"]
    out = list(v.get("vendors") or [])
    if v.get("fallback"):
        out.append(v["fallback"])
    return out


def recording_rules() -> list[dict[str, str]]:
    return data()["records"]


def identify_vendor(sys_object_id: str) -> str:
    """Longest-prefix match of a sysObjectID against vendors.yaml; 'generic' when none."""
    best, best_len = "generic", -1
    oid = (sys_object_id or "").strip().lstrip(".")
    for v in data()["vendors"].get("vendors") or []:
        for p in v.get("sysobjectid_prefixes") or []:
            if (oid == p or oid.startswith(p + ".")) and len(p) > best_len:
                best, best_len = v["id"], len(p)
    return best


# ───────────────────────── question → relevant metrics ─────────────────────────

# Topic words (zh/en) → substrings that identify the metrics answering them.
_TOPICS: list[tuple[str, tuple[str, ...]]] = [
    (r"带宽|流量|利用率|速率|bps|mbps|gbps|bandwidth|traffic|throughput|utili[sz]ation|octets|传了",
     ("Octets", "ifHighSpeed", "ifSpeed")),
    (r"错包|错误|crc|error", ("Errors",)),
    (r"丢包|丢弃|discard|drop|loss", ("Discards", "probe_success", "packet")),
    # Generic interface words: weak signal (most interface questions are about
    # traffic or errors, which the specific topics above already pick up).
    (r"(?:接口|端口|链路).*(?:down|状态|中断|抖动|断)|down|状态|中断|抖动|flap|oper|status",
     ("ifOperStatus", "ifAdminStatus", "ifLastChange")),
    (r"cpu|处理器", ("Cpu", "CPU", "cpu")),
    (r"内存|memory|mem", ("Mem", "mem", "Storage")),
    (r"温度|temperature|temp|热", ("Temp", "temp", "Sensor", "sensor")),
    (r"风扇|fan", ("Fan", "fan", "entPhySensor")),
    (r"电源|power|psu", ("Power", "power", "Pwr", "Supply", "entPhySensor")),
    (r"mtu|巨帧|jumbo", ("ifMtu",)),
    (r"ttl|hop|跳数|路径|path", ("hop_limit",)),
    (r"广播|组播|单播|broadcast|multicast|unicast|pps|包速率|转发速率|packets? per", ("Pkts",)),
    (r"重启|uptime|运行时[间长]|reboot|restart", ("sysUpTime", "UpTime", "Uptime")),
    (r"会话|连接数|session|connection", ("Session", "session", "Conn", "conn")),
    (r"\bha\b|双机|主备|热备|cluster|vrrp|hrp|failover", ("Ha", "HA", "Hrp", "Vgmp", "Rbm", "cluster", "Cluster")),
    (r"可达|ping|不通|离线|时延|延迟|latency|rtt|reachab|unreachable|offline|probe",
     ("probe_", "up")),
    (r"采集|snmp|scrape|exporter|抓取", ("snmp_", "scrape_", "up")),
    (r"lldp|邻居|拓扑|neighbor|topolog", ("lldp",)),
    (r"光|transceiver|optical|dbm|optic|\bdom\b|\brx\b|\btx\b",
     ("Optical", "optical", "Transceiver", "transceiver", "entSensorValue", "entSensorThreshold", "entSensorPrecision")),
    (r"bgp|对等体|对端\s*as|自治系统|路由邻居|peer|\bas\s*号|autonomous", ("bgp",)),
]

_TWO_EXAMPLES_FOR = 12  # top-ranked entries that show two dictionary examples

_ALWAYS = ("ifHCInOctets", "ifHCOutOctets", "ifHighSpeed", "ifOperStatus", "ifAdminStatus",
           "up", "probe_success")


def _vendor_ids_in(question: str) -> set[str]:
    q = question.lower()
    found: set[str] = set()
    for v in vendors():
        names = [v.get("id", ""), v.get("name_zh", ""), v.get("name_en", "")]
        if any(n and n.lower() in q for n in names if len(n) >= 2):
            found.add(v["id"])
    aliases = {"思科": "cisco", "华三": "h3c", "新华三": "h3c", "飞塔": "fortinet", "fortigate": "fortinet",
               "派拓": "paloalto", "palo alto": "paloalto", "山石": "hillstone", "深信服": "sangfor",
               "中兴": "zte", "迈普": "maipu", "瞻博": "juniper", "srx": "juniper"}
    for k, vid in aliases.items():
        if k in q:
            found.add(vid)
    return found


def relevant(question: str, limit: int = 40, present: set[str] | None = None) -> list[dict[str, Any]]:
    """Dictionary entries most likely to answer `question`.

    ponytail: keyword topics + vendor mention, not embeddings. The dictionary is
    ~160 entries; upgrade to embedding retrieval if it grows past what fits.
    `present` (metric names that have data in Prometheus) demotes absent ones.
    """
    q = (question or "").lower()
    hints: list[str] = []
    for pattern, subs in _TOPICS:
        if re.search(pattern, q, re.I):
            hints.extend(subs)
    vids = _vendor_ids_in(q)
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for i, e in enumerate(entries()):
        name = e["name"]
        s = 0.0
        if name.lower() in q:
            s += 10
        s += sum(2 for h in hints if h in name)
        if vids and vids & set(e["vendors"]):
            s += 3 if s > 0 else 1
        if name in _ALWAYS:
            s += 0.5
        if e["placeholder"]:
            s -= 2
        if present is not None and name not in present:
            s -= 4
        if s > 0:
            scored.append((s, -i, e))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [e for _, _, e in scored[:limit]]


def _question_tokens(question: str) -> set[str]:
    q = (question or "").lower()
    cjk = re.findall(r"[一-鿿]+", q)
    return ({run[i:i + 2] for run in cjk for i in range(len(run) - 1)}
            | {w for w in re.findall(r"[a-z][a-z0-9_]{2,}", q)})


def pick_examples(e: dict[str, Any], tokens: set[str], k: int) -> list[dict[str, Any]]:
    """The entry's dictionary examples that best match the question (bigram /
    word overlap with the example's description), first-listed on ties."""
    def score(p: dict[str, Any]) -> int:
        desc = f"{p.get('desc_zh', '')} {p.get('desc_en', '')}".lower()
        return sum(1 for t in tokens if t in desc)
    ranked = sorted(enumerate(e["promql"]), key=lambda ip: (-score(ip[1]), ip[0]))
    return [p for _, p in ranked[:k]]


def _entry_line(e: dict[str, Any], lang: str, examples: list[dict[str, Any]] | None = None) -> str:
    desc = e["description_zh"] if lang == "zh" else (e["description_en"] or e["description_zh"])
    desc = desc.replace("\n", " ")[:160]
    labels = f" 标签:{','.join(e['labels'])}" if e["labels"] else ""
    vend = f" 厂商:{','.join(e['vendors'])}" if e["vendors"] else ""
    enum = ""
    if isinstance(e.get("enum"), dict):
        # All values: fault codes sit at the end (H3C psuError=51 is the 13th).
        enum = " 取值:" + ",".join(f"{k}={v}" for k, v in list(e["enum"].items())[:24])
    ex = "".join(f"\n    例: {p.get('expr', '')}  # {p.get('desc_zh') or p.get('desc_en') or ''}"
                 for p in (e["promql"][:1] if examples is None else examples))
    return f"- {e['name']} ({e['type']}, {e['unit']}){vend}{labels}{enum}: {desc}{ex}"


def vendor_block() -> str:
    rows = []
    for v in vendors():
        rows.append(f"{v.get('id')}={v.get('name_zh', '')}/{v.get('name_en', '')}"
                    f"(档位{v.get('tier', 0)})")
    return "厂商（vendor 标签取值，按 sysObjectID 企业号前缀识别，识别不出的是 generic，只有通用 MIB）：" + "；".join(rows)


def records_block() -> str:
    recs = recording_rules()
    if not recs:
        return ""
    return "记录规则（已预聚合，优先使用）：\n" + "\n".join(f"- {r['name']} = {r['expr'][:200]}" for r in recs)


_ALERT_WORDS = re.compile(r"告警|报警|alert|firing|触发", re.I)


def alerts_block(question: str) -> str:
    """Rule-pack alert names, only for questions about alerts: Prometheus keeps
    firing/pending alerts as the ALERTS series."""
    names = data().get("alerts") or []
    if not names or not _ALERT_WORDS.search(question or ""):
        return ""
    return ("正在触发的告警是 ALERTS 序列（标签 alertname / alertstate=\"firing\"|\"pending\" / severity 及规则带的标签），"
            "问「当前在告警的…」用 ALERTS{alertstate=\"firing\", alertname=~\"...\"}。规则包里的告警名："
            + ", ".join(names))


# ───────────────────────── live data (Prometheus) ─────────────────────────

_PRESENT_TTL_S = 60.0
_present_cache: tuple[float, set[str]] | None = None


async def present_metric_names() -> set[str] | None:
    """Metric names Prometheus currently has, cached for a minute. None when
    Prometheus cannot be reached (callers then skip the live filter)."""
    global _present_cache
    now = time.monotonic()
    if _present_cache and now - _present_cache[0] < _PRESENT_TTL_S:
        return _present_cache[1]
    try:
        names = set(await prom_client.label_values("__name__"))
    except prom_client.SourceError:
        return None
    _present_cache = (now, names)
    return names


async def label_values_block() -> str:
    """Live values of the low-cardinality target labels (vendor/role/site/model). The
    model filters on them, so they stay readable; prompt_context masks an address or a
    known device name among them."""
    parts = []
    for label in ("vendor", "role", "site", "model"):
        try:
            vals = await prom_client.label_values(label, limit=60)
        except prom_client.SourceError:
            return ""
        if vals:
            parts.append(f"{label}: {', '.join(vals[:60])}")
    return ("当前 Prometheus 里实际存在的标签取值：\n" + "\n".join(parts)) if parts else ""


async def prompt_context(question: str, lang: str = "zh", masker: LabelMasker | None = None) -> dict[str, Any]:
    """Everything the NL→PromQL prompt needs about this deployment. `question` is the
    real one: it only picks the entries and is not repeated in the text.
    Returns {"text": str, "metrics": [names], "fingerprint": str}."""
    present = await present_metric_names()
    picked = relevant(question, present=present)
    lines = [LABEL_CONVENTIONS_ZH, "", vendor_block()]
    for block in (records_block(), alerts_block(question)):
        if block:
            lines += ["", block]
    lv = await label_values_block()
    if lv:
        masker = masker or LabelMasker()
        masker.learn_deep(lv)
        lines += ["", masker.mask_text(lv)]
    lines += ["", "相关指标（来自指标字典；只用这里或 Prometheus 里真实存在的指标名）："]
    # Few-shot from the dictionary: the examples closest to the question, two
    # for the most relevant entries, one for the rest.
    tokens = _question_tokens(question)
    lines += [_entry_line(e, lang, pick_examples(e, tokens, 2 if i < _TWO_EXAMPLES_FOR else 1))
              for i, e in enumerate(picked)]
    if present is not None:
        missing = [e["name"] for e in picked if e["name"] not in present]
        if missing:
            lines.append("（以下字典指标当前在 Prometheus 里没有数据，除非问题点名否则不要用："
                         + ", ".join(missing[:20]) + "）")
    text = "\n".join(lines)
    return {"text": text, "metrics": [e["name"] for e in picked],
            "fingerprint": str(hash((text, )))}


async def live_presence(names: list[str]) -> dict[str, Any]:
    """For the dictionary page: which names have data now, and how many series.
    One `count by (__name__)` query for all of them."""
    present = await present_metric_names()
    if present is None:
        return {"reachable": False, "present": {}}
    want = [n for n in names if n in present]
    counts: dict[str, int] = {}
    if want:
        rx = "|".join(re.escape(n) for n in want[:400])
        try:
            res = await prom_client.query(f'count by (__name__) ({{__name__=~"{rx}"}})')
            for s in res.get("result") or []:
                counts[s["metric"].get("__name__", "")] = int(float(s["value"][1]))
        except prom_client.SourceError:
            pass
    return {"reachable": True,
            "present": {n: counts.get(n, 0) if n in present else 0 for n in names}}


def reset_cache() -> None:
    global _present_cache
    _present_cache = None
    _load.cache_clear()
