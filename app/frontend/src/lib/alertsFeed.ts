// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { RealtimeAlert } from '@/lib/api'
import { type Lang, uiLocale } from '@/lib/i18n'

/* Pure display/filter logic behind 实时告警. Lives outside the page so it can be
 * tested without a DOM: the page keeps the data flow (SSE, paging, refs), this
 * file keeps the decisions. */

export interface Filters {
  severity: string
  /** '' | active | suppressed | resolved | open (= not resolved) */
  state: string
  /** free text over alertname / device / summary — already debounced */
  q: string
  /** 序列化的时间范围：'' | '5m' | … | 'custom:<since>..<until>'（见 time-range-picker） */
  timeRange: string
}

/* Flat display-item model the virtualizer iterates over. A 'group' item is a
 * collapsed run of consecutive same-key alerts (head = latest). When expanded,
 * its members follow as 'row' items (child) — so expansion is just more flat
 * items, keeping virtualization trivial. */
export type DisplayItem =
  | { id: string; kind: 'group'; groupKey: string; head: RealtimeAlert; count: number; expanded: boolean }
  | { id: string; kind: 'row'; alert: RealtimeAlert; child: boolean }

/** Same alertname on the same device. */
export function groupKeyOf(a: RealtimeAlert): string {
  return `${a.alertname || a.rule_name}|${a.subject_value ?? ''}`
}

export function buildDisplayItems(
  alerts: RealtimeAlert[],
  grouped: boolean,
  expanded: Set<string>,
): DisplayItem[] {
  if (!grouped) return alerts.map((a) => ({ id: a.alert_id, kind: 'row', alert: a, child: false }))
  const out: DisplayItem[] = []
  let i = 0
  while (i < alerts.length) {
    const key = groupKeyOf(alerts[i])
    let j = i + 1
    while (j < alerts.length && groupKeyOf(alerts[j]) === key) j++
    const run = alerts.slice(i, j)
    if (run.length === 1) {
      out.push({ id: run[0].alert_id, kind: 'row', alert: run[0], child: false })
    } else {
      const expKey = key + ':' + run[0].alert_id
      const isExp = expanded.has(expKey)
      out.push({ id: 'g:' + run[0].alert_id, kind: 'group', groupKey: expKey, head: run[0], count: run.length, expanded: isExp })
      if (isExp) for (const m of run) out.push({ id: 'm:' + m.alert_id, kind: 'row', alert: m, child: true })
    }
    i = j
  }
  return out
}

// An alert's summary / description in the UI language: the network rule pack ships `summary_zh` /
// `description_zh` next to the English annotations; rules without them (user rules, other packs)
// fall back to the English text, and the summary to the flat `summary` the API derives.
export function annotationText(
  a: Pick<RealtimeAlert, 'annotations' | 'summary'>,
  key: 'summary' | 'description',
  lang: Lang,
): string {
  const ann = a.annotations ?? {}
  return (lang === 'zh' && ann[`${key}_zh`]) || ann[key] || (key === 'summary' ? a.summary ?? '' : '')
}

// Client-side gate for live SSE alerts, mirroring the active server filters.
export function matchesFilters(
  a: RealtimeAlert,
  f: Filters,
  sinceIso?: string,
  untilIso?: string,
): boolean {
  if (f.severity && a.severity !== f.severity) return false
  if (f.state === 'open' ? a.state === 'resolved' : f.state && a.state !== f.state) return false
  if (f.q) {
    const q = f.q.toLowerCase()
    if (!`${a.alertname} ${a.subject_value ?? ''} ${a.summary ?? ''}`.toLowerCase().includes(q)) return false
  }
  // ponytail: lexical ISO compare — safe for the Z-normalized timestamps Alertmanager emits.
  if (sinceIso && a['@timestamp'] < sinceIso) return false
  if (untilIso && a['@timestamp'] > untilIso) return false
  return true
}

/**
 * Apply one SSE event to a list. Full alerts are inserted (new) or replace the
 * row in place (state change); a bare `{alert_id, state: 'resolved'}` only
 * updates a row already on screen. Returns the same array when nothing changed.
 */
export function applyLiveEvent(
  list: RealtimeAlert[],
  ev: Partial<RealtimeAlert> & { alert_id: string },
): { list: RealtimeAlert[]; isNew: boolean } {
  const i = list.findIndex((a) => a.alert_id === ev.alert_id)
  if (i >= 0) {
    const merged = { ...list[i], ...ev } as RealtimeAlert
    if (ev.state === 'resolved' && !merged.resolved_at) merged.resolved_at = new Date().toISOString()
    const next = list.slice()
    next[i] = merged
    return { list: next, isNew: false }
  }
  if (!ev.alertname) return { list, isNew: false } // a resolve for something not loaded
  return { list: [ev as RealtimeAlert, ...list], isNew: true }
}

/*
 * Reload after the live connection came back. `fresh` is the newest part of the
 * current query, at least as long as what was loaded; the page keeps its place
 * and its older pages.
 */
export interface CatchUp {
  fresh: RealtimeAlert[]
  /** `fresh` is everything the query matches. */
  complete: boolean
  /** Changed by live events while the request was under way: what is on screen is newer. */
  touched: Set<string>
  /** The state filter in force. */
  state: string
}

const startMs = (a: RealtimeAlert) => Date.parse(a['@timestamp']) || 0
const oldestMs = (l: RealtimeAlert[]) => l.reduce((m, a) => Math.min(m, startMs(a)), Infinity)
/** `fresh` says nothing about alerts that started before this. */
const reachMs = (r: CatchUp) => (r.complete ? -Infinity : oldestMs(r.fresh))

/** More alerts came in than `fresh` holds, so some between it and the list are missing. */
export function leavesHole(list: RealtimeAlert[], r: CatchUp): boolean {
  const known = list.filter((a) => !r.touched.has(a.alert_id))
  return known.length > 0 && reachMs(r) > Math.max(...known.map(startMs))
}

/**
 * The list after a reload. `hold` (paused, or scrolled down) leaves the rows in
 * place; new alerts then go to the buffer, see `catchUpBuffer`.
 */
export function catchUpList(list: RealtimeAlert[], r: CatchUp, hold: boolean): RealtimeAlert[] {
  const fresh = new Map(r.fresh.map((a) => [a.alert_id, a]))
  const reach = reachMs(r)
  const startOver = !hold && leavesHole(list, r)
  const kept = list.flatMap((a) => {
    if (r.touched.has(a.alert_id)) return [a]
    const now = fresh.get(a.alert_id)
    if (now) return [now]
    if (startMs(a) <= reach) return startOver ? [] : [a]
    // Gone from the open list = resolved. The live event would have said so in place.
    return r.state === 'open' ? [{ ...a, state: 'resolved' }] : []
  })
  const known = new Set(list.map((a) => a.alert_id))
  const oldest = oldestMs(list)
  const added = r.fresh.filter((a) => !known.has(a.alert_id) && !r.touched.has(a.alert_id) && (!hold || startMs(a) < oldest))
  const next = [...kept, ...added]
  return hold ? next : next.sort((a, b) => startMs(b) - startMs(a))
}

/** The alerts waiting behind "n new alerts" after a reload under `hold`. */
export function catchUpBuffer(buffer: RealtimeAlert[], list: RealtimeAlert[], r: CatchUp): RealtimeAlert[] {
  const known = new Set(list.map((a) => a.alert_id))
  const oldest = oldestMs(list)
  return [
    ...buffer.filter((a) => r.touched.has(a.alert_id)),
    ...r.fresh.filter((a) => !known.has(a.alert_id) && !r.touched.has(a.alert_id) && startMs(a) >= oldest),
  ]
}

export function formatTs(s?: string | null): string {
  if (!s) return '—'
  try {
    const d = new Date(s)
    if (isNaN(d.getTime())) return s
    return d.toLocaleString(uiLocale())
  } catch {
    return s
  }
}
