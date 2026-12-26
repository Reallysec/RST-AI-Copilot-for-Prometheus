// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 对外通道页。样板见 `shell.ts` 开头。 */
export type NotifyKey =
  | 'title'
  | 'secOutlets'
  | 'scopeNote'
  | 'tabTargets'
  | 'tabDeliveries'
  | 'tabSmtp'
  | 'tabAudit'
  | 'deliveriesDesc'
  | 'smtpDesc'
  // 排期
  | 'periodDaily'
  | 'periodWeekly'
  | 'periodMonthly'
  | 'errLoadConfig'
  | 'errSave'
  | 'schedTitle'
  | 'schedDesc'
  | 'fieldPeriods'
  | 'fieldHour'
  | 'fieldTimezone'
  | 'savingDots'
  | 'saved'
  | 'saveSchedule'
  // 投递目标
  | 'chFeishu'
  | 'chDingtalk'
  | 'chWecom'
  | 'chEmail'
  | 'chWebhook'
  | 'errDelete'
  | 'errTest'
  | 'addTarget'
  | 'noTargets'
  | 'targetDisabled'
  | 'secretSet'
  | 'secretStale'
  | 'smtpPasswordStale'
  | 'testSend'
  | 'confirmDelete'
  | 'groupCount'
  | 'rowActions'
  | 'badgeStale'
  | 'badgeNoSecret'
  | 'badgeRecipients'
  | 'deleteTarget'
  | 'deleteTargetBody'
  | 'noPeriods'
  | 'findingsIs'
  | 'testOk'
  | 'testFailed'
  | 'sending'
  // 目标弹窗
  | 'errNameRequired'
  | 'errRecipientsRequired'
  | 'errWebhookRequired'
  | 'dlgCreate'
  | 'dlgEdit'
  | 'fieldChannel'
  | 'channelAria'
  | 'fieldName'
  | 'namePlaceholderEmail'
  | 'namePlaceholderChat'
  | 'webhookPlaceholderGeneric'
  | 'webhookGenericHint'
  | 'fieldRecipients'
  | 'recipientsHint'
  | 'fieldSecret'
  | 'secretPlaceholderSet'
  | 'webhookPlaceholderSet'
  | 'secretPlaceholderUnset'
  | 'clearSecret'
  | 'fieldBindPeriods'
  | 'fieldFindings'
  | 'fieldFindingSeverity'
  | 'findingsHint'
  | 'fieldEscalations'
  | 'escalationsHint'
  | 'escalationsOn'
  | 'sevWarning'
  | 'sevCritical'
  | 'enableTarget'
  | 'advanced'
  // 投递记录
  | 'dvQueued'
  | 'dvSending'
  | 'dvSent'
  | 'dvFailed'
  | 'dvDead'
  | 'errResend'
  | 'deadCount'
  | 'allStatuses'
  | 'noRecordsForStatus'
  | 'noRecords'
  | 'colKind'
  | 'colChannel'
  | 'colTarget'
  | 'colStatus'
  | 'colAttempts'
  | 'colLastError'
  | 'colUpdatedAt'
  | 'kindReport'
  | 'kindFinding'
  | 'resend'
  // SMTP
  | 'encNone'
  | 'smtpSaved'
  | 'smtpUnset'
  | 'smtpHost'
  | 'smtpEncryption'
  | 'smtpEncryptionDesc'
  | 'smtpPort'
  | 'smtpUser'
  | 'smtpUserDesc'
  | 'smtpPassword'
  | 'smtpPasswordSet'
  | 'smtpPasswordUnset'
  | 'smtpFrom'
  | 'smtpFromName'

export const notifyCopy = {
  zh: {
    title: '对外通道',
    scopeNote:
      '这里只投递 AI 的产出：调查结论和网络运维日报 / 周报 / 月报。告警本身的路由与通知仍由 Alertmanager 负责，本产品不重复推送告警，避免同一件事被通知两次。',
    secOutlets: '出口配置',
    tabTargets: '投递目标',
    tabDeliveries: '投递记录',
    tabSmtp: '邮件服务器',
    tabAudit: '审计转发',
    deliveriesDesc: '失败会自动退避重试；重试到头记为「已放弃」，修好配置后可以手动重投。',
    smtpDesc: '全局一份；所有邮件目标共用，改密码只改这里。',

    periodDaily: '日报',
    periodWeekly: '周报',
    periodMonthly: '月报',
    errLoadConfig: '加载投递配置失败',
    errSave: '保存失败',
    schedTitle: '推送排期',
    schedDesc: '到点自动生成报表并归档，再推送给绑定了该周期的投递目标。',
    fieldPeriods: '推送周期',
    fieldHour: '发送时刻（小时）',
    fieldTimezone: '时区',
    savingDots: '保存中…',
    saved: '已保存',
    saveSchedule: '保存排期',

    chFeishu: '飞书',
    chDingtalk: '钉钉',
    chWecom: '企业微信',
    chEmail: '邮件',
    chWebhook: 'Webhook',
    errDelete: '删除失败',
    errTest: '测试失败',
    addTarget: '新增目标',
    noTargets: '还没有投递目标。点「新增目标」绑定第一个群机器人、邮件收件人或 Webhook。',
    targetDisabled: '已停用',
    secretSet: '已设置密钥',
    secretStale: '密钥失效，请重填（网关重装后旧密文解不开）',
    smtpPasswordStale: '已保存的密码这台网关解不开（重装后旧密文失效），请重填',
    testSend: '测试发送',
    confirmDelete: '确认删除？',
    groupCount: '{n} 个',
    rowActions: '{name} 的操作',
    badgeStale: '密钥失效',
    badgeNoSecret: '未设置密钥',
    badgeRecipients: '{n} 个收件人',
    deleteTarget: '删除「{name}」？',
    deleteTargetBody: '这条投递目标会立即停止收到报表和调查结论，历史投递记录保留。此操作不可撤销。',
    noPeriods: '未绑定周期',
    findingsIs: '调查结论 · {level}',
    testOk: '测试发送成功',
    testFailed: '测试失败：{err}',
    sending: '发送中…',

    errNameRequired: '请填写目标名称',
    errRecipientsRequired: '请填写收件人',
    errWebhookRequired: '请填写 webhook URL',
    dlgCreate: '新增投递目标',
    dlgEdit: '编辑投递目标',
    fieldChannel: '渠道',
    channelAria: '投递渠道',
    fieldName: '名称',
    namePlaceholderEmail: '网络运维组',
    namePlaceholderChat: '网络值班群',
    webhookPlaceholderGeneric: 'https://itsm.example.com/hooks/rst',
    webhookGenericHint: '以 POST JSON 投递；设了签名密钥会带 X-RST-Signature 头。',
    fieldRecipients: '收件人',
    recipientsHint: '逗号、分号或换行分隔。发件服务器在「邮件服务器」里配，全局一份。',
    fieldSecret: '签名密钥（secret）',
    secretPlaceholderSet: '留空不改',
    webhookPlaceholderSet: '已设置（{host}），留空不改',
    secretPlaceholderUnset: '机器人开启签名校验时才需要（可选）',
    clearSecret: '清除已设置的密钥（改为无签名）',
    fieldBindPeriods: '订阅报表',
    fieldFindings: '订阅 AI 调查结论',
    fieldFindingSeverity: '最低严重度',
    findingsHint: '在调查结果上点「推送结论」时投递到这里。',
    fieldEscalations: '接收告警升级推送',
    escalationsHint: '分诊里「升级」的告警聚类推送到这里，与是否订阅调查结论、最低严重度无关。',
    escalationsOn: '接收升级',
    sevWarning: '警告及以上',
    sevCritical: '仅严重',
    enableTarget: '启用该目标',
    advanced: '高级',

    dvQueued: '排队中',
    dvSending: '发送中',
    dvSent: '已送达',
    dvFailed: '待重试',
    dvDead: '已放弃',
    errResend: '重投失败',
    deadCount: '{n} 条已放弃',
    allStatuses: '全部状态',
    noRecordsForStatus: '这个状态下没有记录。',
    noRecords: '暂无投递记录。',
    colKind: '类型',
    colChannel: '渠道',
    colTarget: '目标',
    colStatus: '状态',
    colAttempts: '尝试',
    colLastError: '最后错误',
    colUpdatedAt: '更新于',
    kindReport: '报告',
    kindFinding: '调查结论',
    resend: '重投',

    encNone: '不加密',
    smtpSaved: '已保存，下次邮件投递生效。去「投递目标」用邮件目标的「测试发送」确认能发出。',
    smtpUnset: '还没配发件服务器。邮件目标会一直投递失败，报表和调查结论发不出去，只有投递记录里能看到原因。',
    smtpHost: '服务器地址',
    smtpEncryption: '加密方式',
    smtpEncryptionDesc: '端口会跟着变，改过的不动',
    smtpPort: '端口',
    smtpUser: '用户名',
    smtpUserDesc: '留空表示服务器不要求认证',
    smtpPassword: '密码',
    smtpPasswordSet: '已保存；留空不改',
    smtpPasswordUnset: '应用专用密码或授权码',
    smtpFrom: '发件地址',
    smtpFromName: '发件人名称',
  },
  en: {
    title: 'Outbound channels',
    scopeNote:
      'Only AI output is delivered from here: investigation findings and the daily / weekly / monthly network reports. Alert routing and alert notifications stay with Alertmanager — this product never re-sends alerts, so nobody is paged twice for the same event.',
    secOutlets: 'Outbound configuration',
    tabTargets: 'Destinations',
    tabDeliveries: 'Delivery log',
    tabSmtp: 'Mail server',
    tabAudit: 'Audit forwarding',
    deliveriesDesc:
      'Failures retry with backoff. Once retries run out a delivery is marked "given up" — fix the configuration and resend it by hand.',
    smtpDesc: 'One server for the whole deployment. Every mail destination uses it; change the password here only.',

    periodDaily: 'Daily',
    periodWeekly: 'Weekly',
    periodMonthly: 'Monthly',
    errLoadConfig: 'Could not load the delivery configuration',
    errSave: 'Save failed',
    schedTitle: 'Schedule',
    schedDesc: 'At the scheduled time the report is generated, archived, and pushed to every destination subscribed to that period.',
    fieldPeriods: 'Periods',
    fieldHour: 'Hour of day',
    fieldTimezone: 'Time zone',
    savingDots: 'Saving…',
    saved: 'Saved',
    saveSchedule: 'Save the schedule',

    chFeishu: 'Feishu',
    chDingtalk: 'DingTalk',
    chWecom: 'WeCom',
    chEmail: 'Email',
    chWebhook: 'Webhook',
    errDelete: 'Delete failed',
    errTest: 'Test failed',
    addTarget: 'Add a destination',
    noTargets: 'No destinations yet. Add one to bind the first bot, mail recipient or webhook.',
    targetDisabled: 'disabled',
    secretSet: 'secret set',
    secretStale: 'secret unreadable — re-enter it (the gateway was reinstalled, old ciphertext cannot be opened)',
    smtpPasswordStale: 'The saved password cannot be opened by this gateway (reinstalled) — re-enter it',
    testSend: 'Send a test',
    confirmDelete: 'Delete?',
    groupCount: '{n}',
    rowActions: 'Actions for {name}',
    badgeStale: 'Secret invalid',
    badgeNoSecret: 'No secret',
    badgeRecipients: '{n} recipients',
    deleteTarget: 'Delete "{name}"?',
    deleteTargetBody: 'This destination stops receiving reports and findings immediately; past deliveries are kept. This cannot be undone.',
    noPeriods: 'no period bound',
    findingsIs: 'findings · {level}',
    testOk: 'Test delivery succeeded',
    testFailed: 'Test failed: {err}',
    sending: 'Sending…',

    errNameRequired: 'Enter a name',
    errRecipientsRequired: 'Enter the recipients',
    errWebhookRequired: 'Enter the webhook URL',
    dlgCreate: 'New destination',
    dlgEdit: 'Edit destination',
    fieldChannel: 'Channel',
    channelAria: 'Delivery channel',
    fieldName: 'Name',
    namePlaceholderEmail: 'Network operations',
    namePlaceholderChat: 'Network on-call room',
    webhookPlaceholderGeneric: 'https://itsm.example.com/hooks/rst',
    webhookGenericHint: 'Delivered as POST JSON; with a signing secret it carries an X-RST-Signature header.',
    fieldRecipients: 'Recipients',
    recipientsHint:
      'Separate with commas, semicolons or newlines. The sending server is configured once, under Mail server.',
    fieldSecret: 'Signing secret',
    secretPlaceholderSet: 'Leave empty to keep it',
    webhookPlaceholderSet: 'Set ({host}) — leave empty to keep it',
    secretPlaceholderUnset: 'Only needed when the bot has signature checking on (optional)',
    clearSecret: 'Clear the stored secret (switch to unsigned)',
    fieldBindPeriods: 'Report subscriptions',
    fieldFindings: 'Subscribe to AI findings',
    fieldFindingSeverity: 'Minimum severity',
    findingsHint: 'Delivered when someone pushes an investigation finding.',
    fieldEscalations: 'Receive alert escalations',
    escalationsHint: 'Alert clusters escalated from triage are pushed here, independent of the findings subscription and its minimum severity.',
    escalationsOn: 'Escalations',
    sevWarning: 'Warning and above',
    sevCritical: 'Critical only',
    enableTarget: 'Enable this destination',
    advanced: 'Advanced',

    dvQueued: 'Queued',
    dvSending: 'Sending',
    dvSent: 'Delivered',
    dvFailed: 'Will retry',
    dvDead: 'Given up',
    errResend: 'Resend failed',
    deadCount: '{n} given up',
    allStatuses: 'All statuses',
    noRecordsForStatus: 'Nothing in this status.',
    noRecords: 'No deliveries yet.',
    colKind: 'Kind',
    colChannel: 'Channel',
    colTarget: 'Destination',
    colStatus: 'Status',
    colAttempts: 'Attempts',
    colLastError: 'Last error',
    colUpdatedAt: 'Updated',
    kindReport: 'report',
    kindFinding: 'finding',
    resend: 'Resend',

    encNone: 'None',
    smtpSaved: 'Saved; takes effect on the next mail delivery. Use Send a test on a mail destination to confirm mail goes out.',
    smtpUnset:
      'No sending server configured yet. Mail destinations will keep failing — reports and findings go nowhere, and the reason only shows up in the delivery log.',
    smtpHost: 'Server',
    smtpEncryption: 'Encryption',
    smtpEncryptionDesc: 'The port follows it, unless you changed the port yourself',
    smtpPort: 'Port',
    smtpUser: 'Username',
    smtpUserDesc: 'Leave empty if the server requires no authentication',
    smtpPassword: 'Password',
    smtpPasswordSet: 'Stored; leave empty to keep it',
    smtpPasswordUnset: 'An app password or authorisation code',
    smtpFrom: 'From address',
    smtpFromName: 'From name',
  },
} satisfies Bundle<NotifyKey>
