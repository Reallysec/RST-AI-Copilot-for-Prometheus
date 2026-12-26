// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 实时告警页（数据源 Alertmanager）。严重度和处置状态不在这里 —— 它们在 `common.ts`。 */
export type AlertsKey =
  | 'title'
  | 'range1h'
  | 'range6h'
  | 'range24h'
  | 'range7d'
  | 'errLoad'
  | 'errLoadMore'
  | 'syncScopeStatus'
  | 'markedToast'
  | 'undo'
  | 'secOverview'
  | 'secSummary'
  | 'secFeed'
  | 'chartRate'
  | 'unitAlerts'
  | 'statsError'
  | 'noAlertsInWindow'
  | 'statsErrorDonut'
  | 'severityMix'
  | 'centerAlerts'
  | 'kpiAlertsUnit'
  | 'kpiNoisiest'
  | 'feedTitle'
  | 'sumTotalDesc'
  | 'sumCriticalDesc'
  | 'sumOpenDesc'
  | 'showClosed'
  | 'showClosedCount'
  | 'picked'
  | 'markHandled'
  | 'markFp'
  | 'markOpen'
  | 'clearSelection'
  | 'allClosed'
  | 'noAlertsYet'
  | 'noAlertsFiltered'
  | 'clearFilters'
  | 'noHistory'
  | 'newAlerts'
  | 'noMore'
  | 'filterSeverity'
  | 'filterState'
  | 'filterAll'
  | 'stateOpen'
  | 'stateActive'
  | 'stateSuppressed'
  | 'stateResolved'
  | 'searchPlaceholder'
  | 'clearSearch'
  | 'views'
  | 'deleteView'
  | 'viewNamePlaceholder'
  | 'saveView'
  | 'countAlerts'
  | 'group'
  | 'paused'
  | 'pausedOffTop'
  | 'live'
  | 'resume'
  | 'pause'
  | 'sseConnected'
  | 'sseDisconnected'
  | 'liveShort'
  | 'reconnecting'
  | 'selectAlert'
  | 'collapseGroup'
  | 'expandGroup'
  | 'dispoAria'
  | 'syncTitle'
  | 'syncEvery'
  | 'syncNotConfigured'
  | 'syncLastOk'
  | 'syncError'
  | 'rowSummary'
  | 'rowDescription'
  | 'rowDevice'
  | 'rowState'
  | 'rowStarts'
  | 'rowResolved'
  | 'rowSilencedBy'
  | 'rowFingerprint'
  | 'rowRunbook'
  | 'rowExpr'
  | 'rowLabels'
  | 'investigateTitle'
  | 'investigate'
  | 'sendToTriageTitle'
  | 'sendToTriage'
  | 'triageSourceNote'
  | 'silence'
  | 'silenceTitle'
  | 'openGrafana'
  | 'grafanaUnavailable'
  | 'copyFingerprint'

export const alertsCopy: Bundle<AlertsKey> = {
  zh: {
    title: '实时告警',
    range1h: '近 1 小时',
    range6h: '近 6 小时',
    range24h: '近 24 小时',
    range7d: '近 7 天',
    errLoad: '加载告警失败',
    errLoadMore: '加载更多告警失败',
    syncScopeStatus: '告警处置状态',
    markedToast: '已将 {n} 条告警标记为「{status}」',
    undo: '撤销',
    secOverview: '概览',
    secSummary: '摘要',
    secFeed: '告警流',
    chartRate: '告警速率',
    unitAlerts: '条',
    statsError: '概览算不出来：{err}',
    noAlertsInWindow: '这个时间窗里没有告警',
    statsErrorDonut: '概览算不出来，下面的告警流不受影响',
    severityMix: '严重度分布',
    centerAlerts: '告警',
    kpiAlertsUnit: '条',
    kpiNoisiest: '告警最多的规则',
    feedTitle: '告警流',
    sumTotalDesc: '{range}内触发的告警',
    sumCriticalDesc: '严重级别',
    sumOpenDesc: '仍未恢复',
    showClosed: '显示已处置 / 误报',
    showClosedCount: '显示已处置 / 误报（{n}）',
    picked: '已选 {n} 条',
    markHandled: '标记已处置',
    markFp: '标记误报',
    markOpen: '恢复未处置',
    clearSelection: '清除选择',
    allClosed: '已加载的 {n} 条告警都已处置 / 标记误报。',
    noAlertsYet: '没有符合条件的告警。确认 Alertmanager 地址已在「设置」里配置，且 Prometheus 已加载告警规则（「告警规则」页可一键安装网络规则包）。',
    noAlertsFiltered: '当前筛选下没有告警。',
    clearFilters: '清除筛选',
    noHistory: '未配置数据库：这里只显示 Alertmanager 当前的告警，没有历史、不能翻页。',
    newAlerts: '{n} 条新告警',
    noMore: '没有更多了',
    filterSeverity: '严重度',
    filterState: '状态',
    filterAll: '全部',
    stateOpen: '未恢复',
    stateActive: '触发中',
    stateSuppressed: '已静默 / 抑制',
    stateResolved: '已恢复',
    searchPlaceholder: '告警名 / 设备 / 摘要…',
    clearSearch: '清空搜索',
    views: '视图',
    deleteView: '删除视图 {name}',
    viewNamePlaceholder: '视图名…',
    saveView: '保存当前',
    countAlerts: '共 {n} 条',
    group: '分组',
    paused: '已暂停',
    pausedOffTop: '离顶暂停中',
    live: '实时',
    resume: '继续',
    pause: '暂停',
    sseConnected: '实时推送已连接',
    sseDisconnected: '实时推送断开，自动重连中',
    liveShort: '实时',
    reconnecting: '断开重连中',
    selectAlert: '选择此告警',
    collapseGroup: '收起分组',
    expandGroup: '展开分组',
    dispoAria: '处置状态（团队共享）',
    syncTitle: 'Alertmanager 拉取：',
    syncEvery: '每 {n} 秒',
    syncNotConfigured: '未配置 Alertmanager',
    syncLastOk: '上次成功 {ts}',
    syncError: '最近一次拉取失败',
    rowSummary: '摘要',
    rowDescription: '描述',
    rowDevice: '设备',
    rowState: '状态',
    rowStarts: '开始时间',
    rowResolved: '恢复时间',
    rowSilencedBy: '静默 ID',
    rowFingerprint: '指纹',
    rowRunbook: '运行手册',
    rowExpr: '规则表达式',
    rowLabels: '标签',
    investigateTitle: '拉取这台设备的相关指标做根因调查',
    investigate: '深入调查',
    sendToTriageTitle: '把该告警送去批量分诊排优先级',
    sendToTriage: '送去分诊',
    triageSourceNote: '来自实时告警「{name}」',
    silence: '静默',
    silenceTitle: '按这条告警的标签建一条 Alertmanager 静默',
    openGrafana: '在 Grafana 打开',
    grafanaUnavailable: '未配置 GRAFANA_URL，或这条告警没有规则表达式',
    copyFingerprint: '复制指纹',
  },
  en: {
    title: 'Alerts',
    range1h: 'Last 1 hour',
    range6h: 'Last 6 hours',
    range24h: 'Last 24 hours',
    range7d: 'Last 7 days',
    errLoad: 'Loading alerts failed',
    errLoadMore: 'Loading more alerts failed',
    syncScopeStatus: 'alert dispositions',
    markedToast: 'Marked {n} alerts as “{status}”',
    undo: 'Undo',
    secOverview: 'Overview',
    secSummary: 'Summary',
    secFeed: 'Alert feed',
    chartRate: 'Alert rate',
    unitAlerts: 'alerts',
    statsError: 'The overview could not be computed: {err}',
    noAlertsInWindow: 'No alerts in this window',
    statsErrorDonut: 'The overview could not be computed; the feed below is unaffected',
    severityMix: 'Severity mix',
    centerAlerts: 'alerts',
    kpiAlertsUnit: 'alerts',
    kpiNoisiest: 'Noisiest rule',
    feedTitle: 'Alert feed',
    sumTotalDesc: 'Alerts fired in the {range}',
    sumCriticalDesc: 'Critical',
    sumOpenDesc: 'Not yet resolved',
    showClosed: 'Show handled / false positives',
    showClosedCount: 'Show handled / false positives ({n})',
    picked: '{n} selected',
    markHandled: 'Mark handled',
    markFp: 'Mark false positive',
    markOpen: 'Reopen',
    clearSelection: 'Clear selection',
    allClosed: 'All {n} loaded alerts are handled or marked false positive.',
    noAlertsYet: 'No matching alerts. Check the Alertmanager address under Settings and that Prometheus has alerting rules loaded (the Alert rules page installs the network rule pack in one click).',
    noAlertsFiltered: 'No alerts match the current filters.',
    clearFilters: 'Clear filters',
    noHistory: 'No database configured: this shows only what Alertmanager holds now — no history, no paging.',
    newAlerts: '{n} new alerts',
    noMore: 'No more',
    filterSeverity: 'Severity',
    filterState: 'State',
    filterAll: 'All',
    stateOpen: 'Unresolved',
    stateActive: 'Firing',
    stateSuppressed: 'Silenced / inhibited',
    stateResolved: 'Resolved',
    searchPlaceholder: 'Alert / device / summary…',
    clearSearch: 'Clear search',
    views: 'Views',
    deleteView: 'Delete view {name}',
    viewNamePlaceholder: 'View name…',
    saveView: 'Save current',
    countAlerts: '{n} total',
    group: 'Group',
    paused: 'Paused',
    pausedOffTop: 'Paused (scrolled away)',
    live: 'Live',
    resume: 'Resume',
    pause: 'Pause',
    sseConnected: 'Live stream connected',
    sseDisconnected: 'Live stream disconnected, reconnecting',
    liveShort: 'Live',
    reconnecting: 'Reconnecting',
    selectAlert: 'Select this alert',
    collapseGroup: 'Collapse group',
    expandGroup: 'Expand group',
    dispoAria: 'Disposition (shared with the team)',
    syncTitle: 'Alertmanager polling:',
    syncEvery: 'every {n} s',
    syncNotConfigured: 'Alertmanager not configured',
    syncLastOk: 'last success {ts}',
    syncError: 'last poll failed',
    rowSummary: 'Summary',
    rowDescription: 'Description',
    rowDevice: 'Device',
    rowState: 'State',
    rowStarts: 'Started',
    rowResolved: 'Resolved',
    rowSilencedBy: 'Silence IDs',
    rowFingerprint: 'Fingerprint',
    rowRunbook: 'Runbook',
    rowExpr: 'Rule expression',
    rowLabels: 'Labels',
    investigateTitle: 'Pull this device’s related metrics and investigate the root cause',
    investigate: 'Investigate',
    sendToTriageTitle: 'Send this alert to batch triage for prioritising',
    sendToTriage: 'Send to triage',
    triageSourceNote: 'From the alert “{name}”',
    silence: 'Silence',
    silenceTitle: 'Create an Alertmanager silence from this alert’s labels',
    openGrafana: 'Open in Grafana',
    grafanaUnavailable: 'GRAFANA_URL is not set, or this alert carries no rule expression',
    copyFingerprint: 'Copy fingerprint',
  },
}
