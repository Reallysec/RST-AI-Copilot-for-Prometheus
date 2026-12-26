// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * PromQL client + result shaping for the query page, explain dialog and the
 * metric dictionary (backend/aicore_routes.py).
 */
import { request } from '@/lib/api'

/** The query object the backend generates, the operator edits and execute runs. */
export interface PromQuery {
  expr: string
  type: 'instant' | 'range'
  start?: string
  end?: string
  step?: string
  time?: string
}

export interface PromSeries {
  metric: Record<string, string>
  value?: [number, string]
  values?: Array<[number, string]>
}

export interface PromExecuteResponse {
  query: PromQuery
  resultType: 'vector' | 'matrix' | 'scalar' | 'string'
  result: PromSeries[]
  series_count: number
  truncated: boolean
  took_ms: number
  grafana_url: string | null
}

export interface KbSource {
  doc_id: string
  title: string | null
  score: number
  match?: string | null
  runbook_id?: string | null
}

export interface MetricDictEntry {
  name: string
  file: string
  source: string
  type: string
  unit: string
  description_zh: string
  description_en: string
  labels: string[]
  vendors: string[]
  enum: Record<string, string> | null
  promql: Array<{ expr?: string; desc_zh?: string; desc_en?: string }>
  notes_zh: string
  notes_en: string
  placeholder: boolean
  needs_lab_alignment: boolean
}

export interface VendorEntry {
  id: string
  name_zh?: string
  name_en?: string
  tier?: number
  sysobjectid_prefixes?: string[]
}

export interface MetricDictResponse {
  entries: MetricDictEntry[]
  vendors: VendorEntry[]
  files: Array<{ file: string; source: unknown; vendors: string[]; tier?: number | null }>
  recording_rules: Array<{ name: string; expr: string }>
  live?: { reachable: boolean; present: Record<string, number> }
}

export const promApi = {
  execute: (
    query: PromQuery,
    question?: string,
    signal?: AbortSignal,
    persist?: { conversationId?: string | null; turnId?: string | null },
  ) =>
    request<PromExecuteResponse>('/api/execute', {
      method: 'POST',
      body: JSON.stringify({
        query,
        question,
        conversation_id: persist?.conversationId || undefined,
        turn_id: persist?.turnId || undefined,
      }),
      signal,
    }),
  explainSeries: (series: PromSeries, signal?: AbortSignal) =>
    request<Record<string, unknown>>('/api/explain-series', {
      method: 'POST',
      body: JSON.stringify({ series }),
      signal,
    }),
  explainResult: (
    req: { question?: string; query: PromQuery; result: PromSeries[]; total?: number | null },
    signal?: AbortSignal,
  ) =>
    request<Record<string, unknown>>('/api/explain-result', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),
  metricDictionary: (live = false) =>
    request<MetricDictResponse>(`/api/metric-dictionary${live ? '?live=1' : ''}`),
  kbContentPack: () =>
    request<{ available: number; imported: number; runbooks: number }>('/api/kb/content-pack'),
  kbImportContentPack: () =>
    request<{ imported: number; available: number; runbooks: number }>('/api/kb/content-pack/import', {
      method: 'POST',
      admin: true,
    }),
}

// ───────────────────────────── result shaping ─────────────────────────────

/** Labels that make a series readable, most useful first; __name__ last. */
const PREFERRED = ['instance', 'ifName', 'ifAlias', 'entPhysicalName', 'job', 'site', 'role', 'vendor']

/** Short legend for one series: the labels that differ between series. */
export function seriesLabel(metric: Record<string, string>, varying: string[]): string {
  const keys = varying.length ? varying : Object.keys(metric).filter((k) => k !== '__name__')
  const parts = keys.filter((k) => metric[k] !== undefined).map((k) => metric[k])
  return parts.join(' · ') || metric.__name__ || '{}'
}

/** Label names whose value is not the same on every series, in a readable order. */
export function varyingLabels(series: PromSeries[]): string[] {
  const keys = new Set<string>()
  for (const s of series) for (const k of Object.keys(s.metric)) if (k !== '__name__') keys.add(k)
  const varying = [...keys].filter((k) => new Set(series.map((s) => s.metric[k])).size > 1)
  const rank = (k: string) => {
    const i = PREFERRED.indexOf(k)
    return i < 0 ? PREFERRED.length : i
  }
  return varying.sort((a, b) => rank(a) - rank(b) || a.localeCompare(b))
}

export const MAX_CHART_SERIES = 10

/**
 * Matrix → recharts rows: one row per timestamp, one key per series (s0..sN).
 * Only the first MAX_CHART_SERIES series are drawn (by their latest value,
 * largest first) — fifty lines are not a chart.
 */
export function matrixToChart(series: PromSeries[]): {
  rows: Array<Record<string, number | null>>
  keys: Array<{ key: string; label: string }>
} {
  const varying = varyingLabels(series)
  const latest = (s: PromSeries) => Number(s.values?.[s.values.length - 1]?.[1] ?? NaN)
  const top = [...series]
    .sort((a, b) => (Number.isNaN(latest(b)) ? -1 : latest(b)) - (Number.isNaN(latest(a)) ? -1 : latest(a)))
    .slice(0, MAX_CHART_SERIES)
  const byTs = new Map<number, Record<string, number | null>>()
  top.forEach((s, i) => {
    for (const [ts, v] of s.values ?? []) {
      const row = byTs.get(ts) ?? { ts }
      const n = Number(v)
      row[`s${i}`] = Number.isFinite(n) ? n : null
      byTs.set(ts, row)
    }
  })
  return {
    rows: [...byTs.values()].sort((a, b) => (a.ts as number) - (b.ts as number)),
    keys: top.map((s, i) => ({ key: `s${i}`, label: seriesLabel(s.metric, varying) })),
  }
}

/** Vector → table rows (labels + value), largest value first. */
export function vectorRows(series: PromSeries[]): Array<{ label: string; metric: Record<string, string>; value: number | null; raw: string }> {
  const varying = varyingLabels(series)
  return series
    .map((s) => {
      const raw = s.value?.[1] ?? s.values?.[s.values.length - 1]?.[1] ?? ''
      const n = Number(raw)
      return { label: seriesLabel(s.metric, varying), metric: s.metric, value: Number.isFinite(n) ? n : null, raw }
    })
    .sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity))
}

function trimZeros(s: string): string {
  return s.includes('.') ? s.replace(/0+$/, '').replace(/\.$/, '') : s
}

/** Compact number for axes and cells: 1.2k / 3.4M / 5.6G, small values to 3 significant digits. */
export function formatValue(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '—'
  const a = Math.abs(v)
  for (const [n, s] of [[1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k']] as const) {
    if (a >= n) return `${trimZeros((v / n).toFixed(a >= n * 100 ? 0 : 2))}${s}`
  }
  if (a === 0 || a >= 1) return String(Math.round(v * 100) / 100)
  return v.toPrecision(3)
}
