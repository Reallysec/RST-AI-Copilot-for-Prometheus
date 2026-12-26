// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { dialogsCopy } from '@/locales/dialogs'

/**
 * 弹窗标题：优先用模型给的告警类型，退回到告警文档里的规则名，再退回一句中文。
 * 后端把缺失的 alert_type 兜成 "unknown"，所以那个值也要当成「没有」。
 */
export function alertTitle(
  alertType: string | null | undefined,
  doc: Record<string, unknown> | null,
): string {
  const t = (alertType ?? '').trim()
  if (t && t.toLowerCase() !== 'unknown') return t
  const src = (doc?._source ?? doc) as Record<string, unknown> | undefined
  const candidates = [
    (src?.rule as Record<string, unknown> | undefined)?.name,
    src?.rule_name,
  ]
  for (const c of candidates) {
    if (typeof c === 'string' && c.trim()) return c.trim()
  }
  return translate(dialogsCopy, 'invTitle')
}
