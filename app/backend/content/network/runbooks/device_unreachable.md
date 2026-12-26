---
id: device_unreachable
alerts: [NetworkDeviceUnreachable]
title_zh: 设备不可达
title_en: Device unreachable
tags: [reachability, blackbox, icmp]
---

# 设备不可达

## 触发条件
blackbox_exporter 对设备的探测（通常是 ICMP）`probe_success{job="blackbox-icmp"} == 0` 持续 2 分钟。

## 先判断是设备问题还是路径问题
1. 同一机房/同一上游下有多少设备同时不可达：
   `count by (site) (probe_success{job="blackbox-icmp"} == 0)`
   `count by (site) (probe_success{job="blackbox-icmp"})`
   一个机房大面积不可达 → 查机房出口、上游汇聚/核心、专线，而不是逐台查。
2. SNMP 是否也断：`up{job="snmp", instance="<设备>"}`。
   - ping 不通、SNMP 正常：设备在线，只是 ICMP 被 ACL/CPU 保护（CoPP/CPCAR）丢了，或 blackbox 到设备的路径和 SNMP 不同。
   - 两者都断：设备离线或管理路径断。
3. 看 blackbox 自身是否正常：`up{job="blackbox-icmp"}`，以及同一 blackbox 探测的其他目标是否成功。
4. 看探测失败前的时延和丢包趋势：
   `probe_icmp_duration_seconds{instance="<设备>", phase="rtt"}`
   `1 - avg_over_time(probe_success{job="blackbox-icmp", instance="<设备>"}[30m])`
   失败前时延升高/间歇丢包 → 链路拥塞或劣化；突然中断 → 掉电、重启、链路断。

## 排查步骤
1. 在上游设备上看连接该设备的接口：`ifOperStatus` 和 ifAlias 指向该设备的接口是否 down（`ifOperStatus{ifAlias=~".*<设备名>.*"}`）。接口 down 按接口中断手册处理。
2. 上游接口 up：在上游设备上 ping 管理地址、查 ARP/MAC：
   - 华为/H3C：`ping <IP>`、`display arp | include <IP>`、`display mac-address <MAC>`
   - Cisco：`ping <IP>`、`show ip arp <IP>`、`show mac address-table address <MAC>`
   有 ARP 无 ping → 设备 CPU 过载或 ICMP 被限速；无 ARP → 二层断或设备挂死。
3. 设备是否重启过（恢复后看）：`sysUpTime{instance="<设备>"} / 100 < 3600`。
4. 现场或带外（Console、带外管理网）登录：看电源指示灯、`display device` / `show environment`、设备日志中断开前的最后记录。

## 处置
- 掉电/硬件故障：现场处理，切换到冗余设备。
- 管理路径问题：修复管理 VLAN/路由；如果是 ACL 拦截 ICMP，把 blackbox 源地址加入放行。
- 大面积不可达：先恢复共同上游，下游设备的告警会自动恢复（建议在 Alertmanager 配置以上游为源的抑制规则）。

## 恢复确认
`probe_success{job="blackbox-icmp"} == 1` 持续 5 分钟，`up{job="snmp"}` 恢复为 1，指标重新连续。

---

# Device unreachable

## Trigger
blackbox probe (usually ICMP) `probe_success{job="blackbox-icmp"} == 0` for 2 minutes.

## Device or path?
1. `count by (site) (probe_success{job="blackbox-icmp"} == 0)`: many devices in one site = check site uplink/core/carrier, not individual devices.
2. Compare with `up{job="snmp"}`: ping down but SNMP up = ICMP dropped by ACL/CoPP or different path; both down = device or management path offline.
3. Make sure blackbox itself is healthy (`up{job="blackbox-icmp"}`, other targets OK).
4. Rising RTT or intermittent loss before failure = congestion/degradation; abrupt stop = power, reboot or link cut.

## Steps
1. On the upstream device check the interface facing it (`ifOperStatus{ifAlias=~".*<name>.*"}`).
2. Upstream port up: ping and check ARP/MAC from upstream. ARP but no ping = overloaded CPU or ICMP rate-limit; no ARP = L2 break or hung device.
3. After recovery, check for a reboot: `sysUpTime / 100 < 3600`.
4. Console/out-of-band: PSU LEDs, `display device` / `show environment`, last log entries.

## Remediation
Fix power/hardware or fail over; fix management VLAN/routing or permit the blackbox source in ACLs; for site-wide outages fix the shared upstream first and use Alertmanager inhibition.

## Verify
`probe_success{job="blackbox-icmp"} == 1` for 5 minutes and SNMP collection back.
