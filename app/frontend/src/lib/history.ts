// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * Local query-history store. Lives in localStorage, one key per user
 * (lib/userScope), so it survives reloads and is never read or uploaded by the
 * next person who signs in on the same browser.
 *
 * The "pending" channel lets other surfaces queue input for the 查询页 (ChatPage)
 * (used by the History drawer's replay).
 * Storage key holds one JSON blob:
 *   { question, promql?, confidence?, prompt_version? }
 *
 * When `promql` is present in the pending payload, 查询页 (ChatPage) will short-circuit
 * the LLM call and reuse the cached query (for "重放" — saves tokens + latency).
 *
 * Elastic-era entries stored `index` + `dsl`; normalizeEntry() maps `dsl` → `promql`
 * and drops `index` on every read (local and server), so they rewrite on next save.
 */

import { api } from '@/lib/api'
import { markSyncFailed, markSyncOk } from '@/lib/syncHealth'
import { translate } from '@/lib/i18n'
import type { PromQuery } from '@/lib/promql'
import { dropUnscopedKeys, readUserItem, removeUserItem, userKey, writeUserItem } from '@/lib/userScope'
import { commonCopy } from '@/locales/common'

const HISTORY_KEY = 'rst-query-history'
const HISTORY_MAX = 30

type StoredEntry = HistoryEntry & { index?: unknown; dsl?: PromQuery | null }

/** Accept current and Elastic-era entries; null for anything without a question. */
function normalizeEntry(e: unknown): HistoryEntry | null {
  if (!e || typeof (e as StoredEntry).question !== 'string') return null
  const { dsl, ...rest } = e as StoredEntry
  delete rest.index
  return { ...rest, promql: rest.promql ?? dsl ?? null }
}

const normalizeList = (v: unknown[]): HistoryEntry[] =>
  v.map(normalizeEntry).filter((e): e is HistoryEntry => e !== null)

/** Merge a local list with the server's, keeping both sides. The server is
 * authoritative for membership (so deletions made elsewhere don't get revived),
 * while local entries newer than anything the server has seen are unsynced adds
 * we must keep. Newest `ts` wins per question. Shared by the
 * read-path sync and the read-merge-write mirror. */
function mergeHistory(local: HistoryEntry[], server: HistoryEntry[]): HistoryEntry[] {
  const serverNewest = server.reduce((m, e) => Math.max(m, e.ts ?? 0), 0)
  const localUnsynced = local.filter((e) => (e.ts ?? 0) > serverNewest)
  const byKey = new Map<string, HistoryEntry>()
  for (const e of [...server, ...localUnsynced]) {
    const cur = byKey.get(e.question)
    if (!cur || (e.ts ?? 0) > (cur.ts ?? 0)) byKey.set(e.question, e)
  }
  return [...byKey.values()]
    .sort((a, b) => (b.ts ?? 0) - (a.ts ?? 0))
    .slice(0, HISTORY_MAX)
}

// Best-effort mirror of the full list to the server (kind `history`, key
// `list`), so history follows the user across devices. Plain overwrite — used
// by *removal* paths (delete/clear) where the local list is the authoritative
// new membership and the removal must propagate. Fire-and-forget; reports sync
// health so a silent server-write failure surfaces globally.
function mirror(list: HistoryEntry[]): void {
  void api.statePut('history', 'list', list).then(
    () => markSyncOk('history'),
    () => markSyncFailed('history'),
  )
}

// Read-merge-write mirror for the *add* path. A plain overwrite here would clobber
// entries another device/tab added concurrently (lost update): pushHistory writes
// the local list, then this would blindly PUT it. Instead we GET the latest server
// list, merge (keeping both sides), PUT the merged result, and reflect it locally.
// No loop risk: statePut doesn't trigger reads, and the change event only re-renders.
async function mirrorMerged(list: HistoryEntry[]): Promise<void> {
  const key = userKey(HISTORY_KEY)
  try {
    const { value } = await api.stateGet<HistoryEntry[]>('history', 'list')
    const server = Array.isArray(value) ? normalizeList(value) : []
    if (key !== userKey(HISTORY_KEY)) return // somebody else signed in meanwhile
    const merged = mergeHistory(list, server)
    await api.statePut('history', 'list', merged)
    // Surface any remote entries the merge pulled in.
    if (key === userKey(HISTORY_KEY)) store(merged)
    markSyncOk('history')
  } catch {
    markSyncFailed('history')
  }
}

const PENDING_KEY = 'rst-pending'

function store(list: HistoryEntry[]): void {
  writeUserItem(HISTORY_KEY, JSON.stringify(list))
  window.dispatchEvent(new Event('rst-history-changed'))
}

export interface HistoryEntry {
  id: string
  ts: number
  question: string
  /** Best-effort cached query so the history can replay without re-asking the LLM. */
  promql?: PromQuery | null
  prompt_version?: string | null
  confidence?: 'low' | 'medium' | 'high' | null
}

export function loadHistory(): HistoryEntry[] {
  try {
    const raw = readUserItem(HISTORY_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return normalizeList(parsed)
  } catch {
    return []
  }
}

export function pushHistory(entry: Omit<HistoryEntry, 'id' | 'ts'>): HistoryEntry {
  const e: HistoryEntry = {
    ...entry,
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    ts: Date.now(),
  }
  const prev = loadHistory()
  // Dedup: drop earlier entries with the same question.
  const filtered = prev.filter((p) => p.question !== e.question)
  const next = [e, ...filtered].slice(0, HISTORY_MAX)
  store(next)
  void mirrorMerged(next)
  return e
}

/** Pull the server's history (cross-device) and merge it into the local cache.
 *
 * The full list is mirrored to the server on every change, so on a *successful*
 * fetch the server blob is authoritative for membership: an entry deleted on
 * another device is absent from the server and must NOT be revived from this
 * device's stale local cache (which would also re-upload it on the next push).
 * We only keep local entries newer than anything the server has seen — those
 * are offline additions not yet mirrored. On fetch failure the local cache
 * stands untouched. Call once on app mount. */
export async function syncHistoryFromServer(): Promise<void> {
  const key = userKey(HISTORY_KEY)
  try {
    const { value } = await api.stateGet<HistoryEntry[]>('history', 'list')
    dropUnscopedKeys() // 503 without a database, so getting here confirms the store
    if (!Array.isArray(value) || key !== userKey(HISTORY_KEY)) return // read path: never clears a write failure
    const server = normalizeList(value)
    const merged = mergeHistory(loadHistory(), server)
    store(merged)
    // NB: this is a pure read — do NOT markSyncOk here (would mask write failures).
  } catch {
    /* offline / no server — local cache stands */
  }
}

export function deleteHistory(id: string): void {
  const prev = loadHistory()
  const next = prev.filter((p) => p.id !== id)
  store(next)
  mirror(next)
}

export function clearHistory(): void {
  removeUserItem(HISTORY_KEY)
  window.dispatchEvent(new Event('rst-history-changed'))
  mirror([])
}

/** Ask a mounted 查询页 (ChatPage) to start a fresh query (clear question, result,
 * conversation). Navigating to `/` is not enough on its own: when the user is
 * already there the route doesn't remount and nothing resets. */
export const NEW_QUERY_EVENT = 'rst-new-query'

export function requestNewQuery(): void {
  window.dispatchEvent(new Event(NEW_QUERY_EVENT))
}

export interface PendingPayload {
  question: string
  /** Cached query — when present, 查询页 (ChatPage) skips the LLM call on hydrate. */
  promql?: PromQuery | null
  confidence?: 'low' | 'medium' | 'high' | null
  prompt_version?: string | null
}

export function setPending(payload: PendingPayload): void {
  if (!payload.question) return
  writeUserItem(PENDING_KEY, JSON.stringify(payload))
  window.dispatchEvent(new Event('rst-pending-changed'))
}

export function takePending(): PendingPayload | null {
  const raw = readUserItem(PENDING_KEY)
  if (!raw) return null
  removeUserItem(PENDING_KEY)
  try {
    const parsed = JSON.parse(raw) as PendingPayload & { dsl?: PromQuery | null }
    if (!parsed || typeof parsed.question !== 'string') return null
    return { question: parsed.question, promql: parsed.promql ?? parsed.dsl ?? null, confidence: parsed.confidence, prompt_version: parsed.prompt_version }
  } catch {
    return null
  }
}

/*
 * 后端的时间戳有两种形状：ISO 串（ES 里的记录）和 epoch 秒（llm_router 的
 * `time.time()`）。都归成毫秒；解析不了返回 null，调用方画「—」而不是抛
 * RangeError 把整页炸掉（AI 配置页出过一次：`Date.parse(1789233720.9)` 是 NaN）。
 */
export function toMs(v: string | number | null | undefined): number | null {
  if (v == null || v === '' || v === 0) return null
  const n = typeof v === 'number' ? (v < 1e12 ? v * 1000 : v) : Date.parse(v)
  return Number.isFinite(n) ? n : null
}

export function relativeTime(ts: number): string {
  if (!Number.isFinite(ts)) return '—'
  const diff = Date.now() - ts
  if (diff < 60_000) return translate(commonCopy, 'justNow')
  if (diff < 3_600_000)
    return translate(commonCopy, 'minutesAgo', { n: Math.floor(diff / 60_000) })
  if (diff < 86_400_000)
    return translate(commonCopy, 'hoursAgo', { n: Math.floor(diff / 3_600_000) })
  if (diff < 7 * 86_400_000)
    return translate(commonCopy, 'daysAgo', { n: Math.floor(diff / 86_400_000) })
  return new Date(ts).toISOString().slice(0, 10)
}
