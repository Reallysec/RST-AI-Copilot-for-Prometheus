// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 更新说明、更新记录、升级后的提示。小节名（升级前请注意等）和说明正文里的一致。 */
export type ReleaseKey =
  | 'whatsNew'
  | 'fromTo'
  | 'before'
  | 'noNotes'
  | 'historyTitle'
  | 'versionsTitle'
  | 'allVersions'
  | 'resultOk'
  | 'resultFailed'
  | 'resultRolledBack'
  | 'operator'
  | 'method'
  | 'methodOnline'
  | 'methodOffline'
  | 'methodCli'
  | 'reason'
  | 'remark'
  | 'stillOn'
  | 'rolledBackBy'
  | 'rolledBackAt'
  | 'noticeTitle'
  | 'gotIt'

export const releaseCopy: Bundle<ReleaseKey> = {
  zh: {
    whatsNew: '更新说明',
    fromTo: '从 {from} 更新到 {to}',
    before: '升级前请注意',
    noNotes: '没有取到更新说明',
    historyTitle: '更新记录',
    versionsTitle: '版本说明',
    allVersions: '查看全部版本',
    resultOk: '成功',
    resultFailed: '失败',
    resultRolledBack: '已回滚',
    operator: '操作人',
    method: '方式',
    methodOnline: '在线',
    methodOffline: '离线包',
    methodCli: '命令行',
    reason: '原因',
    remark: '备注',
    stillOn: '更新后运行的版本',
    rolledBackBy: '回滚人',
    rolledBackAt: '回滚时间',
    noticeTitle: '已从 {from} 更新到 {to}',
    gotIt: '知道了',
  },
  en: {
    whatsNew: 'Release notes',
    fromTo: 'Update from {from} to {to}',
    before: 'Before you upgrade',
    noNotes: 'Release notes are not available',
    historyTitle: 'Update history',
    versionsTitle: 'Release notes',
    allVersions: 'View all versions',
    resultOk: 'Succeeded',
    resultFailed: 'Failed',
    resultRolledBack: 'Rolled back',
    operator: 'By',
    method: 'Method',
    methodOnline: 'Online',
    methodOffline: 'Offline bundle',
    methodCli: 'Command line',
    reason: 'Reason',
    remark: 'Note',
    stillOn: 'Version running afterwards',
    rolledBackBy: 'Rolled back by',
    rolledBackAt: 'Rolled back at',
    noticeTitle: 'Updated from {from} to {to}',
    gotIt: 'Got it',
  },
}
