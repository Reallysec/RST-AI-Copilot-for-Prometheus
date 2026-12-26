// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 调用审计页。样板见 `shell.ts` 开头。 */
export type AuditKey =
  | 'title'
  | 'range1h'
  | 'range24h'
  | 'range7d'
  | 'kpiCalls'
  | 'kpiCallsUnit'
  | 'kpiFailed'
  | 'kpiLatency'
  | 'secOverview'
  | 'chartVolume'
  | 'unitCalls'
  | 'auditOff'
  | 'noCallsInWindow'
  | 'actionMix'
  | 'centerCalls'
  | 'secEvents'
  | 'gridEmptyOn'
  | 'cardEventsTitle'
  | 'auditOffTitle'
  | 'auditOffBody'
  | 'auditOffAction'
  | 'paginationInfo'
  | 'colTime'
  | 'colAction'
  | 'colOutcome'
  | 'colUser'
  | 'colTarget'
  | 'colDuration'
  | 'viewDetail'
  | 'actionAll'
  | 'outcomeAll'
  | 'outcomeSuccess'
  | 'outcomeFailed'
  | 'userPlaceholder'
  | 'filters'
  | 'clearFilters'
  | 'filterAction'
  | 'filterOutcome'
  | 'filterUser'
  | 'filterIndex'
  | 'exportCsv'
  | 'userAria'
  | 'clearUser'
  | 'indexPlaceholder'
  | 'querying'
  | 'query'
  | 'detailTitle'
  | 'hideRawJson'
  | 'showRawJson'
  | 'copyJson'
  // 后端 action 名的页面说法（名字定义在 backend/audit_actions.py）
  | 'actGenerate'
  | 'actExecute'
  | 'actExplainResult'
  | 'actExplainSeries'
  | 'actKbUpload'
  | 'actKbDelete'
  | 'actKbImportContentPack'
  | 'actInvestigateAlert'
  | 'actIncidentReport'
  | 'actLogin'
  | 'actLogout'
  | 'actEulaAccept'
  | 'actLicenseTermsAccept'
  | 'actPasswordChange'
  | 'actUserCreate'
  | 'actUserUpdate'
  | 'actUserDelete'
  | 'actLicenseActivate'
  | 'actLicenseDeactivate'
  | 'actLicenseReload'
  | 'actSettingsSave'
  | 'actDatasourceTest'
  | 'actLlmProvidersSave'
  | 'actEmbeddingSave'
  | 'actFailedCaseDelete'
  | 'actContentApply'
  | 'actContentRollback'
  | 'actReleaseStaged'
  | 'actTriageBatch'
  | 'actTriageEscalate'
  | 'actRuleGenerate'
  | 'actRuleDeploy'
  | 'actRuleRollback'
  | 'actSilenceCreate'
  | 'actRuleSubmit'
  | 'actRuleReject'
  | 'actRuleRemove'
  | 'actRulePackInstall'
  | 'actRulePackUninstall'
  | 'actRulePackToggle'
  | 'actAlertAck'
  | 'actStatePut'
  | 'actSilenceExpire'
  | 'actNetworkDeviceCreate'
  | 'actNetworkDeviceUpdate'
  | 'actNetworkDeviceDelete'
  | 'actNetworkInterfacePolicy'
  | 'actNetworkDiscover'
  | 'actNetworkInventoryImport'
  | 'actNetworkCapacitySet'
  | 'actNetworkCapacityDelete'
  | 'actPlatformCheckup'
  | 'actPlatformInterpret'
  | 'actReportGenerate'
  | 'actNotifySend'
  | 'actNotifyScheduleSave'
  | 'actNotifyTargetSave'
  | 'actNotifyTargetDelete'
  | 'actNotifyTargetTest'
  | 'actNotifySmtpSave'
  | 'actNotifyDeliveryRetry'
  | 'actExplainLog'
  | 'actFieldDict'

export const auditCopy = {
  zh: {
    title: '调用审计',

    range1h: '1 小时',
    range24h: '24 小时',
    range7d: '7 天',

    kpiCalls: '调用',
    kpiCallsUnit: '次',
    kpiFailed: '失败',
    kpiLatency: '耗时 P50 / P95',

    secOverview: '调用概览',
    chartVolume: '调用量',
    unitCalls: '次',
    auditOff: '审计未启用',
    noCallsInWindow: '这个时间窗里没有调用',
    actionMix: '动作分布',
    centerCalls: '调用',

    secEvents: '事件列表',
    gridEmptyOn: '审计已启用，但当前时间窗内没有事件。',
    cardEventsTitle: '事件列表',
    auditOffTitle: '审计未启用',
    auditOffBody: '审计需要数据库。配置了数据库时，在「通知 → 审计」里打开即可，不用重启。',
    auditOffAction: '去打开审计',
    paginationInfo: '{from} - {to} / 共 {count} 条',

    colTime: '时间',
    colAction: '动作',
    colOutcome: '结果',
    colUser: '用户',
    colTarget: '对象',
    colDuration: '耗时 (ms)',
    viewDetail: '查看详情',
    actionAll: 'action：全部',
    outcomeAll: 'outcome：全部',
    outcomeSuccess: '成功',
    outcomeFailed: '失败',
    userPlaceholder: 'user（精确）',
    filters: '筛选',
    clearFilters: '清除',
    filterAction: '动作',
    filterOutcome: '结果',
    filterUser: '用户',
    filterIndex: '对象',
    exportCsv: '导出 CSV',
    userAria: '按 user 过滤',
    clearUser: '清空 user',
    indexPlaceholder: '对象（全部）',
    querying: '查询中',
    query: '查询',

    detailTitle: '审计事件详情',
    hideRawJson: '收起完整 JSON',
    showRawJson: '查看完整 JSON',
    copyJson: '复制 JSON',

    actGenerate: '生成查询',
    actExecute: '执行查询',
    actExplainResult: '结果解读',
    actExplainSeries: '序列解读',
    actKbUpload: '知识库上传',
    actKbDelete: '知识库删除',
    actKbImportContentPack: '导入内容包手册',
    actInvestigateAlert: '告警调查',
    actIncidentReport: '故障报告',
    actLogin: '登录',
    actLogout: '退出登录',
    actEulaAccept: '同意 EULA',
    actLicenseTermsAccept: '同意商业许可协议',
    actPasswordChange: '修改密码',
    actUserCreate: '新建用户',
    actUserUpdate: '修改用户',
    actUserDelete: '删除用户',
    actLicenseActivate: '激活许可',
    actLicenseDeactivate: '停用许可',
    actLicenseReload: '重新加载许可',
    actSettingsSave: '保存设置',
    actDatasourceTest: '数据源连接测试',
    actLlmProvidersSave: '保存模型配置',
    actEmbeddingSave: '保存向量配置',
    actFailedCaseDelete: '删除失败案例',
    actContentApply: '内容包生效',
    actContentRollback: '内容包回滚',
    actReleaseStaged: '版本暂存',
    actTriageBatch: '批量分诊',
    actTriageEscalate: '告警升级',
    actRuleGenerate: '生成告警规则',
    actRuleDeploy: '部署告警规则',
    actRuleRollback: '回滚告警规则',
    actSilenceCreate: '新建静默',
    actRuleSubmit: '提交告警规则',
    actRuleReject: '驳回告警规则',
    actRuleRemove: '下线告警规则',
    actRulePackInstall: '安装规则包',
    actRulePackUninstall: '卸载规则包',
    actRulePackToggle: '启停规则包中的规则',
    actAlertAck: '确认告警',
    actStatePut: '更新处置状态',
    actSilenceExpire: '撤销静默',
    actNetworkDeviceCreate: '新增设备',
    actNetworkDeviceUpdate: '修改设备',
    actNetworkDeviceDelete: '删除设备',
    actNetworkInterfacePolicy: '设置接口告警口径',
    actNetworkDiscover: '自动发现设备',
    actNetworkInventoryImport: '导入设备台账',
    actNetworkCapacitySet: '设置会话上限',
    actNetworkCapacityDelete: '删除会话上限',
    actPlatformCheckup: '监控平台自检',
    actPlatformInterpret: '自检解读',
    actReportGenerate: '生成报表',
    actNotifySend: '发送通知',
    actNotifyScheduleSave: '保存报表排期',
    actNotifyTargetSave: '保存投递目标',
    actNotifyTargetDelete: '删除投递目标',
    actNotifyTargetTest: '测试投递目标',
    actNotifySmtpSave: '保存邮件服务器',
    actNotifyDeliveryRetry: '重投投递',
    actExplainLog: '解读（旧）',
    actFieldDict: '指标字典',
  },
  en: {
    title: 'Audit log',

    range1h: '1 hour',
    range24h: '24 hours',
    range7d: '7 days',

    kpiCalls: 'Calls',
    kpiCallsUnit: 'calls',
    kpiFailed: 'Failed',
    kpiLatency: 'Latency P50 / P95',

    secOverview: 'Call overview',
    chartVolume: 'Call volume',
    unitCalls: 'calls',
    auditOff: 'Auditing is off',
    noCallsInWindow: 'No calls in this window',
    actionMix: 'By action',
    centerCalls: 'calls',

    secEvents: 'Events',
    gridEmptyOn: 'Auditing is on, but there are no events in this window.',
    cardEventsTitle: 'Events',
    auditOffTitle: 'Auditing is off',
    auditOffBody: 'Auditing needs a database. With one configured, turn it on under Notifications → Audit; no restart needed.',
    auditOffAction: 'Turn on auditing',
    paginationInfo: '{from} - {to} of {count}',

    colTime: 'Time',
    colAction: 'Action',
    colOutcome: 'Outcome',
    colUser: 'User',
    colTarget: 'Target',
    colDuration: 'Duration (ms)',
    viewDetail: 'View details',
    actionAll: 'action: all',
    outcomeAll: 'outcome: all',
    outcomeSuccess: 'Success',
    outcomeFailed: 'Failed',
    userPlaceholder: 'user (exact)',
    filters: 'Filters',
    clearFilters: 'Clear',
    filterAction: 'Action',
    filterOutcome: 'Outcome',
    filterUser: 'User',
    filterIndex: 'Target',
    exportCsv: 'Export CSV',
    userAria: 'Filter by user',
    clearUser: 'Clear the user filter',
    indexPlaceholder: 'Target (all)',
    querying: 'Querying',
    query: 'Query',

    detailTitle: 'Audit event',
    hideRawJson: 'Hide the raw JSON',
    showRawJson: 'Show the raw JSON',
    copyJson: 'Copy JSON',

    actGenerate: 'Generate query',
    actExecute: 'Run query',
    actExplainResult: 'Explain a result',
    actExplainSeries: 'Explain a series',
    actKbUpload: 'Knowledge base upload',
    actKbDelete: 'Knowledge base delete',
    actKbImportContentPack: 'Import content-pack runbooks',
    actInvestigateAlert: 'Investigate an alert',
    actIncidentReport: 'Incident report',
    actLogin: 'Sign in',
    actLogout: 'Sign out',
    actEulaAccept: 'Accept EULA',
    actLicenseTermsAccept: 'Accept commercial license',
    actPasswordChange: 'Change password',
    actUserCreate: 'Create user',
    actUserUpdate: 'Update user',
    actUserDelete: 'Delete user',
    actLicenseActivate: 'Activate license',
    actLicenseDeactivate: 'Deactivate license',
    actLicenseReload: 'Reload license',
    actSettingsSave: 'Save settings',
    actDatasourceTest: 'Data source test',
    actLlmProvidersSave: 'Save model providers',
    actEmbeddingSave: 'Save embedding settings',
    actFailedCaseDelete: 'Delete failed case',
    actContentApply: 'Content pack applied',
    actContentRollback: 'Content pack rolled back',
    actReleaseStaged: 'Release staged',
    actTriageBatch: 'Batch triage',
    actTriageEscalate: 'Escalate alert',
    actRuleGenerate: 'Generate alert rule',
    actRuleDeploy: 'Deploy alert rule',
    actRuleRollback: 'Roll back alert rule',
    actSilenceCreate: 'Create silence',
    actRuleSubmit: 'Submit alert rule',
    actRuleReject: 'Reject alert rule',
    actRuleRemove: 'Remove alert rule',
    actRulePackInstall: 'Install rule pack',
    actRulePackUninstall: 'Uninstall rule pack',
    actRulePackToggle: 'Toggle rule-pack rule',
    actAlertAck: 'Acknowledge alerts',
    actStatePut: 'Update disposition',
    actSilenceExpire: 'Expire silence',
    actNetworkDeviceCreate: 'Add device',
    actNetworkDeviceUpdate: 'Update device',
    actNetworkDeviceDelete: 'Delete device',
    actNetworkInterfacePolicy: 'Set interface policy',
    actNetworkDiscover: 'Discover devices',
    actNetworkInventoryImport: 'Import device inventory',
    actNetworkCapacitySet: 'Set session capacity',
    actNetworkCapacityDelete: 'Delete session capacity',
    actPlatformCheckup: 'Monitoring self-check',
    actPlatformInterpret: 'Self-check readout',
    actReportGenerate: 'Generate report',
    actNotifySend: 'Send notification',
    actNotifyScheduleSave: 'Save report schedule',
    actNotifyTargetSave: 'Save delivery destination',
    actNotifyTargetDelete: 'Delete delivery destination',
    actNotifyTargetTest: 'Test delivery destination',
    actNotifySmtpSave: 'Save mail server',
    actNotifyDeliveryRetry: 'Resend delivery',
    actExplainLog: 'Explain (legacy)',
    actFieldDict: 'Metric dictionary',
  },
} satisfies Bundle<AuditKey>

/** 后端 `audit.write_event(...)` 的第一个实参 → 文案键。缺的按原样显示。 */
export const ACTION_KEY: Record<string, AuditKey> = {
  generate: 'actGenerate',
  execute: 'actExecute',
  explain_result: 'actExplainResult',
  explain_series: 'actExplainSeries',
  kb_upload: 'actKbUpload',
  kb_delete: 'actKbDelete',
  kb_import_content_pack: 'actKbImportContentPack',
  investigate_alert: 'actInvestigateAlert',
  incident_report: 'actIncidentReport',
  login: 'actLogin',
  logout: 'actLogout',
  eula_accept: 'actEulaAccept',
  license_terms_accept: 'actLicenseTermsAccept',
  password_change: 'actPasswordChange',
  user_create: 'actUserCreate',
  user_update: 'actUserUpdate',
  user_delete: 'actUserDelete',
  license_activate: 'actLicenseActivate',
  license_deactivate: 'actLicenseDeactivate',
  license_reload: 'actLicenseReload',
  settings_save: 'actSettingsSave',
  datasource_test: 'actDatasourceTest',
  llm_providers_save: 'actLlmProvidersSave',
  embedding_save: 'actEmbeddingSave',
  failed_case_delete: 'actFailedCaseDelete',
  content_apply: 'actContentApply',
  content_rollback: 'actContentRollback',
  release_staged: 'actReleaseStaged',
  triage_batch: 'actTriageBatch',
  triage_escalate: 'actTriageEscalate',
  rule_generate: 'actRuleGenerate',
  rule_deploy: 'actRuleDeploy',
  rule_rollback: 'actRuleRollback',
  silence_create: 'actSilenceCreate',
  rule_submit: 'actRuleSubmit',
  rule_reject: 'actRuleReject',
  rule_remove: 'actRuleRemove',
  rule_pack_install: 'actRulePackInstall',
  rule_pack_uninstall: 'actRulePackUninstall',
  rule_pack_toggle: 'actRulePackToggle',
  alert_ack: 'actAlertAck',
  state_put: 'actStatePut',
  silence_expire: 'actSilenceExpire',
  network_device_create: 'actNetworkDeviceCreate',
  network_device_update: 'actNetworkDeviceUpdate',
  network_device_delete: 'actNetworkDeviceDelete',
  network_interface_policy: 'actNetworkInterfacePolicy',
  network_discover: 'actNetworkDiscover',
  network_inventory_import: 'actNetworkInventoryImport',
  network_capacity_set: 'actNetworkCapacitySet',
  network_capacity_delete: 'actNetworkCapacityDelete',
  platform_checkup: 'actPlatformCheckup',
  platform_interpret: 'actPlatformInterpret',
  report_generate: 'actReportGenerate',
  notify_send: 'actNotifySend',
  notify_schedule_save: 'actNotifyScheduleSave',
  notify_target_save: 'actNotifyTargetSave',
  notify_target_delete: 'actNotifyTargetDelete',
  notify_target_test: 'actNotifyTargetTest',
  notify_smtp_save: 'actNotifySmtpSave',
  notify_delivery_retry: 'actNotifyDeliveryRetry',
  explain_log: 'actExplainLog',
  field_dict: 'actFieldDict',
}
