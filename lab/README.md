# 网络实验室（lab）

不需要真机的网络运维开发 / 演示 / 评测环境。29 台模拟设备（13 个厂商 + 1 台未知厂商）通过 snmpsim 提供 SNMP，
snmp_exporter 和 blackbox_exporter 采集，Prometheus 存储。计数器随时间增长，可以直接用 `rate()`；
故障场景用一条命令打开或关闭。

```
lab/
  docker-compose.lab.yml      lab-snmpsim / lab-snmp-exporter / lab-blackbox / lab-prometheus / lab-alertmanager
  sim/labgen.py               拓扑、厂商 OID 表、数据生成、场景开关、配置生成、自测（唯一数据源）
  snmp_exporter/snmp.yml      由 labgen.py gen-config 生成，勿手改
  prometheus/scrape-*.yml     由 labgen.py gen-config 生成，主 compose 的 Prometheus 可直接加载
  prometheus/prometheus.yml   lab 独立运行时用
  blackbox/blackbox.yml       icmp / tcp_connect / http_2xx
  alertmanager/alertmanager.yml  只收不发
  inventory.csv               设备台账（含 1 台"在台账但未采集"的设备）
  scenario.sh                 场景开关
  check.py                    自检
```

## 1. 启动

### 单独运行

```bash
docker compose -f lab/docker-compose.lab.yml up -d --build
python lab/check.py            # 等待最多 4 分钟直到全部检查通过
```

- Prometheus: http://localhost:19090 （`LAB_PROMETHEUS_PORT` 可改）
- Alertmanager: http://localhost:19093 （`LAB_ALERTMANAGER_PORT` 可改）
- 两个端口都没有登录，只监听本机；要给局域网用，设 `LAB_BIND=0.0.0.0`
- 两个 exporter 不映射宿主机端口（Windows 上 9115/9116 常落在 Hyper-V 保留端口段里），需要调试时
  `docker exec <prometheus 容器> wget -qO- 'http://lab-snmp-exporter:9116/snmp?target=core-01:1161&auth=core-01&module=if_mib'`。

### 叠加在主 compose 上

compose 按**第一个** `-f` 文件所在目录解析相对路径，所以叠加时要设 `LAB_DIR`：

```bash
LAB_DIR=./lab docker compose -f docker-compose.yml -f lab/docker-compose.lab.yml up -d --build
```

lab 的服务都带 `lab-` 前缀，不会和主 compose 撞名。主 compose 的 Prometheus 要采集 lab 设备，只需：

```yaml
# 主 prometheus 服务
volumes:
  - ./lab/prometheus:/etc/prometheus/lab:ro
# 主 prometheus.yml（Prometheus >= 2.43）
scrape_config_files:
  - /etc/prometheus/lab/scrape-*.yml
```

scrape 文件里的地址是 `lab-snmp-exporter:9116`、`lab-blackbox:9115` 和设备名（都是 `lab-snmpsim` 容器的网络别名），
同一个 compose 项目的默认网络里都能解析。叠加时 lab 自己的 Prometheus/Alertmanager 也会起来，不需要可以
`docker compose ... up -d lab-snmpsim lab-snmp-exporter lab-blackbox` 只起采集部分。

### 可调环境变量

| 变量 | 默认 | 作用 |
|---|---|---|
| `LAB_SEED` | 20261005 | 随机种子。同一种子 + 同一时刻 → 同样的流量/CPU/温度形态 |
| `LAB_TICK_SECONDS` | 5 | 生成器改写 snmprec 的间隔 |
| `LAB_SATURATION_HOURS` | 4 | saturation 场景从当前利用率涨到 97% 所需小时数 |
| `LAB_OPTIC_MINUTES` | 48 | optic_decay 场景从开始到失光的分钟数（各阶段按比例缩放；告警 `for` 时长不变，缩太短会打乱告警先后） |
| `LAB_RETENTION` | 15d | lab Prometheus 保留期，需大于合成历史的天数 |

### 规则包和台账替身

lab Prometheus（19090）加载两份规则：

- 内容包规则包 `app/backend/content/network/rule_pack/network.rules.yml`（只读挂载到
  `/etc/prometheus/network-rules/`），提供 `network:*` 记录规则和网络告警，评测集依赖它们。
- `lab/prometheus/inventory-stub.rules.yml`：**只是 lab 替身**，用静态记录规则模拟台账输出的
  `rst_firewall_session_capacity`、`rst_device_ha_configured`、`rst_interface_policy`。真实环境中这三个指标
  由台账抓取端点 `GET /metrics/inventory`（`job="rst-inventory"`）提供，不要把这份文件带到生产。
  当前取值：fw-05 会话容量 1,000,000；fw-01/fw-02/fw-03 已配置 HA；core-01 ifIndex 8（downlink-to-agg-01）
  `policy="ignore"`；acc-01 ifIndex 4（Gi1/0/3，空描述口）`policy="critical"`。
  fw-05 白天会话约 90 万，接近 100 万容量，`NetworkFirewallSessionsNearLimit` 会随日内曲线触发，这是预期行为。

改了规则后热加载：`curl -X POST http://localhost:19090/-/reload`（已开 `--web.enable-lifecycle`）。

### 合成历史（回填）

新起的 lab 只有几小时数据，`offset 1d/7d`、7 天趋势、`predict_linear` 类查询没有可比的历史。`lab/backfill/run.sh`
用 labgen 同一取值模型把时间往回推 9 天（步长 2 分钟），经真实的 lab-snmp-exporter / lab-blackbox 采集后
打上历史时间戳，用 `promtool tsdb create-blocks-from openmetrics` 写进 lab Prometheus，再用
`create-blocks-from rules` 回填记录规则（两轮，`network:device_temperature:max_celsius` 依赖上一轮结果）：

```bash
sh lab/backfill/run.sh     # lab 在运行时执行，约 45 分钟，临时占用约 6 GB docker 卷
```

- 历史里没有打开任何故障场景，只有基线（日内曲线 + 噪声）；不回填 `ALERTS`。
- 原有 TSDB 移到 `<prometheus 卷>-pre-backfill` 卷（不删除）；labgen 的计数器接着历史末尾继续，
  历史与实时数据之间计数器连续、没有 reset。
- lab-prometheus 必须已用当前 compose 文件重建（保留期 15 天），否则脚本拒绝执行。

## 2. 工作原理

`lab-snmpsim` 容器里 `labgen.py run` 每个 tick 把 29 个 `<设备名>.snmprec` 原子改写一次（计数器按
"链路基础利用率 × 日内曲线(北京时间 7–21 点高峰) × 确定性噪声"累加），snmpsim 按文件 mtime 自动重建索引。
计数器状态每分钟存到 `lab-state` 卷，重启后继续增长。

- **每台设备一个 community = 设备名**（snmp.yml 里每台设备一个同名 `auth`）。
- 每个设备名都是 `lab-snmpsim` 的网络别名：`core-01:1161` 走 SNMP，blackbox `icmp` ping `core-01` 也能通。
- 厂商 OID 表、snmprec 内容、snmp_exporter 模块都由 `labgen.py` 里同一份定义生成；改了之后：

```bash
python lab/sim/labgen.py selftest            # 无网络自测：计数器单调、场景效果、配置里每个 OID 都有数据
python lab/sim/labgen.py gen-config lab      # 重新生成 snmp.yml / scrape-*.yml / inventory.csv
docker compose -f lab/docker-compose.lab.yml up -d --build   # 并重启 lab-snmp-exporter
```

- 附带一个 snmpsim 1.1.7 的补丁（`labgen.py snmpsim`）：原版在打开文件句柄超过 31 个、且有数据文件被删除时会
  关闭一个从未打开的索引并抛异常，此后所有请求超时。

## 3. 设备清单

30 台被采集 + 1 台只在台账。分层：边界路由 → 核心 → 汇聚 → 接入，防火墙挂在核心（fw-01/fw-02 另接 wan-01，
互为 HA）。链路两端 `ifAlias` 自动生成：`uplink-to-<对端>` / `downlink-to-<对端>` / `peer-link-to-<对端>`，
LLDP 邻居表与链路一致（`lldpRemLocalPortNum` = 本端 ifIndex）。接入交换机另有 4 个 1G 用户口：
`AP-<设备>-01`、`PC-<设备>-area-A`、一个**空描述**口、一个**管理 down** 的 `spare` 口。

厂商按 `sysObjectID` 企业号识别（与 `app/backend/content/network/vendors.yaml` 一致）。`vendor` / `role` /
`site` / `model` 是 scrape 配置里的 target 标签，snmp 和 blackbox 两个 job 都带。`oob-01` 用 net-snmp
企业号（8072），`vendor="generic"`，只有标准 MIB，用来验证兜底路径。

<!-- DEVICES:BEGIN -->
| 设备 | vendor | role | site | 型号 | sysObjectID | snmp_exporter 模块 |
|---|---|---|---|---|---|---|
| wan-01 | juniper | border | dc1 | MX204 | `1.3.6.1.4.1.2636.1.1.1.2.150` | system, if_mib, lldp, juniper |
| core-01 | huawei | core | dc1 | CE12804 | `1.3.6.1.4.1.2011.2.239.40` | system, if_mib, lldp, huawei, bgp |
| core-02 | huawei | core | dc1 | CE12804 | `1.3.6.1.4.1.2011.2.239.40` | system, if_mib, lldp, huawei, bgp |
| fw-01 | huawei | firewall | dc1 | USG6650E | `1.3.6.1.4.1.2011.2.338.10` | system, if_mib, lldp, huawei, huawei_usg |
| fw-02 | huawei | firewall | dc1 | USG6650E | `1.3.6.1.4.1.2011.2.338.10` | system, if_mib, lldp, huawei, huawei_usg |
| fw-03 | cisco | firewall | dc1 | ASA5525-X | `1.3.6.1.4.1.9.1.1408` | system, if_mib, lldp, cisco_asa |
| fw-04 | juniper | firewall | dc1 | SRX1500 | `1.3.6.1.4.1.2636.1.1.1.2.133` | system, if_mib, lldp, juniper, juniper_srx |
| fw-05 | fortinet | firewall | dc1 | FortiGate-600F | `1.3.6.1.4.1.12356.101.1.6005` | system, if_mib, lldp, fortigate |
| fw-06 | sangfor | firewall | dc1 | AF-1000-B1350 | `1.3.6.1.4.1.35047.1` | system, if_mib, lldp, sangfor, hrDevice, hrStorage, entity_sensor |
| fw-07 | paloalto | firewall | dc1 | PA-3220 | `1.3.6.1.4.1.25461.2.3.38` | system, if_mib, lldp, paloalto, hrDevice, hrStorage, entity_sensor |
| fw-08 | hillstone | firewall | dc1 | SG-6000-E3960 | `1.3.6.1.4.1.28557.1.71` | system, if_mib, lldp, hillstone |
| fw-09 | checkpoint | firewall | dc1 | Check Point 6600 | `1.3.6.1.4.1.2620.1.6.123.1.61` | system, if_mib, lldp, checkpoint |
| fw-10 | h3c | firewall | dc1 | SecPath F1000-AI-55 | `1.3.6.1.4.1.25506.1.2215` | system, if_mib, lldp, h3c, h3c_fw |
| agg-01 | h3c | aggregation | dc1 | S10506 | `1.3.6.1.4.1.25506.1.1053` | system, if_mib, lldp, h3c, bgp |
| agg-02 | h3c | aggregation | dc1 | S10506 | `1.3.6.1.4.1.25506.1.1053` | system, if_mib, lldp, h3c, bgp |
| agg-03 | h3c | aggregation | dc1 | S6850-56HF | `1.3.6.1.4.1.25506.1.1594` | system, if_mib, lldp, h3c, bgp |
| agg-04 | h3c | aggregation | dc1 | S6850-56HF | `1.3.6.1.4.1.25506.1.1594` | system, if_mib, lldp, h3c, bgp |
| agg-05 | ruijie | aggregation | dc1 | RG-S6250-48XS8CQ | `1.3.6.1.4.1.4881.1.1.10.1.240` | system, if_mib, lldp, ruijie |
| agg-06 | arista | aggregation | dc1 | DCS-7050SX3-48YC8 | `1.3.6.1.4.1.30065.1.3011.7050.3741.48.8` | system, if_mib, lldp, hrDevice, hrStorage, entity_sensor |
| acc-01 | cisco | access | campus-a | C9300-48P | `1.3.6.1.4.1.9.1.2494` | system, if_mib, lldp, cisco |
| acc-02 | cisco | access | campus-a | C9300-48P | `1.3.6.1.4.1.9.1.2494` | system, if_mib, lldp, cisco |
| acc-03 | cisco | access | campus-a | C9300-24T | `1.3.6.1.4.1.9.1.2495` | system, if_mib, lldp, cisco |
| acc-04 | cisco | access | campus-a | C9200L-48P-4X | `1.3.6.1.4.1.9.1.2685` | system, if_mib, lldp, cisco |
| acc-05 | cisco | access | campus-a | C9200L-48P-4X | `1.3.6.1.4.1.9.1.2685` | system, if_mib, lldp, cisco |
| acc-06 | h3c | access | campus-b | S5130S-52S-EI | `1.3.6.1.4.1.25506.1.1407` | system, if_mib, lldp, h3c |
| acc-07 | ruijie | access | campus-b | RG-S2910-48GT4XS-E | `1.3.6.1.4.1.4881.1.1.10.1.209` | system, if_mib, lldp, ruijie |
| acc-08 | zte | access | campus-b | ZXR10 5960-52TM-HD | `1.3.6.1.4.1.3902.3.100.1065` | system, if_mib, lldp, zte |
| acc-09 | maipu | access | campus-b | S4320-28TP-AC | `1.3.6.1.4.1.5651.1.102.290` | system, if_mib, lldp, maipu |
| acc-10 | juniper | access | campus-b | EX4300-48T | `1.3.6.1.4.1.2636.1.1.1.2.63` | system, if_mib, lldp, juniper |
| oob-01 | generic | access | campus-b | whitebox | `1.3.6.1.4.1.8072.3.2.10` | system, if_mib, lldp, hrDevice, hrStorage, entity_sensor |
| acc-11 | cisco | access | campus-b | C9200L-48P-4X | — | **不采集**（只在 inventory.csv） |
<!-- DEVICES:END -->

## 4. 指标名清单

以下表格由 `labgen.py gen-config` 根据实际 snmp_exporter 配置生成，就是 Prometheus 里的真实指标名。

**公共标签约定**

| 标签 | 取值 |
|---|---|
| `job` | `snmp`（SNMP），`blackbox-icmp` / `blackbox-tcp` / `blackbox-http`（探测） |
| `instance` | **设备名**（如 `core-01`），snmp 和 blackbox-icmp 两侧相同，可直接 `on(instance)` 关联 |
| `device` | 同 `instance`，冗余保留 |
| `vendor` / `role` / `site` / `model` | 见设备清单。`role` ∈ core/aggregation/access/border/firewall |
| `ifIndex` / `ifName` / `ifDescr` / `ifAlias` | 所有 `if_mib` 指标都带 |
| `entPhysicalName` | 以 `entPhysicalIndex` 为索引的私有指标都带（如 `MPU 0`、`FAN 1`、`TEMP 1`） |

**枚举一律以数字 gauge 输出**（`ifType_info` 除外），含义写在说明列，PromQL 用 `== 2` 这类比较。
字符串读数（`fgHwSensorEntValue`、`sensorsTemperatureValue`）已用 `regex_extracts` 转成数值，指标名不变。

**blackbox 指标**：`probe_success`、`probe_duration_seconds`、`probe_icmp_duration_seconds{phase=...}`、
`probe_ip_protocol`、`probe_dns_lookup_time_seconds`、`probe_http_status_code`（http）等 blackbox 标准指标，
`instance` 为设备名（icmp）或 URL / host:port（tcp/http）。

**SNMP 采集健康**：`up{job="snmp"}`（设备 SNMP 不通时为 0）、`snmp_scrape_duration_seconds`、
`snmp_scrape_walk_duration_seconds{module=...}`、`snmp_scrape_pdus_returned{module=...}`、`snmp_scrape_packets_retried`。

<!-- METRICS:BEGIN -->

**`system`**（wan-01, core-01, core-02, fw-01, fw-02, fw-03, fw-04, fw-05, fw-06, fw-07, fw-08, fw-09, fw-10, agg-01, agg-02, agg-03, agg-04, agg-05, agg-06, acc-01, acc-02, acc-03, acc-04, acc-05, acc-06, acc-07, acc-08, acc-09, acc-10, oob-01）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `sysDescr` | info（值=1，读数在同名标签） | sysDescr | `1.3.6.1.2.1.1.1` | System description |
| `sysObjectID` | info（值=1，读数在同名标签） | sysObjectID | `1.3.6.1.2.1.1.2` | Vendor OID, use enterprise number (1.3.6.1.4.1.<ent>) to identify vendor |
| `sysUpTime` | gauge | — | `1.3.6.1.2.1.1.3` | Centiseconds since agent start |
| `sysName` | info（值=1，读数在同名标签） | sysName | `1.3.6.1.2.1.1.5` | Hostname |
| `sysLocation` | info（值=1，读数在同名标签） | sysLocation | `1.3.6.1.2.1.1.6` | Location |

**`if_mib`**（wan-01, core-01, core-02, fw-01, fw-02, fw-03, fw-04, fw-05, fw-06, fw-07, fw-08, fw-09, fw-10, agg-01, agg-02, agg-03, agg-04, agg-05, agg-06, acc-01, acc-02, acc-03, acc-04, acc-05, acc-06, acc-07, acc-08, acc-09, acc-10, oob-01）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `ifAdminStatus` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.7` | 1=up 2=down 3=testing |
| `ifOperStatus` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.8` | 1=up 2=down 3=testing 4=unknown 5=dormant 6=notPresent 7=lowerLayerDown |
| `ifLastChange` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.9` | sysUpTime (centiseconds) at last status change |
| `ifMtu` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.4` | MTU bytes |
| `ifSpeed` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.5` | Bandwidth bits/s (caps at 4294967295, use ifHighSpeed) |
| `ifInDiscards` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.13` | Inbound packets discarded |
| `ifInErrors` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.14` | Inbound packets with errors |
| `ifOutDiscards` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.19` | Outbound packets discarded |
| `ifOutErrors` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.20` | Outbound packets with errors |
| `ifHCInOctets` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.6` | Octets received (64-bit) |
| `ifInOctets` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.10` | Octets received (32-bit, wraps; prefer ifHCInOctets) |
| `ifOutOctets` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.2.2.1.16` | Octets sent (32-bit, wraps; prefer ifHCOutOctets) |
| `ifHCInUcastPkts` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.7` | Unicast packets received (64-bit) |
| `ifHCInMulticastPkts` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.8` | Multicast packets received (64-bit) |
| `ifHCInBroadcastPkts` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.9` | Broadcast packets received (64-bit) |
| `ifHCOutMulticastPkts` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.12` | Multicast packets sent (64-bit) |
| `ifHCOutBroadcastPkts` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.13` | Broadcast packets sent (64-bit) |
| `ifHCOutOctets` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.10` | Octets sent (64-bit) |
| `ifHCOutUcastPkts` | counter | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.11` | Unicast packets sent (64-bit) |
| `ifHighSpeed` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.2.1.31.1.1.1.15` | Bandwidth in Mbit/s |
| `ifType_info` | info | ifIndex, ifAlias, ifDescr, ifName, ifType | `1.3.6.1.2.1.2.2.1.3` | Interface type |

**`lldp`**（wan-01, core-01, core-02, fw-01, fw-02, fw-03, fw-04, fw-05, fw-06, fw-07, fw-08, fw-09, fw-10, agg-01, agg-02, agg-03, agg-04, agg-05, agg-06, acc-01, acc-02, acc-03, acc-04, acc-05, acc-06, acc-07, acc-08, acc-09, acc-10, oob-01）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `lldpRemSysName` | info（值=1，读数在同名标签） | lldpRemTimeMark, lldpRemLocalPortNum, lldpRemIndex, lldpRemSysName | `1.0.8802.1.1.2.1.4.1.1.9` | Neighbor system name |
| `lldpRemPortId` | info（值=1，读数在同名标签） | lldpRemTimeMark, lldpRemLocalPortNum, lldpRemIndex, lldpRemPortId | `1.0.8802.1.1.2.1.4.1.1.7` | Neighbor port id (interface name) |
| `lldpRemPortDesc` | info（值=1，读数在同名标签） | lldpRemTimeMark, lldpRemLocalPortNum, lldpRemIndex, lldpRemPortDesc | `1.0.8802.1.1.2.1.4.1.1.8` | Neighbor port description |
| `lldpRemChassisId` | info（值=1，读数在同名标签） | lldpRemTimeMark, lldpRemLocalPortNum, lldpRemIndex, lldpRemChassisId | `1.0.8802.1.1.2.1.4.1.1.5` | Neighbor chassis MAC |
| `lldpLocPortId` | info（值=1，读数在同名标签） | lldpLocPortNum, lldpLocPortId | `1.0.8802.1.1.2.1.3.7.1.3` | Local port id (= ifName here; lldpLocPortNum = ifIndex) |

**`hrDevice`**（fw-06, fw-07, agg-06, oob-01）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `hrProcessorLoad` | gauge | hrDeviceIndex | `1.3.6.1.2.1.25.3.3.1.2` | Average CPU load over the last minute, percent (HOST-RESOURCES-MIB) |

**`hrStorage`**（fw-06, fw-07, agg-06, oob-01）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `hrStorageAllocationUnits` | gauge | hrStorageIndex, hrStorageDescr | `1.3.6.1.2.1.25.2.3.1.4` | Bytes per allocation unit |
| `hrStorageSize` | gauge | hrStorageIndex, hrStorageDescr | `1.3.6.1.2.1.25.2.3.1.5` | Storage size in allocation units |
| `hrStorageUsed` | gauge | hrStorageIndex, hrStorageDescr | `1.3.6.1.2.1.25.2.3.1.6` | Storage used in allocation units |

**`entity_sensor`**（fw-06, fw-07, agg-06, oob-01）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `entPhySensorType` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.2.1.99.1.1.1.1` | Sensor type: 8=celsius 10=rpm 3=voltsAC 6=amperes 7=watts |
| `entPhySensorScale` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.2.1.99.1.1.1.2` | Scale exponent, 9=units |
| `entPhySensorPrecision` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.2.1.99.1.1.1.3` | Decimal places in value |
| `entPhySensorValue` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.2.1.99.1.1.1.4` | Sensor reading |
| `entPhySensorOperStatus` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.2.1.99.1.1.1.5` | 1=ok 2=unavailable 3=nonoperational |

**`bgp`**（core-01, core-02, agg-01, agg-02, agg-03, agg-04）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `bgpLocalAs` | gauge | — | `1.3.6.1.2.1.15.2` | Local autonomous system number |
| `bgpPeerState` | gauge | bgpPeerRemoteAddr, bgpPeerLocalAddr | `1.3.6.1.2.1.15.3.1.2` | 1=idle 2=connect 3=active 4=opensent 5=openconfirm 6=established |
| `bgpPeerAdminStatus` | gauge | bgpPeerRemoteAddr, bgpPeerLocalAddr | `1.3.6.1.2.1.15.3.1.3` | 1=stop 2=start |
| `bgpPeerRemoteAs` | gauge | bgpPeerRemoteAddr, bgpPeerLocalAddr | `1.3.6.1.2.1.15.3.1.9` | Peer autonomous system number |
| `bgpPeerFsmEstablishedTransitions` | counter | bgpPeerRemoteAddr, bgpPeerLocalAddr | `1.3.6.1.2.1.15.3.1.15` | Times the session went into established (counts flaps) |
| `bgpPeerFsmEstablishedTime` | gauge | bgpPeerRemoteAddr, bgpPeerLocalAddr | `1.3.6.1.2.1.15.3.1.16` | Seconds in established, or since the session last left established |

**`huawei`**（core-01, core-02, fw-01, fw-02）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `hwEntityCpuUsage` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.2011.5.25.31.1.1.1.1.5` | CPU usage percent (HUAWEI-ENTITY-EXTENT-MIB) |
| `hwEntityMemUsage` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.2011.5.25.31.1.1.1.1.7` | Memory usage percent |
| `hwEntityTemperature` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.2011.5.25.31.1.1.1.1.11` | Temperature, celsius |
| `hwEntityCpuUsageThreshold` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.2011.5.25.31.1.1.1.1.6` | CPU usage alarm threshold percent |
| `hwEntityMemUsageThreshold` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.2011.5.25.31.1.1.1.1.8` | Memory usage alarm threshold percent |
| `hwEntityTemperatureThreshold` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.2011.5.25.31.1.1.1.1.12` | Temperature alarm threshold, celsius |
| `hwEntityFanSpeed` | gauge | hwEntityFanSlot, hwEntityFanSn | `1.3.6.1.4.1.2011.5.25.31.1.1.10.1.5` | Fan speed, percent of max |
| `hwEntityFanState` | gauge | hwEntityFanSlot, hwEntityFanSn | `1.3.6.1.4.1.2011.5.25.31.1.1.10.1.7` | Fan state: 1=normal 2=abnormal |
| `hwEntityPwrState` | gauge | hwEntityPwrSlot, hwEntityPwrSn | `1.3.6.1.4.1.2011.5.25.31.1.1.18.1.6` | Power supply state: 1=supply 2=notSupply 3=sleep 4=unknown |

**`huawei_usg`**（fw-01, fw-02）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `hwSecStatMonTotalSess` | gauge | — | `1.3.6.1.4.1.2011.5.25.11.1.2.1.4` | Current total sessions (HUAWEI-SECSTAT-MIB) |
| `hwSecStatMonTcpSess` | gauge | — | `1.3.6.1.4.1.2011.5.25.11.1.2.1.6` | Current TCP sessions |
| `hwSecStatMonUdpSess` | gauge | — | `1.3.6.1.4.1.2011.5.25.11.1.2.1.7` | Current UDP sessions |
| `hwVgmpGroupCfgState` | gauge | hwVgmpGroupCfgID | `1.3.6.1.4.1.2011.5.25.122.2.1.1.10` | VGMP (HRP) group state: 1=nouse 2=init 3=master 4=slave 5=master2slave 6=slave2master |

**`h3c`**（fw-10, agg-01, agg-02, agg-03, agg-04, acc-06）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `hh3cEntityExtCpuUsage` | gauge | hh3cEntityExtPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.25506.2.6.1.1.1.1.6` | CPU usage percent (HH3C-ENTITY-EXT-MIB) |
| `hh3cEntityExtMemUsage` | gauge | hh3cEntityExtPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.25506.2.6.1.1.1.1.8` | Memory usage percent |
| `hh3cEntityExtTemperature` | gauge | hh3cEntityExtPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.25506.2.6.1.1.1.1.12` | Temperature, celsius |
| `hh3cEntityExtCpuUsageThreshold` | gauge | hh3cEntityExtPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.25506.2.6.1.1.1.1.7` | CPU usage alarm threshold percent |
| `hh3cEntityExtMemUsageThreshold` | gauge | hh3cEntityExtPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.25506.2.6.1.1.1.1.9` | Memory usage alarm threshold percent |
| `hh3cEntityExtTemperatureThreshold` | gauge | hh3cEntityExtPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.25506.2.6.1.1.1.1.13` | Temperature alarm threshold, celsius |
| `hh3cEntityExtErrorStatus` | gauge | hh3cEntityExtPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.25506.2.6.1.1.1.1.19` | Entity error status: 2=normal (see README) |
| `hh3cDevMFanStatus` | gauge | hh3cDevMFanNum | `1.3.6.1.4.1.25506.8.35.9.1.1.1.2` | Fan status: 1=active 2=deactive 3=not-install 4=unsupport |
| `hh3cDevMPowerStatus` | gauge | hh3cDevMPowerNum | `1.3.6.1.4.1.25506.8.35.9.1.2.1.2` | Power status: 1=active 2=deactive 3=not-install 4=unsupport |
| `hh3cTransceiverCurRXPower` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.4.1.25506.2.70.1.1.1.12` | Received optical power, hundredths of dBm |
| `hh3cTransceiverCurTXPower` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.4.1.25506.2.70.1.1.1.9` | Transmitted optical power, hundredths of dBm |
| `hh3cTransceiverRcvPwrLoWarn` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.4.1.25506.2.70.1.1.1.37` | Receive power low warning threshold, tenths of microwatts |
| `hh3cTransceiverRcvPwrLoAlarm` | gauge | ifIndex, ifAlias, ifDescr, ifName | `1.3.6.1.4.1.25506.2.70.1.1.1.35` | Receive power low alarm threshold, tenths of microwatts |

**`h3c_fw`**（fw-10）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `hh3cSessionStatCount` | gauge | hh3cSessionStatChassis, hh3cSessionStatSlot, hh3cSessionStatCPUID | `1.3.6.1.4.1.25506.2.149.1.1.1.4` | Current sessions per chassis/slot/CPU (HH3C-SESSION-MIB) |

**`cisco`**（acc-01, acc-02, acc-03, acc-04, acc-05）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `cpmCPUTotal5secRev` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.6` | CPU busy percent, 5 seconds |
| `cpmCPUTotal1minRev` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.7` | CPU busy percent, 1 minute (CISCO-PROCESS-MIB) |
| `cpmCPUTotal5minRev` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.8` | CPU busy percent, 5 minutes |
| `cpmCPUMemoryUsed` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.12` | Memory used by this CPU, KB |
| `cpmCPUMemoryFree` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.13` | Memory free for this CPU, KB |
| `ciscoMemoryPoolUsed` | gauge | ciscoMemoryPoolType, ciscoMemoryPoolName | `1.3.6.1.4.1.9.9.48.1.1.1.5` | Processor pool (type 1) bytes used (CISCO-MEMORY-POOL-MIB) |
| `ciscoMemoryPoolFree` | gauge | ciscoMemoryPoolType, ciscoMemoryPoolName | `1.3.6.1.4.1.9.9.48.1.1.1.6` | Processor pool (type 1) bytes free |
| `ciscoEnvMonTemperatureStatusValue` | gauge | ciscoEnvMonTemperatureStatusIndex, ciscoEnvMonTemperatureStatusDescr | `1.3.6.1.4.1.9.9.13.1.3.1.3` | Temperature, celsius (CISCO-ENVMON-MIB) |
| `ciscoEnvMonTemperatureThreshold` | gauge | ciscoEnvMonTemperatureStatusIndex, ciscoEnvMonTemperatureStatusDescr | `1.3.6.1.4.1.9.9.13.1.3.1.4` | Shutdown threshold, celsius |
| `ciscoEnvMonTemperatureState` | gauge | ciscoEnvMonTemperatureStatusIndex, ciscoEnvMonTemperatureStatusDescr | `1.3.6.1.4.1.9.9.13.1.3.1.6` | 1=normal 2=warning 3=critical 4=shutdown 5=notPresent 6=notFunctioning |
| `ciscoEnvMonFanState` | gauge | ciscoEnvMonFanStatusIndex, ciscoEnvMonFanStatusDescr | `1.3.6.1.4.1.9.9.13.1.4.1.3` | 1=normal 2=warning 3=critical 4=shutdown 5=notPresent 6=notFunctioning |
| `ciscoEnvMonSupplyState` | gauge | ciscoEnvMonSupplyStatusIndex, ciscoEnvMonSupplyStatusDescr | `1.3.6.1.4.1.9.9.13.1.5.1.3` | 1=normal 2=warning 3=critical 4=shutdown 5=notPresent 6=notFunctioning |
| `entSensorType` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.1` | Sensor data type: 8=celsius 14=dBm |
| `entSensorScale` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.2` | Scale exponent, 9=units |
| `entSensorPrecision` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.3` | Decimal places in entSensorValue |
| `entSensorValue` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.4` | Sensor reading (apply scale and precision) |
| `entSensorStatus` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.5` | 1=ok 2=unavailable 3=nonoperational |
| `entSensorThresholdSeverity` | gauge | entPhysicalIndex, entSensorThresholdIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.2.1.1.2` | 1=other 10=minor 20=major 30=critical |
| `entSensorThresholdRelation` | gauge | entPhysicalIndex, entSensorThresholdIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.2.1.1.3` | 1=lessThan 2=lessOrEqual 3=greaterThan 4=greaterOrEqual 5=equalTo 6=notEqualTo |
| `entSensorThresholdValue` | gauge | entPhysicalIndex, entSensorThresholdIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.2.1.1.4` | Threshold, same encoding as entSensorValue |

**`cisco_asa`**（fw-03）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `cpmCPUTotal5secRev` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.6` | CPU busy percent, 5 seconds |
| `cpmCPUTotal1minRev` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.7` | CPU busy percent, 1 minute (CISCO-PROCESS-MIB) |
| `cpmCPUTotal5minRev` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.8` | CPU busy percent, 5 minutes |
| `cpmCPUMemoryUsed` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.12` | Memory used by this CPU, KB |
| `cpmCPUMemoryFree` | gauge | cpmCPUTotalIndex | `1.3.6.1.4.1.9.9.109.1.1.1.1.13` | Memory free for this CPU, KB |
| `ciscoMemoryPoolUsed` | gauge | ciscoMemoryPoolType, ciscoMemoryPoolName | `1.3.6.1.4.1.9.9.48.1.1.1.5` | Processor pool (type 1) bytes used (CISCO-MEMORY-POOL-MIB) |
| `ciscoMemoryPoolFree` | gauge | ciscoMemoryPoolType, ciscoMemoryPoolName | `1.3.6.1.4.1.9.9.48.1.1.1.6` | Processor pool (type 1) bytes free |
| `entSensorType` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.1` | CISCO-ENTITY-SENSOR-MIB type: 8=celsius 10=rpm |
| `entSensorValue` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.4` | Sensor reading (celsius / rpm) |
| `entSensorStatus` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.91.1.1.1.1.5` | 1=ok 2=unavailable 3=nonoperational |
| `cefcFRUPowerOperStatus` | gauge | entPhysicalIndex, entPhysicalName | `1.3.6.1.4.1.9.9.117.1.1.2.1.2` | CISCO-ENTITY-FRU-CONTROL-MIB: 2=on 8=failed (see README for full enum) |
| `cfwConnectionStatValue` | gauge | cfwConnectionStatService, cfwConnectionStatType | `1.3.6.1.4.1.9.9.147.1.2.2.2.1.5` | Connections; service 40=protoIp, type 6=currentInUse 7=high |
| `cfwHardwareStatusValue` | gauge | cfwHardwareType | `1.3.6.1.4.1.9.9.147.1.2.1.1.1.3` | Failover unit state; type 6=primaryUnit 7=secondaryUnit; 9=active 10=standby |

**`ruijie`**（agg-05, acc-07）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `ruijieCPUUtilization5Min` | gauge | ruijieNodeCPUTotalIndex | `1.3.6.1.4.1.4881.1.1.10.2.36.1.2.1.5` | CPU utilization percent, 5 minutes (RUIJIE-PROCESS-MIB) |
| `ruijieMemoryPoolCurrentUtilization` | gauge | ruijieMemoryPoolIndex | `1.3.6.1.4.1.4881.1.1.10.2.35.1.1.1.3` | Memory pool utilization percent (RUIJIE-MEMORY-MIB) |
| `ruijieSystemTemperatureCurrent` | gauge | ruijieSystemMultipleTemperatureDeviceIndex, ruijieSystemMultipleTemperatureSlotIndex, ruijieSystemMultipleTemperatureIndex | `1.3.6.1.4.1.4881.1.1.10.2.1.1.44.1.5` | Temperature, celsius (RUIJIE-SYSTEM-MIB ruijieSystemMultipleTemperatureCurrent) |
| `ruijieSystemFanStatus` | gauge | ruijieSystemFanStatusDeviceIndex, ruijieSystemFanStatusFanIndex, ruijieSystemFanStatusIndex | `1.3.6.1.4.1.4881.1.1.10.2.1.1.43.1.4` | 1=noexist 2=existnopower 3=existreadypower 4=normal 5=powerbutabnormal 6=unknown |
| `ruijieSystemPowerStatus` | gauge | ruijieSystemElectricalInformationDeviceIndex, ruijieSystemElectricalInformationIndex | `1.3.6.1.4.1.4881.1.1.10.2.1.1.41.1.3` | 1=noexist 2=existnopower 3=existreadypower 4=normal 5=powerbutabnormal 6=unknow (ruijieSystemElectricalInformationStatus) |

**`juniper`**（wan-01, fw-04, acc-10）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `jnxOperatingState` | gauge | jnxOperatingContentsIndex, jnxOperatingL1Index, jnxOperatingL2Index, jnxOperatingL3Index, jnxOperatingDescr | `1.3.6.1.4.1.2636.3.1.13.1.6` | 1=unknown 2=running 3=ready 4=reset 5=runningAtFullSpeed 6=down 7=standby |
| `jnxOperatingTemp` | gauge | jnxOperatingContentsIndex, jnxOperatingL1Index, jnxOperatingL2Index, jnxOperatingL3Index, jnxOperatingDescr | `1.3.6.1.4.1.2636.3.1.13.1.7` | Temperature, celsius |
| `jnxOperatingCPU` | gauge | jnxOperatingContentsIndex, jnxOperatingL1Index, jnxOperatingL2Index, jnxOperatingL3Index, jnxOperatingDescr | `1.3.6.1.4.1.2636.3.1.13.1.8` | CPU utilization percent |
| `jnxOperatingBuffer` | gauge | jnxOperatingContentsIndex, jnxOperatingL1Index, jnxOperatingL2Index, jnxOperatingL3Index, jnxOperatingDescr | `1.3.6.1.4.1.2636.3.1.13.1.11` | Memory (buffer) utilization percent |
| `jnxRedundancySwitchoverCount` | counter | jnxRedundancyContentsIndex, jnxRedundancyL1Index, jnxRedundancyL2Index, jnxRedundancyL3Index | `1.3.6.1.4.1.2636.3.1.14.1.8` | Routing Engine mastership switchovers (JUNIPER-MIB jnxRedundancyTable) |

**`juniper_srx`**（fw-04）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `jnxJsSPUMonitoringCPUUsage` | gauge | jnxJsSPUMonitoringIndex | `1.3.6.1.4.1.2636.3.39.1.12.1.1.1.4` | SPU CPU percent (JUNIPER-SRX5000-SPU-MONITORING-MIB) |
| `jnxJsSPUMonitoringCurrentFlowSession` | gauge | jnxJsSPUMonitoringIndex | `1.3.6.1.4.1.2636.3.39.1.12.1.1.1.6` | Current flow sessions per SPU |
| `jnxJsSPUMonitoringMaxFlowSession` | gauge | jnxJsSPUMonitoringIndex | `1.3.6.1.4.1.2636.3.39.1.12.1.1.1.7` | Max flow sessions per SPU |
| `jnxJsSPUMonitoringCurrentTotalSession` | gauge | — | `1.3.6.1.4.1.2636.3.39.1.12.1.2` | Current sessions, all SPUs |

**`fortigate`**（fw-05）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `fgSysCpuUsage` | gauge | — | `1.3.6.1.4.1.12356.101.4.1.3` | CPU usage percent (FORTINET-FORTIGATE-MIB) |
| `fgSysMemUsage` | gauge | — | `1.3.6.1.4.1.12356.101.4.1.4` | Memory usage percent |
| `fgSysSesCount` | gauge | — | `1.3.6.1.4.1.12356.101.4.1.8` | Active IPv4 sessions |
| `fgSysSesRate1` | gauge | — | `1.3.6.1.4.1.12356.101.4.1.11` | New IPv4 sessions per second, 1-minute average |
| `fgHwSensorEntValue` | gauge（字符串经 regex_extracts 转数值） | fgHwSensorEntIndex, fgHwSensorEntName | `1.3.6.1.4.1.12356.101.4.3.2.1.3` | Hardware sensor reading |
| `fgHwSensorEntAlarmStatus` | gauge | fgHwSensorEntIndex, fgHwSensorEntName | `1.3.6.1.4.1.12356.101.4.3.2.1.4` | 0=normal 1=alarm |
| `fgHaSystemMode` | gauge | — | `1.3.6.1.4.1.12356.101.13.1.1` | HA mode: 1=standalone 2=activeActive 3=activePassive |
| `fgHaStatsSyncStatus` | gauge | fgHaStatsIndex | `1.3.6.1.4.1.12356.101.13.2.1.1.12` | HA member config sync: 0=unsynchronized 1=synchronized |
| `fgHaStatsCpuUsage` | gauge | fgHaStatsIndex | `1.3.6.1.4.1.12356.101.13.2.1.1.3` | HA member CPU usage percent |

**`sangfor`**（fw-06）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `sfSysCpuUsage` | gauge | — | `1.3.6.1.4.1.35047.1.3` | CPU usage percent (Sangfor AF, unverified) |
| `sfSysMemUsage` | gauge | — | `1.3.6.1.4.1.35047.1.13.5` | Memory usage percent (unverified) |
| `sfSessionCount` | gauge | — | `1.3.6.1.4.1.35047.1.27.1` | Current sessions (unverified) |
| `sfSessionMax` | gauge | — | `1.3.6.1.4.1.35047.1.27.2` | Session capacity (unverified) |

**`zte`**（acc-08）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `zxr10SystemCpuUtility5m` | gauge | zxr10SystemUnitIndex | `1.3.6.1.4.1.3902.3.3.1.1.12` | CPU utilization percent, 5 minutes (ZXR10-MIB) |
| `zxr10SystemMemSize` | gauge | zxr10SystemUnitIndex | `1.3.6.1.4.1.3902.3.3.1.1.3` | Physical memory size, bytes (ZXR10-MIB) |
| `zxr10SystemMemUsed` | gauge | zxr10SystemUnitIndex | `1.3.6.1.4.1.3902.3.3.1.1.4` | Memory used, bytes (ZXR10-MIB: 'described by Octets') |
| `zxr10SystemTemperature` | gauge | zxr10RackNo, zxr10ShelfNo, zxr10PosInRack | `1.3.6.1.4.1.3902.3.2.3.1.10` | Slot temperature, celsius (ZXR10-MIB zxr10SlotTemperature) |

**`maipu`**（acc-09）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `mpCpuUsage5Min` | gauge | cpuUtilCpuId | `1.3.6.1.4.1.5651.3.20.1.1.3.5.1.10` | CPU utilization percent (MPIOS-MIB cpuUtilCurrentUtil; switch support unverified) |
| `mpMemUsage` | gauge | — | `1.3.6.1.4.1.5651.3.20.1.1.1.9` | Memory allocated percent (MPIOS-MIB allocBytesPercent) |
| `mpTemperature` | gauge | — | `1.3.6.1.4.1.5651.3.20.1.1.4.1` | CPU temperature, celsius (MPIOS-MIB) |

**`paloalto`**（fw-07）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `panSysHAState` | info（值=1，读数在同名标签） | panSysHAState | `1.3.6.1.4.1.25461.2.1.2.1.11` | HA state string (active/passive/disabled...) |
| `panSessionUtilization` | gauge | — | `1.3.6.1.4.1.25461.2.1.2.3.1` | Session table utilization percent |
| `panSessionMax` | gauge | — | `1.3.6.1.4.1.25461.2.1.2.3.2` | Session table capacity |
| `panSessionActive` | gauge | — | `1.3.6.1.4.1.25461.2.1.2.3.3` | Active sessions |

**`hillstone`**（fw-08）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `hillstoneSysCpuUtil` | gauge | — | `1.3.6.1.4.1.28557.2.2.1.3` | CPU utilization percent (HILLSTONE-SYSTEM-MIB) |
| `hillstoneSysMemTotal` | gauge | — | `1.3.6.1.4.1.28557.2.2.1.4` | Memory total, KB |
| `hillstoneSysMemUsed` | gauge | — | `1.3.6.1.4.1.28557.2.2.1.5` | Memory in use, KB |
| `hillstoneSysSessionMax` | gauge | — | `1.3.6.1.4.1.28557.2.2.1.6` | Session capacity |
| `hillstoneSysSessionCount` | gauge | — | `1.3.6.1.4.1.28557.2.2.1.7` | Current sessions |
| `hillstoneSysHAStatus` | gauge | — | `1.3.6.1.4.1.28557.2.2.1.8` | HA: 0=none 1=init 2=hello 3=backup 4=master 5=slave 6=AA-mode |
| `hillstoneSysTemperature` | gauge | hillstoneTemperatureIndex | `1.3.6.1.4.1.28557.2.28.1.2.1.3` | Temperature, celsius |
| `hillstoneFanStatus` | gauge | hillstoneFanIndex | `1.3.6.1.4.1.28557.2.26.1.2.1.5` | 0=fine 1=absent 2=warning 3=fail 4=fail-or-nopower |
| `hillstonePowerStatus` | gauge | hillstonePowerIndex | `1.3.6.1.4.1.28557.2.27.1.2.1.3` | 0=fine 1=absent 2=warning 3=fail 4=fail-or-nopower 5=unsupport |

**`checkpoint`**（fw-09）

| 指标 | 类型 | 标签（索引 / lookup） | OID | 说明 |
|---|---|---|---|---|
| `fwNumConn` | gauge | — | `1.3.6.1.4.1.2620.1.1.25.3` | Current connections (CHECKPOINT-MIB) |
| `fwPeakNumConn` | gauge | — | `1.3.6.1.4.1.2620.1.1.25.4` | Peak connections |
| `fwConnTableLimit` | gauge | — | `1.3.6.1.4.1.2620.1.1.25.10` | Connection table limit |
| `procUsage` | gauge | — | `1.3.6.1.4.1.2620.1.6.7.2.4` | Overall CPU usage percent |
| `multiProcUsage` | gauge | multiProcIndex | `1.3.6.1.4.1.2620.1.6.7.5.1.5` | Per-core CPU usage percent |
| `memTotalReal64` | gauge | — | `1.3.6.1.4.1.2620.1.6.7.4.3` | Total real memory, bytes |
| `memActiveReal64` | gauge | — | `1.3.6.1.4.1.2620.1.6.7.4.4` | Active real memory, bytes |
| `sensorsTemperatureValue` | gauge（字符串经 regex_extracts 转数值） | tempertureSensorIndex, tempertureSensorName | `1.3.6.1.4.1.2620.1.6.7.8.1.1.3` | Temperature, celsius |
| `haState` | info（值=1，读数在同名标签） | haState | `1.3.6.1.4.1.2620.1.5.6` | ClusterXL HA state string (active/standby) |
<!-- METRICS:END -->

### 私有 MIB 来源和可信度

| 厂商 | 可信度 | 说明 |
|---|---|---|
| 华为 | 高 | HUAWEI-ENTITY-EXTENT-MIB；`hwSecStatMonTotalSess`（HUAWEI-SECSTAT-MIB）MIB 已核实，USG6000E 是否支持未核实。HRP 无公开 MIB，用 HUAWEI-VGMP-MIB `hwVgmpGroupCfgState`（旧 MIB，中等） |
| H3C | 高 | HH3C-ENTITY-EXT-MIB、HH3C-LSW-DEV-ADM-MIB、HH3C-SESSION-MIB、HH3C-TRANSCEIVER-INFO-MIB（光模块，LibreNMS MIB 核实；阈值单位 0.1 µW） |
| Cisco | 高 | CISCO-PROCESS / MEMORY-POOL / ENVMON / ENTITY-SENSOR / ENTITY-FRU-CONTROL / FIREWALL-MIB；与 snmp_exporter 官方 `cisco_device` 模块一致。光模块收发光功率走 CISCO-ENTITY-SENSOR-MIB（entSensorType 14=dBm，传感器名「<端口> Receive/Transmit Power Sensor」） |
| 通用 BGP | 高 | BGP4-MIB（RFC 4273），模块 `bgp`；只含 IPv4 对等体，无前缀数 |
| 锐捷 | 高 | RUIJIE-PROCESS / MEMORY / SYSTEM-MIB（LibreNMS MIB 核实） |
| Juniper | 高 | JUNIPER-MIB jnxOperatingTable（与官方 `juniper` 模块一致）、SRX SPU 监控 MIB。**SRX 机箱集群状态/切换次数只有 trap，无法轮询** |
| Fortinet | 高 | FORTINET-FORTIGATE-MIB |
| 深信服 | **低** | 无公开厂商 MIB，CPU/内存/会话 OID 来自社区模板；温度/风扇/电源/HA 未知，fw-06 额外用 ENTITY-SENSOR / HOST-RESOURCES 兜底 |
| 中兴 | 中 | ZXR10-MIB；`zxr10SystemMemUsed`/`zxr10SystemMemSize` 按 MIB 是字节（2026-10-06 起 lab 按字节模拟，使用率 = Used/Size）；新 59xx 可能改用 ZXR10-SYSTEM-HARDWARE-MIB |
| 迈普 | 中 | MPIOS-MIB（路由器 OS 核实）；MyPower 交换机是否支持未核实 |
| Arista / Palo Alto | 高 | HOST-RESOURCES + ENTITY-SENSOR；PAN 会话 / HA 与官方 `paloalto_fw` 模块一致 |
| 山石 | 高 | HILLSTONE-SYSTEM-MIB；内存只有 total/used（KB），**没有百分比对象** |
| Check Point | 高 | CHECKPOINT-MIB |

为了让内容包的规则/字典直接生效，凡是内容包已经起好名字的对象，snmp_exporter 指标名都用内容包的名字
（例如 `ruijieCPUUtilization5Min`、`sfSysCpuUsage`、`zxr10SystemTemperature`、`mpCpuUsage5Min`），
`help` 里注明对应的真实 MIB 对象。索引 label 一律用 MIB 里 INDEX 子句的对象名（与 snmp_exporter generator 输出一致）。
2026-10-06 已用真实 MIB（LibreNMS + cisco/cisco-mibs）逐项核对 OID、类型、枚举、索引；面向客户的 snmp_exporter 配置在 `deploy/snmp_exporter/`。

## 5. 故障场景

```bash
sh lab/scenario.sh list               # 查看全部场景及开关状态
sh lab/scenario.sh on link_down       # 打开
sh lab/scenario.sh off link_down      # 关闭（恢复）
sh lab/scenario.sh off all            # 全部恢复
```

`scenario.sh` 按 compose 服务标签找 `lab-snmpsim` 容器，单独运行和叠加运行都能用；也可以直接
`docker exec <lab-snmpsim 容器> python labgen.py on <场景>`（`unreachable` 除外，见下）。开关写在 `lab-state` 卷的
`scenarios.json`，下一个 tick（≤5 秒）生效，Prometheus 再下一次抓取（≤30 秒）可见。场景目标固定，保证可复现。
`on`/`off` 可以一次给多个场景。**多人共用 lab 时只关自己开的场景，不要 `off all`。**

`unreachable` 的实现：acc-04 由单独的 `lab-acc-04` 容器应答（和 `lab-snmpsim` 共用 `lab-data` 卷里的 snmprec），
`scenario.sh on unreachable` 执行 `docker stop`，设备名从网络上消失，ICMP 和 SNMP 一起失败；`off` 执行 `docker start`。
注意：场景打开期间有人执行 `docker compose ... up -d`（不带服务名）会把 `lab-acc-04` 重新拉起，相当于恢复。

| 场景 | 目标 | 指标表现 | 验证 PromQL |
|---|---|---|---|
| `link_down` | agg-01 ↔ core-01 | 两端 `ifOperStatus=2`、计数器停止、`ifLastChange` 更新、两端 LLDP 邻居条目消失 | `ifOperStatus{ifAlias=~"(uplink\|downlink)-to-(core\|agg)-01"} == 2` |
| `flap` | acc-03 ↔ agg-02 | 两端 `ifOperStatus` 每分钟 1↔2 翻转（打开后第一分钟为 down） | `changes(ifOperStatus{instance="acc-03"}[10m]) > 2` |
| `errors` | acc-05 上行口（接 agg-03） | acc-05 该口 `ifInErrors` ≈ 入包 1.5%；agg-03 对端 `ifOutDiscards` ≈ 出包 1.2%（>1%，触发 DiscardRateHigh） | `rate(ifInErrors{instance="acc-05"}[5m]) / rate(ifHCInUcastPkts{instance="acc-05"}[5m])`；`rate(ifOutDiscards{instance="agg-03",ifAlias="downlink-to-acc-05"}[5m]) / rate(ifHCOutUcastPkts{instance="agg-03",ifAlias="downlink-to-acc-05"}[5m])` |
| `saturation` | agg-02 ↔ core-02 | 两个方向利用率从当前值线性涨到 97%（`LAB_SATURATION_HOURS`，默认 4 小时），不再跟随日内曲线 | `rate(ifHCOutOctets{instance="agg-02",ifAlias="uplink-to-core-02"}[5m])*8/(ifHighSpeed*1e6)` |
| `saturation_fast` | agg-05 ↔ core-01（独立链路） | 两个方向 15 分钟内线性涨到约 97%（`LAB_SATURATION_FAST_MINUTES`），之后稳定在 95% 以上；用于 BandwidthHigh/Critical 和容量预测 | `rate(ifHCOutOctets{instance="agg-05",ifAlias="uplink-to-core-01"}[5m])*8/(ifHighSpeed*1e6)` |
| `cpu_high` | agg-04（H3C） | `hh3cEntityExtCpuUsage` 92–97 | `hh3cEntityExtCpuUsage{instance="agg-04"} > 90` |
| `temp_high` | core-02（华为） | `hwEntityTemperature` 78–84 | `hwEntityTemperature{instance="core-02"} > 75` |
| `hw_fault` | core-01 电源 2、acc-01 风扇 2 | `hwEntityPwrState{hwEntityPwrSn="2"}=2`；`ciscoEnvMonFanState{ciscoEnvMonFanStatusIndex="2"}=6` | `hwEntityPwrState != 1` / `ciscoEnvMonFanState != 1` |
| `ha_failover` | fw-01/fw-02（华为 USG）、fw-03（ASA） | 主备角色互换 | 见第 4 节各厂商 HA 指标 |
| `ha_unit_down` | fw-03（ASA） | 备单元 `cfwHardwareStatusValue{cfwHardwareType="7"}=3`（down），主单元保持 9（active） | `cfwHardwareStatusValue == 3` |
| `snmp_dead` | acc-06 | SNMP 不响应：`up{job="snmp",instance="acc-06"}=0`（snmp_exporter 超时返回 500），ICMP 仍然 `probe_success=1` | `up{job="snmp"} == 0 and on(instance) probe_success == 1` |
| `unreachable` | acc-04（Cisco C9200L） | 整机不可达：`probe_success{job="blackbox-icmp",instance="acc-04"}=0` 且 `up{job="snmp",instance="acc-04"}=0` | `probe_success{job="blackbox-icmp"} == 0` |
| `optic_decay` | agg-03（H3C）上行口 HGE1/0/1（接 core-01） | 收光功率 `hh3cTransceiverCurRXPower` 从约 -240（-2.4 dBm）线性下降，`LAB_OPTIC_MINUTES`（默认 48）分钟到失光（-4000）。按时间：约 17 分钟（-7 dBm）起该口 `ifInErrors` 上升（错包率 0.15% 起，最高 3%）；约 33 分钟（-11.5 dBm）起每 150 秒失光 45 秒，两端 `ifOperStatus` 抖动，agg-03↔core-01 的 BGP 会话断开 / 20 秒后重建（`bgpPeerFsmEstablishedTransitions` 增长），流量绕到 agg-03↔core-02（两个方向约 88%），原路径约 2%；约 41 分钟（-13.5 dBm）越过设备预警下限、约 46 分钟（-15 dBm）越过告警下限；约 48 分钟（-15.5 dBm）失光，接口与 BGP 持续中断 | `hh3cTransceiverCurRXPower{instance="agg-03",ifName="HGE1/0/1"} / 100`；`increase(bgpPeerFsmEstablishedTransitions{instance="agg-03"}[15m])`；`rate(ifHCOutOctets{instance="agg-03",ifAlias="uplink-to-core-02"}[5m])*8/(ifHighSpeed*1e6)` |

ASA 电源故障值为 `cefcFRUPowerOperStatus=8`（failed，真实 MIB 枚举：1 offEnvOther、2 on、3 offAdmin、4 offDenied、
5 offEnvPower、6 offEnvTemp、7 offEnvFan、8 failed、9 onButFanFail、10 offCooling、11 offConnectorRating、12 onButInlinePowerFail）。

**常驻的偏低光功率**：acc-02（Cisco）上行口 Te1/1/49 收光功率一直在 -9.6 dBm（预警下限 -10.0 dBm），偏低但稳定、
不越线，不告警；用于调查时的「阴性排除」（偏低不等于在劣化）。其他光口在 -1.6 ~ -4.2 dBm。

**BGP（BGP4-MIB）**：core-01/02（AS 65000）与 agg-01..04（AS 65101..65104）两两之间跑 eBGP，两台核心之间是 iBGP；
对端地址 `10.255.<n>.1/.2`。会话跟随承载它的链路：链路 down 即断开，恢复 20 秒后重新建立。

**在台账里但没被采集**：`inventory.csv` 里的 `acc-11`（`monitored=no`）不在 snmpsim、不在任何 scrape 配置里，
用于"监控覆盖基线"功能；这是常驻状态，不需要开关。另外每台接入交换机都有一个 **`ifAlias` 为空** 的用户口和一个
**管理 down（`ifAdminStatus=2`）的 spare 口**，分别用于"接口缺描述"检查和"管理 down 不应告警"的评测。

`check.py` 假设没有打开任何场景（`snmp_dead`、`unreachable` 会让"没有 down 的采集目标"失败）。共用 lab 时可用
`python lab/check.py --allow-scenarios` 跳过这两项，只检查数据是否在采集、计数器是否增长。
