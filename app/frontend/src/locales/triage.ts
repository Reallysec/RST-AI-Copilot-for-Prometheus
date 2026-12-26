// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 批量分诊页 + 分诊队列（数据源 Alertmanager）。处置状态的四个词在 `common.ts`。 */
export type TriageKey =
  | 'title'
  | 'syncScopeStatus'
  | 'okEscalated'
  | 'okEscalatedPushed'
  | 'errEscalate'
  | 'handoffReceived'
  | 'errRequest'
  | 'promptSaveNote'
  | 'okSaved'
  | 'errSave'
  | 'secSubmit'
  | 'cardSubmitTitle'
  | 'includeSilenced'
  | 'switchToAm'
  | 'advanced'
  | 'fieldMaxAlerts'
  | 'fieldMaxClusters'
  | 'start'
  | 'running'
  | 'secResult'
  | 'ragUsed'
  | 'degradedFallback'
  | 'truncatedClusters'
  | 'truncatedAlerts'
  | 'sevMix'
  | 'centerClusters'
  | 'sevMixEmpty'
  | 'saveRun'
  | 'exportCsv'
  | 'countAll'
  | 'countFiltered'
  | 'filterBySeverity'
  | 'sevAll'
  | 'sevOption'
  | 'filterByStatus'
  | 'statusAll'
  | 'noMatchingClusters'
  | 'kpiTotalLabel'
  | 'kpiTotal'
  | 'kpiScoredLabel'
  | 'kpiScored'
  | 'kpiEscalateLabel'
  | 'kpiCritical'
  | 'likelyFp'
  | 'dispositionLabel'
  | 'colSeverity'
  | 'colIntent'
  | 'colCount'
  | 'colSpan'
  | 'colActions'
  | 'queueTitle'
  | 'bulkSelected'
  | 'clearSelection'
  | 'recommendation'
  | 'notScored'
  | 'runbook'
  | 'alertSummary'
  | 'devicesLabel'
  | 'moreDevices'
  | 'suggestEscalate'
  | 'noiseLabel'
  | 'alertIdsLabel'
  | 'alertsN'
  | 'clustersN'
  | 'addToCompareTitle'
  | 'compare'
  | 'investigateTitle'
  | 'investigate'
  | 'silence'
  | 'silenceTitle'
  | 'loadingLine'
  | 'loadingSlowHint'
  | 'secCompare'
  | 'compareHeading'
  | 'clearCompare'
  | 'removeFromCompare'
  | 'pastRuns'
  | 'errLoadRuns'
  | 'loadFailed'
  | 'noSavedRuns'
  | 'noNote'

export const triageCopy: Bundle<TriageKey> = {
  zh: {
    title: '批量分诊',
    syncScopeStatus: '处置状态',
    okEscalated: '已升级并记入审计',
    okEscalatedPushed: '已升级，分诊结论已推送到 {n} 个渠道',
    errEscalate: '升级记录失败：{err}',
    handoffReceived: '已接收 {n} 条告警',
    errRequest: '请求失败',
    promptSaveNote: '给这次分诊加个备注（可选）',
    okSaved: '已保存到服务端 · 全队可见',
    errSave: '保存失败',
    secSubmit: '分诊范围',
    cardSubmitTitle: '分诊范围',
    includeSilenced: '包含已静默的告警',
    switchToAm: '改为分诊 Alertmanager 当前告警',
    advanced: '高级',
    fieldMaxAlerts: '最多分诊条数',
    fieldMaxClusters: '送模型评分的聚类上限',
    start: '开始分诊',
    running: '分诊中…',
    secResult: '分诊结果',
    ragUsed: '评分参考了 {n} 篇知识库文档',
    degradedFallback: 'AI 评分未完成，以下聚类按严重度和受影响设备数排序（没有 AI 建议）。可稍后重试。',
    truncatedClusters: '有 {n} 个聚类超出送模型评分的上限（{max}），排在后面且没有 AI 建议；可在「高级」里调高上限后重新分诊。',
    truncatedAlerts: '当前共有 {got} 条告警，只分诊了前 {max} 条。可在「高级」里调高「最多分诊条数」。',
    sevMix: '聚类严重度',
    centerClusters: '聚类',
    sevMixEmpty: '这次分诊没有聚类',
    saveRun: '保存此次分诊',
    exportCsv: '导出 CSV',
    countAll: '{n} 个聚类，按优先级排序',
    countFiltered: '{shown} / {total} 个聚类',
    filterBySeverity: '按严重度筛选',
    sevAll: '严重度：全部 {n}',
    sevOption: '{name} {n}',
    filterByStatus: '按处置状态筛选',
    statusAll: '处置：全部',
    noMatchingClusters: '没有符合条件的聚类。',
    kpiTotalLabel: '聚成 {n} 组',
    kpiTotal: '告警总数',
    kpiScoredLabel: '共 {n} 组',
    kpiScored: '已评分',
    kpiEscalateLabel: '建议升级 {n} 组',
    kpiCritical: '严重聚类',
    likelyFp: '疑似误报 / 噪声',
    dispositionLabel: '处置',
    colSeverity: '严重度',
    colIntent: '告警 / 设备',
    colCount: '告警数',
    colSpan: '时间跨度',
    colActions: '操作',
    queueTitle: '分诊队列',
    bulkSelected: '已选 {n} 个聚类',
    clearSelection: '清除选择',
    recommendation: '处置建议',
    notScored: '没有 AI 建议（未评分）',
    runbook: '运行手册',
    alertSummary: '告警摘要',
    devicesLabel: '受影响设备（{n}）',
    moreDevices: '等 {n} 台',
    suggestEscalate: '建议升级',
    noiseLabel: '抖动与降噪（这台设备）',
    alertIdsLabel: '告警指纹（{n}）',
    alertsN: '{n} 条告警',
    clustersN: '{n} 个聚类',
    addToCompareTitle: '加入底部并排对比',
    compare: '对比',
    investigateTitle: '对这组告警的第一台设备做根因调查',
    investigate: '深入调查',
    silence: '静默',
    silenceTitle: '对这组告警涉及的设备建一条静默',
    loadingLine: 'AI 正在分诊… 已运行 {secs}s',
    loadingSlowHint: ' · 聚类较多时偏慢，可在「高级」里降低送模型评分的聚类上限',
    secCompare: '并排对比',
    compareHeading: '并排对比 · {n}',
    clearCompare: '清空对比',
    removeFromCompare: '移出对比',
    pastRuns: '历史分诊',
    errLoadRuns: '加载失败',
    loadFailed: '加载失败：{err}',
    noSavedRuns: '还没有保存的分诊',
    noNote: '（无备注）',
  },
  en: {
    title: 'Batch triage',
    syncScopeStatus: 'dispositions',
    okEscalated: 'Escalated and recorded in the audit log',
    okEscalatedPushed: 'Escalated; the triage finding went to {n} channels',
    errEscalate: 'Recording the escalation failed: {err}',
    handoffReceived: '{n} alerts received',
    errRequest: 'Request failed',
    promptSaveNote: 'Add a note to this triage run (optional)',
    okSaved: 'Saved on the server · visible to the team',
    errSave: 'Save failed',
    secSubmit: 'Triage scope',
    cardSubmitTitle: 'Triage scope',
    includeSilenced: 'Include silenced alerts',
    switchToAm: 'Triage what Alertmanager holds now instead',
    advanced: 'Advanced',
    fieldMaxAlerts: 'Max alerts to triage',
    fieldMaxClusters: 'Max clusters sent for AI scoring',
    start: 'Start triage',
    running: 'Triaging…',
    secResult: 'Triage result',
    ragUsed: 'Scoring drew on {n} knowledge-base documents',
    degradedFallback: 'AI scoring did not finish; clusters below are ranked by severity and affected-device count (no AI advice). Retry later.',
    truncatedClusters: '{n} clusters exceeded the AI scoring cap ({max}); they rank last with no AI advice. Raise the cap under Advanced and run again.',
    truncatedAlerts: '{got} alerts are firing; only the first {max} were triaged. Raise “Max alerts to triage” under Advanced.',
    sevMix: 'Cluster severity',
    centerClusters: 'clusters',
    sevMixEmpty: 'This run produced no clusters',
    saveRun: 'Save this run',
    exportCsv: 'Export CSV',
    countAll: '{n} clusters, by priority',
    countFiltered: '{shown} / {total} clusters',
    filterBySeverity: 'Filter by severity',
    sevAll: 'Severity: all {n}',
    sevOption: '{name} {n}',
    filterByStatus: 'Filter by disposition',
    statusAll: 'Disposition: all',
    noMatchingClusters: 'No matching clusters.',
    kpiTotalLabel: 'in {n} clusters',
    kpiTotal: 'Alerts',
    kpiScoredLabel: 'of {n} clusters',
    kpiScored: 'Scored',
    kpiEscalateLabel: '{n} suggested for escalation',
    kpiCritical: 'Critical clusters',
    likelyFp: 'Likely false positive / noise',
    dispositionLabel: 'Disposition',
    colSeverity: 'Severity',
    colIntent: 'Alert / devices',
    colCount: 'Alerts',
    colSpan: 'Time span',
    colActions: 'Actions',
    queueTitle: 'Triage queue',
    bulkSelected: '{n} clusters selected',
    clearSelection: 'Clear selection',
    recommendation: 'Recommendation',
    notScored: 'No AI advice (not scored)',
    runbook: 'Runbook',
    alertSummary: 'Alert summary',
    devicesLabel: 'Affected devices ({n})',
    moreDevices: '+{n} more',
    suggestEscalate: 'Escalate',
    noiseLabel: 'Flapping and noise (this device)',
    alertIdsLabel: 'Alert fingerprints ({n})',
    alertsN: '{n} alerts',
    clustersN: '{n} clusters',
    addToCompareTitle: 'Add to the side-by-side tray below',
    compare: 'Compare',
    investigateTitle: 'Investigate the root cause on this cluster’s first device',
    investigate: 'Investigate',
    silence: 'Silence',
    silenceTitle: 'Create a silence for the devices in this cluster',
    loadingLine: 'AI is triaging… {secs}s elapsed',
    loadingSlowHint: ' · many clusters are slow; lower the AI scoring cap under Advanced',
    secCompare: 'Side by side',
    compareHeading: 'Side by side · {n}',
    clearCompare: 'Clear',
    removeFromCompare: 'Remove from comparison',
    pastRuns: 'Past runs',
    errLoadRuns: 'Load failed',
    loadFailed: 'Load failed: {err}',
    noSavedRuns: 'No saved triage runs yet',
    noNote: '(no note)',
  },
}
