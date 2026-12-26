# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The three convention metrics, as a Prometheus scrape body (GET /metrics/inventory).

Why a scrape endpoint and not generated recording rules: an edit in the
inventory reaches Prometheus on the next scrape with no rule-file write and no
reload; a removed entry goes stale by itself; and the rule-writeback path
(alert-rules stream) stays the only thing that touches rule files.

Format agreed with the content pack (rule_pack/network.rules.yml):
    rst_firewall_session_capacity{instance}            only firewalls with a capacity
    rst_interface_policy{instance,ifIndex,ifName,policy} = 1, only non-default interfaces
    rst_device_ha_configured{instance}                 1 / 0 for every inventory device
No site/role/vendor/model labels: they would clash with the device's own
series in joins. Scrape with `honor_labels: true` so `instance` is the device.
"""

from __future__ import annotations

from typing import Any


def _esc(v: Any) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(**kv: Any) -> str:
    return "{" + ",".join(f'{k}="{_esc(v)}"' for k, v in kv.items()) + "}"


def render(capacities: list[dict], policies: list[dict], ha: list[dict]) -> str:
    lines = [
        "# HELP rst_firewall_session_capacity Firewall session capacity from the RST inventory (model table).",
        "# TYPE rst_firewall_session_capacity gauge",
        *(f"rst_firewall_session_capacity{_labels(instance=c['instance'])} {int(c['max_sessions'])}"
          for c in capacities),
        "# HELP rst_interface_policy Interface alert policy set in the RST inventory (1 = in effect).",
        "# TYPE rst_interface_policy gauge",
        *(f"rst_interface_policy{_labels(instance=p['instance'], ifIndex=p['if_index'], ifName=p.get('if_name') or '', policy=p['policy'])} 1"
          for p in policies),
        "# HELP rst_device_ha_configured Whether the device is configured for HA in the RST inventory.",
        "# TYPE rst_device_ha_configured gauge",
        *(f"rst_device_ha_configured{_labels(instance=h['instance'])} {1 if h['ha_configured'] else 0}"
          for h in ha),
    ]
    return "\n".join(lines) + "\n"
