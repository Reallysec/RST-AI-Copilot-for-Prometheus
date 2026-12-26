---
id: device_memory_high
alerts: [NetworkDeviceMemoryHigh]
title_zh: 设备内存利用率过高
title_en: High device memory usage
tags: [device, memory]
---

# 设备内存利用率过高

## 触发条件
`network:device_memory_usage:max_percent > 90` 持续 15 分钟。

## 排查步骤
1. 判断是缓慢增长（泄漏）还是突然升高（表项暴涨）：
   `max_over_time(network:device_memory_usage:max_percent{instance="<设备>"}[7d])`
   `deriv(network:device_memory_usage:max_percent{instance="<设备>"}[3d]) * 86400`（每天增长百分点）
   每天稳定增长几个百分点、重启后归零再涨 → 软件内存泄漏；某个时间点跳升 → 路由表/MAC 表/会话表突增。
2. 用 predict_linear 估算何时耗尽：
   `predict_linear(network:device_memory_usage:max_percent{instance="<设备>"}[3d], 7 * 86400)`
3. 登录查内存占用：
   - 华为：`display memory-usage`、`display diagnostic-information` 中的内存部分
   - H3C：`display memory`、`display process memory`
   - Cisco：`show processes memory sorted`、`show memory statistics`；IOS-XE `show platform resources`
   - Juniper：`show system memory`、`show chassis routing-engine`
   - FortiGate：`diagnose hardware sysinfo memory`、`get system performance status`；超过约 88% 会进入 conserve mode，`diagnose hardware sysinfo conserve` 查看
4. 表项是否暴涨：全量 BGP 路由被误引入（`display bgp routing-table statistics` / `show ip bgp summary`）、MAC 表被刷（MAC 漂移/攻击）、防火墙会话数暴涨（看 `network:firewall_sessions:current`）。

## 处置
- 泄漏：对照厂商 bug 库确认，计划窗口重启（双主控先倒换）并升级到修复版本。
- 表项暴涨：加路由过滤/最大前缀限制（`peer x route-limit` / `maximum-prefix`），MAC 限制，防火墙会话老化时间调整。
- FortiGate conserve mode：关闭不必要的 UTM 特性，降低会话老化时间。

## 恢复确认
内存回到 80% 以下，且 3 天趋势平稳。

---

# High device memory usage

## Trigger
`network:device_memory_usage:max_percent > 90` for 15 minutes.

## Steps
1. Slow climb (leak) or step change (table explosion)? Look at 7 days and `deriv(...[3d]) * 86400`. A daily climb that resets on reboot = leak.
2. Forecast exhaustion with `predict_linear(...[3d], 7*86400)`.
3. On the device: Huawei `display memory-usage`; H3C `display process memory`; Cisco `show processes memory sorted`; Juniper `show system memory`; FortiGate `diagnose hardware sysinfo memory` (conserve mode above ~88%).
4. Table growth: leaked full BGP table, MAC flooding, firewall session explosion.

## Remediation
Leak: confirm in vendor bug database, reboot in a window (switch over dual supervisors first) and upgrade. Tables: prefix limits/filters, MAC limits, session timeouts. FortiGate: disable unneeded UTM features.

## Verify
Below 80% with a flat 3-day trend.
