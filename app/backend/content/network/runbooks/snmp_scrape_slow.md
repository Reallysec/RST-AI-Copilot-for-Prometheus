---
id: snmp_scrape_slow
alerts: [SnmpScrapeSlow]
title_zh: SNMP 采集耗时接近超时
title_en: SNMP collection close to timeout
tags: [collection, snmp, monitoring, performance]
---

# SNMP 采集耗时接近超时

## 触发条件
`snmp_scrape_duration_seconds > 8` 持续 15 分钟（8 秒是默认 scrape_timeout 10 秒的 80%；如果 snmp 任务的 scrape_timeout 调过，阈值按 80% 同步调整）。

## 影响
再慢一点就会超时变成采集失败；同时采集间隔内的数据点可能不完整。

## 排查步骤
1. 看是哪个模块慢、返回了多少数据：
   `snmp_scrape_duration_seconds{instance="<设备>"}`、`snmp_scrape_pdus_returned{instance="<设备>"}`、`snmp_scrape_packets_retried{instance="<设备>"}`
   - PDU 数很大（几万）：表太大，常见于大型框式设备的接口表、ARP/路由表、LLDP 表；
   - 重传多：网络丢包或设备响应慢；
   - PDU 不多、无重传但仍慢：设备 SNMP 进程慢（CPU 高或 SNMP 优先级低）。
2. 看设备 CPU 是否同时升高：`network:device_cpu_usage:max_percent{instance="<设备>"}`。
3. 看趋势：`max_over_time(snmp_scrape_duration_seconds{instance="<设备>"}[7d])`。是逐渐变慢（接口/子接口越加越多）还是突然变慢（设备升级、CPU 事件）。
4. 设备侧：华为 `display snmp-agent statistics`；Cisco `show snmp statistics`、`show processes cpu | include SNMP`。

## 处置
- 表太大：把大表拆成独立模块、单独的 job 用更长间隔（如 5 分钟）采集；在 generator.yml 里只 walk 需要的列；
- 调大 generator 的 `max_repetitions`（如 25→50），减少往返次数（部分老设备不支持大值）；
- 提高该 job 的 `scrape_timeout`（不能超过 scrape_interval）；
- 网络丢包：查 exporter 到设备的路径；
- 设备 SNMP 进程慢：降低采集频率，避免多套监控系统同时轮询同一设备。

## 恢复确认
采集耗时稳定在超时的 50% 以下，无重传。

---

# SNMP collection close to timeout

## Trigger
`snmp_scrape_duration_seconds > 8` for 15 minutes (80% of the default 10s scrape_timeout; scale if the job's timeout differs).

## Steps
1. Check `snmp_scrape_pdus_returned` (huge tables), `snmp_scrape_packets_retried` (loss or slow agent); few PDUs and no retries but still slow = slow SNMP agent.
2. Correlate with device CPU.
3. Gradual slowdown (growing interface count) vs sudden (upgrade, CPU event) over 7 days.
4. Device side: Huawei `display snmp-agent statistics`; Cisco `show snmp statistics`.

## Remediation
Split large tables into separate modules/jobs with longer intervals and walk only needed columns; raise `max_repetitions`; raise scrape_timeout (below the interval); fix path loss; avoid several monitoring systems polling the same device.

## Verify
Scrape time below 50% of the timeout with no retries.
