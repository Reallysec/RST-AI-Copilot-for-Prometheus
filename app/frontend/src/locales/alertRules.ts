// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 告警规则页：生成 → 校验 → 审批 → 写回 Prometheus → 热加载 → 版本与回滚；网络规则包。 */
export type AlertRulesKey =
  | 'title'
  | 'tabEditor'
  | 'tabRules'
  | 'tabVersions'
  | 'tabPack'
  | 'dirMissing'
  | 'dirNotWritable'
  | 'dirOk'
  | 'genTitle'
  | 'genQuestion'
  | 'genPlaceholder'
  | 'genType'
  | 'typeAuto'
  | 'typeAlerting'
  | 'typeRecording'
  | 'generate'
  | 'generating'
  | 'genRefused'
  | 'confidence'
  | 'editorTitle'
  | 'editorHint'
  | 'kind'
  | 'fieldName'
  | 'fieldRecordName'
  | 'fieldExpr'
  | 'fieldFor'
  | 'fieldSeverity'
  | 'fieldSummary'
  | 'fieldDescription'
  | 'fieldExtraLabels'
  | 'extraLabelsHint'
  | 'validate'
  | 'validOk'
  | 'validUnverified'
  | 'validFailed'
  | 'submit'
  | 'okSubmitted'
  | 'clear'
  | 'statusPending'
  | 'statusActive'
  | 'statusRejected'
  | 'statusRemoved'
  | 'colName'
  | 'colExpr'
  | 'colStatus'
  | 'colBy'
  | 'colWhen'
  | 'approve'
  | 'reject'
  | 'remove'
  | 'confirmApprove'
  | 'confirmRemove'
  | 'confirmReject'
  | 'advanced'
  | 'okApproved'
  | 'okRejected'
  | 'okRemoved'
  | 'noRules'
  | 'showClosed'
  | 'submittedBy'
  | 'reviewedBy'
  | 'colVersion'
  | 'colAction'
  | 'colRules'
  | 'colNote'
  | 'actApprove'
  | 'actRemove'
  | 'actRollback'
  | 'actDisable'
  | 'rollback'
  | 'confirmRollback'
  | 'okRolledBack'
  | 'noVersions'
  | 'current'
  | 'packTitle'
  | 'packDesc'
  | 'packInstalled'
  | 'packNotInstalled'
  | 'packOutdated'
  | 'packLastInstall'
  | 'packSource'
  | 'install'
  | 'reinstall'
  | 'uninstall'
  | 'confirmUninstall'
  | 'confirmDisableRecording'
  | 'usedBy'
  | 'okInstalled'
  | 'okUninstalled'
  | 'okToggled'
  | 'colGroup'
  | 'colKind'
  | 'colSeverity'
  | 'colEnabled'
  | 'packFilter'
  | 'loadFailed'

export const alertRulesCopy: Bundle<AlertRulesKey> = {
  zh: {
    title: '告警规则',
    tabEditor: '新建规则',
    tabRules: '规则与审批',
    tabVersions: '版本与回滚',
    tabPack: '网络规则包',
    dirMissing: '未配置规则目录（RST_PROM_RULES_DIR）：可以生成和提交规则，但审批后无法写回 Prometheus。',
    dirNotWritable: '规则目录 {dir} 不可写，审批写回会失败。',
    dirOk: '规则写入 {dir}，Prometheus 通过 /-/reload 热加载。',
    genTitle: '用自然语言描述要监控什么',
    genQuestion: '需求',
    genPlaceholder: '例如：核心交换机上行口入向带宽利用率超过 80% 持续 5 分钟就告警',
    genType: '类型',
    typeAuto: '自动判断',
    typeAlerting: '告警规则',
    typeRecording: '录制规则',
    generate: '生成规则',
    generating: '生成中…',
    genRefused: '模型认为这条需求无法用现有指标表达：{why}',
    confidence: '置信度 {level}',
    editorTitle: '规则',
    editorHint: '生成的结果会填到这里，可直接修改；也可以手写一条。提交前先校验：结构按 promtool 的规则检查，表达式送真实 Prometheus 解析。',
    kind: '规则类型',
    fieldName: '告警名',
    fieldRecordName: '录制指标名',
    fieldExpr: 'PromQL 表达式',
    fieldFor: '持续时长（for）',
    fieldSeverity: '严重度',
    fieldSummary: '摘要（annotations.summary）',
    fieldDescription: '描述（annotations.description）',
    fieldExtraLabels: '其他标签',
    extraLabelsHint: '每行一个 key=value',
    validate: '校验',
    validOk: '校验通过',
    validUnverified: '结构正确，但 Prometheus 当前不可达，表达式未验证；审批时会再验一次。',
    validFailed: '校验未通过',
    submit: '提交审批',
    okSubmitted: '已提交，等待审批',
    clear: '清空',
    statusPending: '待审批',
    statusActive: '已生效',
    statusRejected: '已驳回',
    statusRemoved: '已下线',
    colName: '规则',
    colExpr: '表达式',
    colStatus: '状态',
    colBy: '提交 / 审批',
    colWhen: '时间',
    approve: '批准并写回',
    reject: '驳回',
    remove: '下线',
    confirmApprove: '批准「{name}」？规则会写入 Prometheus 规则目录并热加载。',
    confirmRemove: '下线「{name}」？会重写规则文件并热加载。',
    confirmReject: '驳回「{name}」？驳回后不能再批准，需要重新提交。',
    advanced: '高级',
    okApproved: '已生效，版本 v{v}',
    okRejected: '已驳回',
    okRemoved: '已下线，版本 v{v}',
    noRules: '还没有规则',
    showClosed: '显示已驳回 / 已下线',
    submittedBy: '提交 {who}',
    reviewedBy: '审批 {who}',
    colVersion: '版本',
    colAction: '动作',
    colRules: '生效规则数',
    colNote: '说明',
    actApprove: '批准',
    actRemove: '下线',
    actRollback: '回滚',
    actDisable: '停用',
    rollback: '回滚到此版本',
    confirmRollback: '回滚到 v{v}？规则文件会恢复成那个版本并热加载，期间新增的规则会下线。',
    okRolledBack: '已回滚，新版本 v{v}',
    noVersions: '还没有写回过规则',
    current: '当前',
    packTitle: '网络运维规则包',
    packDesc: '接口 down、链路抖动、带宽、错包丢包、设备不可达、CPU / 内存 / 温度 / 电源 / 风扇、SNMP 采集等规则，以及把各厂商私有 MIB 统一成设备级指标的录制规则。一键安装到规则目录；每条可单独停用，安装后改动立即热加载。',
    packInstalled: '已安装',
    packNotInstalled: '未安装',
    packOutdated: '规则包有更新，重新安装生效',
    packLastInstall: '上次安装 {when} · {n} 条 · {who}',
    packSource: '来源：{v}',
    install: '安装',
    reinstall: '重新安装',
    uninstall: '卸载',
    confirmUninstall: '卸载网络规则包？规则文件会删除并热加载。',
    confirmDisableRecording: '停用录制规则 {name}？以下 {n} 条告警规则依赖它，停用后将不再触发：\n{rules}\n\n（仅统计规则包与本产品托管规则；Prometheus 上其他规则文件、Grafana 告警可能也在用它。）',
    usedBy: '被 {n} 条告警规则使用',
    okInstalled: '已安装 {n} 条规则',
    okUninstalled: '已卸载',
    okToggled: '已更新',
    colGroup: '分组',
    colKind: '类型',
    colSeverity: '严重度',
    colEnabled: '启用',
    packFilter: '筛选规则…',
    loadFailed: '加载失败：{err}',
  },
  en: {
    title: 'Alert rules',
    tabEditor: 'New rule',
    tabRules: 'Rules & approval',
    tabVersions: 'Versions & rollback',
    tabPack: 'Network rule pack',
    dirMissing: 'No rules directory (RST_PROM_RULES_DIR): rules can be generated and submitted, but approval cannot write them to Prometheus.',
    dirNotWritable: 'The rules directory {dir} is not writable; approval will fail to write.',
    dirOk: 'Rules are written to {dir} and hot-reloaded through Prometheus /-/reload.',
    genTitle: 'Describe what to monitor in plain language',
    genQuestion: 'Requirement',
    genPlaceholder: 'e.g. alert when inbound utilisation on core-switch uplinks stays above 80% for 5 minutes',
    genType: 'Type',
    typeAuto: 'Auto',
    typeAlerting: 'Alerting rule',
    typeRecording: 'Recording rule',
    generate: 'Generate rule',
    generating: 'Generating…',
    genRefused: 'The model says this cannot be expressed with the available metrics: {why}',
    confidence: 'confidence {level}',
    editorTitle: 'Rule',
    editorHint: 'Generated output lands here and can be edited, or write one by hand. Validate before submitting: structure is checked the way promtool does, the expression is parsed by the real Prometheus.',
    kind: 'Rule type',
    fieldName: 'Alert name',
    fieldRecordName: 'Recorded metric name',
    fieldExpr: 'PromQL expression',
    fieldFor: 'For (duration)',
    fieldSeverity: 'Severity',
    fieldSummary: 'Summary (annotations.summary)',
    fieldDescription: 'Description (annotations.description)',
    fieldExtraLabels: 'Other labels',
    extraLabelsHint: 'One key=value per line',
    validate: 'Validate',
    validOk: 'Validation passed',
    validUnverified: 'Structure is fine, but Prometheus is unreachable so the expression is not verified; approval checks it again.',
    validFailed: 'Validation failed',
    submit: 'Submit for approval',
    okSubmitted: 'Submitted, awaiting approval',
    clear: 'Clear',
    statusPending: 'Pending',
    statusActive: 'Active',
    statusRejected: 'Rejected',
    statusRemoved: 'Removed',
    colName: 'Rule',
    colExpr: 'Expression',
    colStatus: 'Status',
    colBy: 'Submitted / reviewed',
    colWhen: 'Time',
    approve: 'Approve & deploy',
    reject: 'Reject',
    remove: 'Remove',
    confirmApprove: 'Approve “{name}”? It is written to the Prometheus rules directory and hot-reloaded.',
    confirmRemove: 'Remove “{name}”? The rule file is rewritten and hot-reloaded.',
    confirmReject: 'Reject “{name}”? It cannot be approved afterwards; it has to be submitted again.',
    advanced: 'Advanced',
    okApproved: 'Active, version v{v}',
    okRejected: 'Rejected',
    okRemoved: 'Removed, version v{v}',
    noRules: 'No rules yet',
    showClosed: 'Show rejected / removed',
    submittedBy: 'by {who}',
    reviewedBy: 'reviewed by {who}',
    colVersion: 'Version',
    colAction: 'Action',
    colRules: 'Active rules',
    colNote: 'Note',
    actApprove: 'Approve',
    actRemove: 'Remove',
    actRollback: 'Rollback',
    actDisable: 'Disable',
    rollback: 'Roll back to this version',
    confirmRollback: 'Roll back to v{v}? The rule file returns to that version and is hot-reloaded; rules added since are removed.',
    okRolledBack: 'Rolled back, new version v{v}',
    noVersions: 'No rules written yet',
    current: 'current',
    packTitle: 'Network operations rule pack',
    packDesc: 'Interface down, link flapping, bandwidth, errors and discards, device unreachable, CPU / memory / temperature / power / fans, SNMP collection — plus recording rules that unify vendor MIBs into device-level metrics. Installs into the rules directory in one click; any rule can be switched off, and changes hot-reload immediately once installed.',
    packInstalled: 'Installed',
    packNotInstalled: 'Not installed',
    packOutdated: 'The pack changed — reinstall to apply',
    packLastInstall: 'Last installed {when} · {n} rules · {who}',
    packSource: 'Source: {v}',
    install: 'Install',
    reinstall: 'Reinstall',
    uninstall: 'Uninstall',
    confirmUninstall: 'Uninstall the network rule pack? The rule file is deleted and Prometheus reloaded.',
    confirmDisableRecording: 'Disable recording rule {name}? These {n} alert rules depend on it and will stop firing:\n{rules}\n\n(Counts only the rule pack and rules managed by this product; other rule files on Prometheus or Grafana alerts may use it too.)',
    usedBy: 'Used by {n} alert rules',
    okInstalled: '{n} rules installed',
    okUninstalled: 'Uninstalled',
    okToggled: 'Updated',
    colGroup: 'Group',
    colKind: 'Type',
    colSeverity: 'Severity',
    colEnabled: 'Enabled',
    packFilter: 'Filter rules…',
    loadFailed: 'Load failed: {err}',
  },
}
