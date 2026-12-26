---
id: snmp_scrape_failed
alerts: [SnmpScrapeFailed]
title_zh: SNMP 采集失败
title_en: SNMP collection failing
tags: [collection, snmp, monitoring]
---

# SNMP 采集失败

## 触发条件
`up{job="snmp"} == 0` 持续 5 分钟，且设备 ping 得通（ping 不通时只报设备不可达）。

## 影响
这台设备的所有指标断档，它的接口、CPU、温度等告警全部失效——这是监控盲区，不能忽略。

## 排查步骤
1. 看 snmp_exporter 返回的错误：在浏览器或 curl 访问
   `http://<snmp_exporter>:9116/snmp?target=<设备IP>&module=if_mib&auth=<认证名>`
   - `request timeout`：设备不响应（ACL、团体字/用户错、SNMP 未开、UDP 161 被拦、设备 CPU 太高）
   - `unknown auth` / `unknown module`：Prometheus 配置里的 auth/module 名与 snmp.yml 不一致
   - `authorizationError` / `wrong digest`：SNMPv3 用户名、认证/加密算法或密码不匹配
2. 是单台还是一批：`count by (job) (up{job="snmp"} == 0)`。一批同时失败：先查 snmp_exporter 本身（exporter 自身的 `up`、`snmp_request_errors_total`、进程日志）和它到设备网段的路由/防火墙。
3. 从 snmp_exporter 所在主机手工测试：
   `snmpget -v2c -c <团体字> <设备IP> 1.3.6.1.2.1.1.3.0`
   `snmpget -v3 -l authPriv -u <用户> -a SHA -A <认证密码> -x AES -X <加密密码> <设备IP> 1.3.6.1.2.1.1.3.0`
4. 查设备上的 SNMP 配置和 ACL：
   - 华为：`display snmp-agent sys-info`、`display snmp-agent community`、`display acl <编号>`；`display snmp-agent statistics` 看是否收到请求
   - H3C：`display snmp-agent sys-info`、`display snmp-agent statistics`
   - Cisco：`show snmp`、`show snmp community`、`show access-lists`
   - Juniper：`show snmp statistics`、`show configuration snmp`
   - FortiGate：`config system snmp community` 中 hosts 是否包含 exporter 地址，且接口 allowaccess 含 snmp
   设备统计里「收到的包」在增长但没有响应 → ACL/视图限制；没有增长 → 包没到设备（中间防火墙拦了 UDP 161）。
5. 最近有没有改动：设备换了团体字/SNMPv3 密码、设备替换了新硬件没配 SNMP、exporter 的 snmp.yml 重新生成过。

## 处置
修正团体字/v3 凭据或 ACL，放行 exporter 到设备的 UDP 161，修正 Prometheus 里的 auth/module 名。

## 恢复确认
`up{job="snmp", instance="<设备>"} == 1`，`snmp_scrape_duration_seconds` 正常，指标恢复连续。

---

# SNMP collection failing

## Trigger
`up{job="snmp"} == 0` for 5 minutes while the device still answers ping.

## Impact
All metrics and alerts for the device are blind. Do not ignore.

## Steps
1. Query the exporter directly: `http://<exporter>:9116/snmp?target=<ip>&module=if_mib&auth=<auth>`. `request timeout` = device not answering (ACL, credentials, SNMP disabled, UDP 161 blocked, busy CPU); `unknown auth/module` = Prometheus config vs snmp.yml mismatch; `authorizationError`/`wrong digest` = SNMPv3 mismatch.
2. Many targets failing together = check the exporter itself and its path to those subnets.
3. Test from the exporter host with `snmpget` (v2c or v3).
4. Device side: Huawei/H3C `display snmp-agent statistics`; Cisco `show snmp`; Juniper `show snmp statistics`; FortiGate SNMP community hosts and interface allowaccess. Requests counted but no responses = ACL/view; not counted = packets never arrive.
5. Recent changes: rotated credentials, replaced hardware, regenerated snmp.yml.

## Remediation
Fix credentials, ACLs, firewall rules for UDP 161, or auth/module names.

## Verify
`up == 1` and metrics continuous again.
