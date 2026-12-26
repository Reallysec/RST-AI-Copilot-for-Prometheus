// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { componentsCopy } from '@/locales/components'

/*
 * 调查弹窗和解读弹窗共用的严重度 / 置信度取值、对应的胶囊色、置信度的人话。
 * 原来两个文件各抄一份，字面一模一样。区块壳 `Section` 在同目录 shared.tsx。
 */

export type Severity = 'info' | 'warning' | 'low' | 'medium' | 'high' | 'critical'
export type Confidence = 'low' | 'medium' | 'high'

const CONF_KEY = { high: 'confHigh', medium: 'confMedium', low: 'confLow' } as const

export function confidenceLabel(c: Confidence): string {
  return translate(componentsCopy, CONF_KEY[c] ?? 'confLow')
}

export function sevTone(s: Severity) {
  return s === 'warning' ? ('sev-medium' as const) : (`sev-${s}` as const)
}

export function confTone(c: Confidence) {
  if (c === 'high') return 'sev-info' as const
  if (c === 'medium') return 'gray' as const
  return 'sev-medium' as const
}
