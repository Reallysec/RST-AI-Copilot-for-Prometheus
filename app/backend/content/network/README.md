# 网络运维内容包（network content pack）

纯数据，不含业务代码。给 NL→PromQL 生成、告警规则管理、知识库（RAG）、设备台账和评测各流加载。
指标名、标签已与网络实验室（`lab/`，2026-10-05）实测对齐。

```
network/
├── vendors.yaml                  厂商识别表（sysObjectID 前缀 → 厂商、档位、字典、snmp_exporter 模块）
├── metric_dictionary/*.yaml      指标字典（每个 MIB / 厂商一个文件）
├── rule_pack/network.rules.yml   Prometheus 记录规则 + 告警规则
├── rule_pack/tests/*.yml         promtool 单测
├── runbooks/*.md                 运行手册（中英同文件）
├── eval/nl2promql.yaml           NL→PromQL 评测集（设备名与 lab 一致）
└── validate.py                   校验脚本
```

## 标签约定（与 lab 一致）

| label | 说明 |
|---|---|
| `job` | SNMP 采集固定为 `snmp`；ICMP 探测为 `blackbox-icmp`（另有 `blackbox-tcp` / `blackbox-http`，它们的 instance 是 URL 或 host:port，不是设备） |
| `instance` | **设备名**（如 `core-01`），snmp 与 blackbox-icmp 两侧相同，可直接 `on(instance)` 关联 |
| `vendor` / `role` / `site` / `model` | target 标签（台账或 file_sd 写入）。`vendor` 取值同 `vendors.yaml` 的 `id`；`role` ∈ core/aggregation/access/border/firewall |
| `ifIndex` / `ifName` / `ifDescr` / `ifAlias` | 所有 if_mib 指标都带；ifAlias 为空时 label 不存在 |
| `entPhysicalName` | 以 entPhysicalIndex 为索引的私有指标都带（lookup） |

规则里设备级可达性一律写 `probe_success{job="blackbox-icmp"}`，SNMP 采集一律写 `up{job="snmp"}`。

## rst_* 约定指标（由设备台账生成）

台账以 Prometheus 抓取端点暴露（网络专项流提议：`GET /metrics/inventory`，`job="rst-inventory"`，`honor_labels: true`），
也可以由 Copilot 写成记录规则。规则只按 `instance`（和 `ifIndex`）关联，不依赖 `job`。
**不要**给这些序列加 `site/role/vendor/model`，避免与设备采集的标签冲突；`instance` 必须与 `job="snmp"` 的设备名完全一致。

| 指标 | 标签 | 值 | 只为谁输出 | 规则中的用法 |
|---|---|---|---|---|
| `rst_interface_policy` | `instance`, `ifIndex`（字符串数字，与 IF-MIB 一致），`policy`=`critical`\|`ignore`，可选 `ifName` | 1 | 只输出非默认策略的接口 | 接口 down：默认只报 ifAlias 非空；`critical` 无描述也报；`ignore` 不报；`ignore` 屏蔽该接口所有接口级告警（down、抖动、带宽、错包、丢包）（决策 D1、D10） |
| `rst_firewall_session_capacity` | `instance` | 会话上限（数值） | 只输出配置了上限的防火墙 | 「会话接近上限」只用这个容量，没配置不报（决策 D2） |
| `rst_device_ha_configured` | `instance` | 1=已配置 HA，0=未配置 | 台账已知的设备 | `NetworkFirewallHaUnitDown` 只对值为 1 的设备生效（决策 D6） |

示例：

```
rst_interface_policy{instance="acc-01",ifIndex="4",ifName="Gi1/0/3",policy="critical"} 1
rst_firewall_session_capacity{instance="fw-05"} 1000000
rst_device_ha_configured{instance="fw-01"} 1
```

## vendors.yaml

```yaml
version: 2
vendors:
  - id: huawei                    # 也是 vendor 标签的取值
    name_zh: 华为
    name_en: Huawei
    sysobjectid_prefixes: ["1.3.6.1.4.1.2011"]
    prefix_verified: true         # true = 企业号已按 IANA PEN / MIB SMI 核实；false = 需在真机上核对
    tier: 1                       # 1=私有 MIB 全覆盖，2=CPU/内存/温度(+会话)，0=兜底
    lab_confidence: high          # lab 对私有 MIB 来源的可信度
    dictionaries: [huawei.yaml, ...]          # 相对 metric_dictionary/
    snmp_exporter_modules:                    # 按设备类型给完整模块列表，default 兜底
      default:  [system, if_mib, lldp, huawei]
      firewall: [system, if_mib, lldp, huawei, huawei_usg]
    device_types: [switch, router, firewall]
fallback: {id: generic, tier: 0, snmp_exporter_modules: {default: [...]}}
```

识别按**最长前缀匹配**（早期 H3C 设备的 sysObjectID 在华为 2011 之下）。模块名与 `lab/snmp_exporter/snmp.yml` 一致，`validate.py` 会交叉检查。
模块拆分：ASA 用 `cisco_asa`（替代 `cisco`）；USG 加 `huawei_usg`；SRX 加 `juniper_srx`；SecPath 加 `h3c_fw`；FortiGate 用 `fortigate`；
HOST-RESOURCES 拆成 `hrDevice` + `hrStorage`；ENTITY-SENSOR 为 `entity_sensor`。

## metric_dictionary/*.yaml

文件头：

| 字段 | 说明 |
|---|---|
| `source` | MIB 名 |
| `snmp_exporter_modules` | 对应模块列表 |
| `naming_basis` | `standard`（官方/默认 generator 命名）、`generator_default_inferred`（按 generator 默认规则从 MIB 对象名推出）、`placeholder`（对象来源不可靠） |
| `needs_lab_alignment` | 已全部为 false（2026-10-05 已对齐） |
| `lab_confidence` | lab 可信度表：high / medium / low |
| `vendors` / `tier` / `applies_to` / `common_labels` | 适用厂商、档位、机型、公共 label 说明 |

`metrics[]` 每条：`name`、`oid` / `oid_verified`、`type`（counter/gauge/histogram）、`unit`、`enum`（枚举含义）、
`description_zh` / `description_en`、`labels`、`vendors`、`promql[]`（`desc_zh`、`desc_en`、`expr`）、`notes_zh` / `notes_en`。

加载建议：NL→PromQL 时按问题里的厂商/设备选文件，把 `name + description + labels + promql` 作为上下文。

## rule_pack/network.rules.yml

标准 Prometheus 规则文件，可直接 `rule_files` 引用，也可由 Copilot 的规则写回流程逐条导入。

记录规则（`network-recording` 组），全部带 `instance, site, role, vendor, model`：

| 记录规则 | 说明 |
|---|---|
| `network:device_cpu_usage:max_percent` | 13 家厂商 CPU 统一；私有 MIB 优先，HOST-RESOURCES 兜底 |
| `network:device_memory_usage:max_percent` | 内存统一（山石用 used/total 计算） |
| `network:device_temperature:celsius` | 每台设备每类传感器的最高温度，额外标签 `sensor_class`=`board`\|`cpu_die` |
| `network:device_temperature:max_celsius` | 每台设备最高温度 |
| `network:firewall_sessions:current` | 防火墙会话数统一 |
| `network:firewall_session_capacity:max` | = `rst_firewall_session_capacity`，从 `up{job="snmp"}` 补齐设备标签 |
| `network:transceiver_rx_power:dbm` | 光模块收光功率统一成 dBm，标签 `port`（H3C 取 ifName，Cisco 取传感器名里的端口名） |
| `network:transceiver_rx_power_low_warn:dbm` | 设备自带的收光预警下限（dBm）；H3C 阈值单位是 0.1 µW，已换算 |

告警（21 条，严重度只有 critical / warning）：

| 告警 | 严重度 | 默认阈值 | 手册 |
|---|---|---|---|
| NetworkInterfaceDown | critical | admin up、oper down 2m；ifAlias 非空或 policy=critical，policy=ignore 除外 | interface_down.md |
| NetworkInterfaceFlapping | warning | 10m 内状态变化 > 3 次（policy=ignore 除外） | interface_flapping.md |
| NetworkInterfaceBandwidthHigh / Critical | warning / critical | 80% 10m / 95% 5m（policy=ignore 除外） | interface_bandwidth_high.md |
| NetworkInterfaceErrorRateHigh | warning | 错包率 > 0.1% 且 > 1 pps，10m（policy=ignore 除外） | interface_errors.md |
| NetworkInterfaceDiscardRateHigh | warning | 丢包率 > 1% 且 > 10 pps，10m（policy=ignore 除外） | interface_discards.md |
| NetworkDeviceUnreachable | critical | ICMP 探测失败 2m | device_unreachable.md |
| NetworkDeviceCpuHigh | warning | > 85% 10m | device_cpu_high.md |
| NetworkDeviceMemoryHigh | warning | > 90% 15m | device_memory_high.md |
| NetworkDeviceTemperatureHigh | warning | board > 75°C，cpu_die > 90°C，5m | device_temperature_high.md |
| NetworkDeviceFanFailure | critical | 1m | device_fan_failure.md |
| NetworkDevicePowerSupplyFailure | critical | 1m | device_power_failure.md |
| NetworkFirewallSessionsNearLimit | warning | > 80% 台账容量 10m | firewall_sessions_near_limit.md |
| NetworkFirewallHaFailover | warning | 10m 内角色变化 | firewall_ha.md |
| NetworkFirewallHaUnitDown | warning | 已配置 HA 的设备单元/组异常 5m | firewall_ha.md |
| NetworkFirewallHaOutOfSync | warning | FortiGate 成员未同步 15m | firewall_ha.md |
| SnmpScrapeFailed | warning | up=0 5m 且 ping 通 | snmp_scrape_failed.md |
| SnmpScrapeSlow | warning | 单模块采集 > 8s 15m | snmp_scrape_slow.md |
| NetworkTransceiverRxPowerLow | warning | 收光功率低于设备预警下限 5m（≤ -30 dBm 视为无光，不报） | transceiver_rx_power_low.md |
| NetworkBgpSessionDown | critical | 启用的会话不在 established 2m | bgp_session_down.md |
| NetworkBgpSessionFlapping | warning | 15m 内重新建立 > 2 次 | bgp_session_flapping.md |

注解：`summary`、`summary_zh`、`description`、`description_zh`、`runbook`（相对本目录的手册路径）。

### 已知覆盖缺口

| 项 | 原因 | 现状 |
|---|---|---|
| Juniper SRX 机箱集群状态/切换 | 只有 trap，无法轮询（决策 D8） | 不报；`jnxRedundancySwitchoverCount` 只是单机 RE 切换，不冒充集群切换 |
| H3C SecPath 防火墙 HA（RBM）、新建会话速率 | 没有核实过的 OID | 不报 |
| 锐捷 RG-WALL 防火墙会话数、HA | 没有核实过的 OID，lab 无锐捷防火墙 | 不覆盖 |
| 深信服电源、HA | 没有任何已知 OID（决策 D7） | 温度/风扇走 ENTITY-SENSOR，CPU/内存可用 HOST-RESOURCES 兜底；电源/HA 不报 |
| 华为 USG 新建会话速率 | 没有可轮询对象 | 不报 |
| Palo Alto / Check Point HA 单元异常 | HA 状态只是字符串 label，没有单元级状态 | 只报切换，不报单元异常 |
| 光模块：华为、Juniper、锐捷等其他厂商 | 本轮只做 H3C、Cisco | 不报；华为 HUAWEI-ENTITY-EXTENT-MIB 光功率、Juniper JUNIPER-DOM-MIB 待补 |
| 光功率缓慢下降（未越线） | 设计如此：越线前的劣化留给调查用趋势（`deriv`）发现，不做成原生告警 | 不报 |
| BGP 前缀数、IPv6 / VRF 内对等体 | BGP4-MIB 不含，需厂商私有 MIB | 不报 |

## runbooks/*.md

YAML front matter（`id`、`alerts`、`title_zh`、`title_en`、`tags`）+ 中文正文 + `---` + 英文正文。
入知识库时按 front matter 后第一个独立 `---` 拆成中英两个文档，`id` + `lang` 作为文档键。

## eval/nl2promql.yaml

```yaml
context: {...}          # 评测时交给模型的环境说明（标签取值、设备名、记录规则）
items:
  - id: bw-003
    lang: zh            # zh / en
    category: bandwidth # bandwidth / errors_discards / interface_status / device_resource / hardware /
                        # reachability_latency / topn / time_compare / aggregation / capacity_trend /
                        # firewall / collection
    difficulty: medium  # easy / medium / hard
    vendors: [huawei]   # 可选
    question: "..."
    promql: ['...', '...']   # 一个或多个等价写法
    lab_expect: scenario     # 可选：nonempty（默认）/ scenario（要开对应故障场景才有结果）/ empty（lab 里预期为空）
    lab_note: "..."          # lab_expect 非默认时必填，说明场景名或为什么为空
```

判分建议：对同一个 Prometheus（lab）执行生成的查询和期望查询，比较结果集（设备/接口集合 + 数值容差），不要做字符串比较。
用到 `network:*` 记录规则的题需要 Prometheus 加载本规则包。

## 校验

```bash
python validate.py                         # YAML 解析、必填字段、手册/字典引用、每条告警都有单测、模块名与 lab 一致
python validate.py --emit-promql /tmp/q.yml
promtool check rules /tmp/q.yml            # 字典和评测集里所有 PromQL 的语法检查
promtool check rules rule_pack/network.rules.yml
cd rule_pack/tests && promtool test rules *.yml
```

本机没有 promtool 时用 docker：
`docker run --rm --entrypoint promtool -v "$PWD:/w" -w /w prom/prometheus:latest check rules rule_pack/network.rules.yml`

### 对 lab 实测

lab 的 Prometheus 不加载本规则包。实测时另起一个 Prometheus，通过 `/federate` 从 lab（`localhost:19090`）拉全部 `job=~"snmp|blackbox-.*"` 序列，
加载本规则包和一份模拟台账输出的记录规则（`rst_*`），再用 `lab/scenario.sh` 打开故障场景，查看 `ALERTS`。
不需要改 `lab/` 下任何文件。
