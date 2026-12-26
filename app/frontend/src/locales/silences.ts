// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 静默页 + 「新建静默」对话框（告警页、分诊页共用）。 */
export type SilencesKey =
  | 'title'
  | 'newSilence'
  | 'refresh'
  | 'stateActive'
  | 'statePending'
  | 'stateExpired'
  | 'stateAll'
  | 'colMatchers'
  | 'colState'
  | 'colCreatedBy'
  | 'colWindow'
  | 'colComment'
  | 'expire'
  | 'confirmExpire'
  | 'okExpired'
  | 'empty'
  | 'errLoad'
  | 'dlgTitle'
  | 'dlgFromAlert'
  | 'dlgMatchers'
  | 'dlgMatcherName'
  | 'dlgMatcherValue'
  | 'dlgRegex'
  | 'dlgAddMatcher'
  | 'dlgRemoveMatcher'
  | 'dlgDuration'
  | 'dlgComment'
  | 'dlgCommentPlaceholder'
  | 'dlgSubmit'
  | 'dlgCancel'
  | 'dlgNeedComment'
  | 'dlgNeedMatcher'
  | 'okCreated'
  | 'hours'
  | 'days'
  | 'silence'
  | 'silenceTitle'

export const silencesCopy: Bundle<SilencesKey> = {
  zh: {
    title: '静默',
    newSilence: '新建静默',
    refresh: '刷新',
    stateActive: '生效中',
    statePending: '未开始',
    stateExpired: '已过期',
    stateAll: '全部',
    colMatchers: '匹配条件',
    colState: '状态',
    colCreatedBy: '创建人',
    colWindow: '时间',
    colComment: '说明',
    expire: '撤销',
    confirmExpire: '撤销这条静默？匹配的告警会重新通知。',
    okExpired: '已撤销静默',
    empty: '没有静默',
    errLoad: '读取静默失败：{err}',
    dlgTitle: '新建静默',
    dlgFromAlert: '按这条告警的全部标签匹配：{name}',
    dlgMatchers: '匹配条件',
    dlgMatcherName: '标签',
    dlgMatcherValue: '值',
    dlgRegex: '正则',
    dlgAddMatcher: '加一条',
    dlgRemoveMatcher: '删除这条',
    dlgDuration: '时长',
    dlgComment: '说明',
    dlgCommentPlaceholder: '例如：GE1/0/1 割接，预计 2 小时',
    dlgSubmit: '创建静默',
    dlgCancel: '取消',
    dlgNeedComment: '请写一句说明，审计和值班同事都要看',
    dlgNeedMatcher: '至少需要一条匹配条件',
    okCreated: '已创建静默 {id}',
    hours: '{n} 小时',
    days: '{n} 天',
    silence: '静默',
    silenceTitle: '在 Alertmanager 建一条静默，压住这些告警的通知',
  },
  en: {
    title: 'Silences',
    newSilence: 'New silence',
    refresh: 'Refresh',
    stateActive: 'Active',
    statePending: 'Pending',
    stateExpired: 'Expired',
    stateAll: 'All',
    colMatchers: 'Matchers',
    colState: 'State',
    colCreatedBy: 'Created by',
    colWindow: 'Window',
    colComment: 'Comment',
    expire: 'Expire',
    confirmExpire: 'Expire this silence? Matching alerts will notify again.',
    okExpired: 'Silence expired',
    empty: 'No silences',
    errLoad: 'Loading silences failed: {err}',
    dlgTitle: 'New silence',
    dlgFromAlert: 'Match every label of this alert: {name}',
    dlgMatchers: 'Matchers',
    dlgMatcherName: 'Label',
    dlgMatcherValue: 'Value',
    dlgRegex: 'Regex',
    dlgAddMatcher: 'Add matcher',
    dlgRemoveMatcher: 'Remove matcher',
    dlgDuration: 'Duration',
    dlgComment: 'Comment',
    dlgCommentPlaceholder: 'e.g. GE1/0/1 cutover, about 2 hours',
    dlgSubmit: 'Create silence',
    dlgCancel: 'Cancel',
    dlgNeedComment: 'Add a comment — the audit log and the on-call shift read it',
    dlgNeedMatcher: 'At least one matcher is required',
    okCreated: 'Silence {id} created',
    hours: '{n} h',
    days: '{n} d',
    silence: 'Silence',
    silenceTitle: 'Create an Alertmanager silence that mutes notifications for these alerts',
  },
}
