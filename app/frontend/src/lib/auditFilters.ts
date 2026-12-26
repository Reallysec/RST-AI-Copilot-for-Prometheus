// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { escapeCell } from '@/lib/csv'
import { translate } from '@/lib/i18n'
import { libCopy } from '@/locales/lib'

/* Filter maths behind /v2/audit. Pure so the validation rules (which decide
 * whether a query is sent at all) are testable without a DOM. */

const HOUR_MS = 3_600_000
const PRESET_MS = { '1h': HOUR_MS, '24h': 24 * HOUR_MS, '7d': 7 * 24 * HOUR_MS, '30d': 30 * 24 * HOUR_MS }

export type AuditRange = keyof typeof PRESET_MS | 'custom'

// Committed filter portion of an audit query (everything except size/offset).
export interface AuditFilterParams {
  from_ts?: string
  to_ts?: string
  action?: string
  outcome?: string
  user?: string
  target_index?: string
}

export interface AuditFilterInput {
  range: AuditRange
  customFrom: string
  customTo: string
  action: string
  outcome: string
  user: string
  targetIndex: string
}

export function computeRange(
  range: AuditRange,
  customFrom: string,
  customTo: string,
  now: number = Date.now(),
): { from_ts: string | null; to_ts: string | null } {
  if (range === 'custom') {
    return {
      from_ts: customFrom ? new Date(customFrom).toISOString() : null,
      to_ts: customTo ? new Date(customTo).toISOString() : null,
    }
  }
  return {
    from_ts: new Date(now - PRESET_MS[range]).toISOString(),
    to_ts: null,
  }
}

export interface AuditEvent {
  '@timestamp'?: string
  action?: string
  user?: { username?: string; roles?: string[] } | null
  /** What the action was done to. */
  index?: string
  license_status?: string
  prompt_version?: string | null
  duration_ms?: number
  outcome?: string
  error?: string
  source_ip?: string
  extra?: Record<string, unknown>
}

/** The backend writes `success`, or one of `error`, `failure` and `fail`. As a
 * filter value, `failed` asks for all of those: everything except success. */
export const OUTCOME_FILTERS = ['success', 'failed'] as const

export function failedCount(byOutcome: { key: string; count: number }[] | undefined): number {
  return (byOutcome ?? []).filter((o) => o.key !== 'success').reduce((n, o) => n + o.count, 0)
}

const CSV_COLUMNS: [string, (e: AuditEvent) => unknown][] = [
  ['@timestamp', (e) => e['@timestamp']],
  ['action', (e) => e.action],
  ['outcome', (e) => e.outcome],
  ['user', (e) => e.user?.username],
  ['target', (e) => e.index],
  ['duration_ms', (e) => e.duration_ms],
  ['error', (e) => e.error],
  ['source_ip', (e) => e.source_ip],
]

// escapeCell 会给 = + - @ 开头的值加引号前缀，防表格软件把字段值当公式执行。
export function auditCsv(rows: AuditEvent[]): string {
  return [
    CSV_COLUMNS.map(([name]) => name).join(','),
    ...rows.map((r) => CSV_COLUMNS.map(([, get]) => escapeCell(get(r))).join(',')),
  ].join('\n')
}

/* Build filter params from the live filter state. Returns an error string for
 * invalid custom ranges rather than silently degrading to full/empty. */
export function buildAuditFilters(
  f: AuditFilterInput,
  now: number = Date.now(),
): { params?: AuditFilterParams; error?: string } {
  if (f.range === 'custom') {
    if (!f.customFrom && !f.customTo) {
      return { error: translate(libCopy, 'afNeedOneBound') }
    }
    if (
      f.customFrom &&
      f.customTo &&
      new Date(f.customFrom).getTime() > new Date(f.customTo).getTime()
    ) {
      return { error: translate(libCopy, 'afStartAfterEnd') }
    }
  }
  const { from_ts, to_ts } = computeRange(f.range, f.customFrom, f.customTo, now)
  const params: AuditFilterParams = {}
  if (from_ts) params.from_ts = from_ts
  if (to_ts) params.to_ts = to_ts
  if (f.action) params.action = f.action
  if (f.outcome) params.outcome = f.outcome
  if (f.user.trim()) params.user = f.user.trim()
  if (f.targetIndex.trim()) params.target_index = f.targetIndex.trim()
  return { params }
}
