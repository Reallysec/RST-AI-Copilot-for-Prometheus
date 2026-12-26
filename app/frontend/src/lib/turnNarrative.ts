// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { PromQuery } from '@/lib/promql'

/**
 * The generator's explanation, confidence and keyword badge describe the
 * query it wrote. After the operator runs a different query, those sentences
 * still talk about the discarded expression while the chart shows the new one.
 */
export function showGenerationNarrative(edited: boolean): boolean {
  return !edited
}

/**
 * An empty chart may name the metrics generation could not find. After the
 * operator runs a different query, those names belong to the discarded
 * expression, so the empty line only says this run had no data.
 */
export function emptyResultNamesMetrics(
  edited: boolean,
  missing: readonly string[] | null | undefined,
): boolean {
  return showGenerationNarrative(edited) && !!missing?.length
}

function rangePart(q: PromQuery, key: 'start' | 'end' | 'step'): string {
  return q.type === 'range' ? (q[key] ?? '') : ''
}

/** True when two queries would hit Prometheus the same way. */
export function sameQuery(a: PromQuery | null | undefined, b: PromQuery | null | undefined): boolean {
  if (!a || !b) return false
  return a.expr.trim() === b.expr.trim()
    && (a.type || 'instant') === (b.type || 'instant')
    && rangePart(a, 'start') === rangePart(b, 'start')
    && rangePart(a, 'end') === rangePart(b, 'end')
    && rangePart(a, 'step') === rangePart(b, 'step')
}
