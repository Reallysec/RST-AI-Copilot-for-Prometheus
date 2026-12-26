// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 网络运维报表页。样板见 `shell.ts` 开头。 */
export type ReportsKey =
  | 'title'
  | 'secPeriod'
  | 'periodDaily'
  | 'periodWeekly'
  | 'periodMonthly'
  | 'regenerate'
  | 'emptyPick'
  | 'generating'
  | 'incomplete'
  | 'kpiAlerts'
  | 'kpiAlertsHint'
  | 'kpiReach'
  | 'kpiReachHint'
  | 'kpiPeak'
  | 'kpiCapacity'
  | 'kpiCapacityHint'
  | 'secAlerts'
  | 'firingNow'
  | 'firingNowUnknown'
  | 'colAlert'
  | 'colCount'
  | 'colSeverity'
  | 'colDevice'
  | 'colInterface'
  | 'colDesc'
  | 'colPeak'
  | 'colAvg'
  | 'colPackets'
  | 'colReach'
  | 'colSnmp'
  | 'colNow'
  | 'colPredicted'
  | 'secLinks'
  | 'secErrors'
  | 'errorsTitle'
  | 'discardsTitle'
  | 'secAvailability'
  | 'availabilityAllGood'
  | 'secCapacity'
  | 'capacityFirewalls'
  | 'insufficientData'
  | 'kpiCapacityLocked'
  | 'capacityDescForecast'
  | 'capacityLocked'
  | 'capacityDevices'
  | 'colEta'
  | 'colMetric'
  | 'colThreshold'
  | 'etaDays'
  | 'secFindings'
  | 'noData'
  | 'sevCritical'
  | 'sevWarning'
  | 'secFullReport'
  | 'downloadMd'
  | 'downloadJson'
  | 'secSchedule'
  | 'scheduleDesc'
  | 'scheduleLocked'
  | 'secHistory'
  | 'historyEmpty'
  | 'sourceManual'
  | 'sourceScheduled'
  | 'healthPromDown'
  | 'view'
  | 'hide'
  | 'loadFailed'

export const reportsCopy = {
  zh: {
    title: '网络运维报表',
    secPeriod: '报表周期',
    periodDaily: '日报',
    periodWeekly: '周报',
    periodMonthly: '月报',
    regenerate: '重新生成',
    emptyPick: '选一个周期或时间区间生成报表：告警概况、TOP 利用率链路、错包/丢包、设备可用率、容量风险和 AI 调查结论摘要。生成的报表自动归档在下方。',
    generating: '正在从 Prometheus 汇总…',
    incomplete: '报表数据不完整，以下数据源获取失败：',
    kpiAlerts: '告警触发',
    kpiAlertsHint: '严重 {critical} · 警告 {warning}',
    kpiReach: '设备可达率',
    kpiReachHint: 'SNMP 采集成功率 {snmp}',
    kpiPeak: '最高链路峰值',
    kpiCapacity: '容量风险',
    kpiCapacityHint: '{days} 天内预测超过阈值的对象',
    secAlerts: '告警概况',
    firingNow: '当前未恢复：严重 {critical} · 警告 {warning}',
    firingNowUnknown: '当前未恢复：Alertmanager 不可达',
    colAlert: '告警',
    colCount: '次数',
    colSeverity: '严重度',
    colDevice: '设备',
    colInterface: '接口',
    colDesc: '描述',
    colPeak: '峰值',
    colAvg: '平均',
    colPackets: '包数',
    colReach: '可达率',
    colSnmp: 'SNMP 采集',
    colNow: '当前',
    colPredicted: '预测',
    insufficientData: '数据不足',
    kpiCapacityLocked: '容量预测需要企业版',
    secLinks: 'TOP 利用率链路',
    secErrors: '错包 / 丢包',
    errorsTitle: '错包',
    discardsTitle: '丢包',
    secAvailability: '设备可用率',
    availabilityAllGood: '本周期所有设备可达率和采集成功率均为 100%。',
    secCapacity: '容量风险',
    capacityFirewalls: '防火墙会话',
    capacityDescForecast: '按本报表周期（近 {fit} 天）拟合趋势，外推 {days} 天，将到达阈值的对象排在前面；历史数据不足拟合窗口的对象不出预测。',
    capacityLocked: '这里是当前利用率。容量预测是企业版功能。',
    capacityDevices: '设备资源',
    colEta: '预计到达',
    colMetric: '指标',
    colThreshold: '阈值',
    etaDays: '{days} 天',
    secFindings: 'AI 调查结论摘要',
    noData: '本周期无数据。',
    sevCritical: '严重',
    sevWarning: '警告',
    secFullReport: '完整报表（Markdown）',
    downloadMd: '下载 Markdown',
    downloadJson: '下载 JSON',
    secSchedule: '定时生成',
    scheduleDesc: '到点自动生成并归档，推送给在「对外通道」订阅了该周期的目标。',
    scheduleLocked: '定时生成和推送报表是企业版功能。在本页手动生成报表不受影响。',
    secHistory: '历史报表',
    historyEmpty: '还没有归档的报表。',
    sourceManual: '手动',
    sourceScheduled: '定时',
    healthPromDown: 'Prometheus 不可达',
    view: '查看',
    hide: '收起',
    loadFailed: '加载失败',
  },
  en: {
    title: 'Network reports',
    secPeriod: 'Report period',
    periodDaily: 'Daily',
    periodWeekly: 'Weekly',
    periodMonthly: 'Monthly',
    regenerate: 'Regenerate',
    emptyPick: 'Pick a period or a time range to generate a report: alert overview, busiest links, errors and discards, device availability, capacity risk and a summary of AI findings. Every report is archived below.',
    generating: 'Aggregating from Prometheus…',
    incomplete: 'This report is incomplete. These sources could not be fetched:',
    kpiAlerts: 'Alerts fired',
    kpiAlertsHint: 'critical {critical} · warning {warning}',
    kpiReach: 'Device reachability',
    kpiReachHint: 'SNMP collection success {snmp}',
    kpiPeak: 'Busiest link peak',
    kpiCapacity: 'Capacity risks',
    kpiCapacityHint: 'objects predicted over threshold within {days} days',
    secAlerts: 'Alert overview',
    firingNow: 'Still firing: critical {critical} · warning {warning}',
    firingNowUnknown: 'Still firing: Alertmanager unreachable',
    colAlert: 'Alert',
    colCount: 'Count',
    colSeverity: 'Severity',
    colDevice: 'Device',
    colInterface: 'Interface',
    colDesc: 'Description',
    colPeak: 'Peak',
    colAvg: 'Average',
    colPackets: 'Packets',
    colReach: 'Reachability',
    colSnmp: 'SNMP collection',
    colNow: 'Now',
    colPredicted: 'Predicted',
    insufficientData: 'Insufficient data',
    kpiCapacityLocked: 'Capacity forecast requires Enterprise',
    secLinks: 'Top link utilization',
    secErrors: 'Errors / discards',
    errorsTitle: 'Error packets',
    discardsTitle: 'Discarded packets',
    secAvailability: 'Device availability',
    availabilityAllGood: 'Every device was 100% reachable and collected in this period.',
    secCapacity: 'Capacity risk',
    capacityFirewalls: 'Firewall sessions',
    capacityDescForecast: 'Trend fitted over the report period (last {fit} d) and extrapolated {days} d; objects reaching their threshold come first. Objects with less history than the fit window get no forecast.',
    capacityLocked: 'This is current utilization. Capacity forecast is an Enterprise feature.',
    capacityDevices: 'Device resources',
    colEta: 'ETA',
    colMetric: 'Metric',
    colThreshold: 'Threshold',
    etaDays: '{days} d',
    secFindings: 'AI findings',
    noData: 'No data in this period.',
    sevCritical: 'Critical',
    sevWarning: 'Warning',
    secFullReport: 'Full report (Markdown)',
    downloadMd: 'Download Markdown',
    downloadJson: 'Download JSON',
    secSchedule: 'Scheduled generation',
    scheduleDesc: 'Generated and archived on schedule, then pushed to destinations subscribed to that period under Outbound channels.',
    scheduleLocked: 'Generating and sending reports on a schedule is an Enterprise feature. You can still generate reports on this page.',
    secHistory: 'Report history',
    historyEmpty: 'No archived reports yet.',
    sourceManual: 'manual',
    sourceScheduled: 'scheduled',
    healthPromDown: 'Prometheus unreachable',
    view: 'View',
    hide: 'Hide',
    loadFailed: 'Could not load',
  },
} satisfies Bundle<ReportsKey>
