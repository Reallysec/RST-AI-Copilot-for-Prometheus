// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * Disposition state (未处置 / 已处置 / 误报 / 升级).
 *
 * TEAM-shared via the server state store (owner `_team`), so a mark by one
 * analyst is visible to the whole shift instead of being trapped in one
 * browser's localStorage. localStorage is kept as an offline cache + instant-
 * paint fallback: writes go through to the server best-effort and always update
 * the local cache, and `loadStatuses` merges server (authoritative) over local
 * so a deployment with no ES write / no gateway still works exactly as before.
 *
 * Two surfaces need this over different subjects — triage clusters and
 * real-time alerts — so the store is parameterised by its server kind and
 * localStorage key rather than copied. The namespaces MUST stay separate: an
 * alert id colliding with a cluster id would leak one surface's mark into the
 * other's list.
 *
 * Both subjects come back under the same id: an alert's fingerprint and a
 * cluster's id are stable across firings. A mark therefore counts only for the
 * firing it was set on; `statusFor` compares its time with the start time.
 */

import { api, type ApiError } from '@/lib/api'
import { translate } from '@/lib/i18n'
import { commonCopy, type CommonKey } from '@/locales/common'
import { markSyncFailed, markSyncOk } from '@/lib/syncHealth'

export type TriageStatus = 'open' | 'handled' | 'fp' | 'escalated'

/* 存的是文案键：这四个词在分诊页的筛选、分诊卡的一排按钮、并排对比、深入调查
   弹窗四处显示。取名走 `statusLabel()`，和 `severityLabel()` 同一个做法。 */
export const STATUS_KEYS: Record<TriageStatus, CommonKey> = {
  open: 'stOpen',
  handled: 'stHandled',
  fp: 'stFp',
  escalated: 'stEscalated',
}

export function statusLabel(status: TriageStatus): string {
  return translate(commonCopy, STATUS_KEYS[status])
}

export const STATUS_ORDER: TriageStatus[] = ['open', 'handled', 'fp', 'escalated']

// ── localStorage cache (offline fallback) ───────────────────────────────────
//
// Each entry carries an `updatedAt` timestamp and a `pending` flag so we can
// reconcile against the server without (a) losing a fresh local write under a
// stale server snapshot, or (b) reviving an entry another device deleted.
//   • status === 'open' is a *tombstone* (a cleared disposition).
//   • pending === true  means "this write hasn't been confirmed by the server".

interface LocalEntry {
  status: TriageStatus
  updatedAt: number
  pending?: boolean
}

type LocalMap = Record<string, LocalEntry>

/** A mark and when it was set (ms). */
export interface Mark {
  status: TriageStatus
  updatedAt: number
}

export type Marks = Record<string, Mark>

/** `local`: only this browser has it. `denied`: refused, and already taken back. */
export type SaveResult = 'saved' | 'local' | 'denied'

/** Milliseconds, 0 when unknown. A time without a zone is UTC, as the backend writes it. */
function parseTs(iso: string | null | undefined): number {
  if (!iso) return 0
  const t = Date.parse(/(z|[+-]\d\d:?\d\d)$/i.test(iso) ? iso : `${iso}Z`)
  return Number.isNaN(t) ? 0 : t
}

/*
 * The mark is dated by the database, the start by Prometheus. With Prometheus's
 * clock a little ahead, a mark set right after the alert fired looks older than
 * the firing. The cost: an alert that resolves and fires again within this time
 * of the mark keeps it.
 */
const CLOCK_SKEW_MS = 2 * 60_000

function effective(mark: Mark | undefined, startsAt: string | null | undefined): TriageStatus {
  return mark && mark.updatedAt + CLOCK_SKEW_MS >= parseTs(startsAt) ? mark.status : 'open'
}

/** The status of a subject whose current firing began at `startsAt`. */
export function statusFor(marks: Marks, id: string, startsAt: string | null | undefined): TriageStatus {
  return effective(marks[id], startsAt)
}

/** The time for a mark set now. A browser clock that runs behind must not date
 * it before the firing it is set on. */
export function markNow(status: TriageStatus, startsAt?: string | null): Mark {
  return { status, updatedAt: Math.max(Date.now(), parseTs(startsAt)) }
}

/** Project entries to the marks callers consume; tombstones drop out. */
function toMarks(all: LocalMap): Marks {
  const out: Marks = {}
  for (const [k, e] of Object.entries(all)) {
    if (e.status !== 'open') out[k] = { status: e.status, updatedAt: e.updatedAt }
  }
  return out
}

export interface StatusStore {
  /** Synchronous best-guess from the local cache (for instant first paint). */
  getStatusLocal: (id: string, startsAt?: string | null) => TriageStatus
  loadStatuses: () => Promise<Marks>
  saveStatus: (id: string, status: TriageStatus, startsAt?: string | null) => Promise<SaveResult>
  probeSync: () => Promise<boolean>
}

function createStatusStore(kind: string, storageKey: string, surface: string): StatusStore {
  function readLocalEntries(): LocalMap {
    try {
      const raw = localStorage.getItem(storageKey)
      if (!raw) return {}
      const parsed = JSON.parse(raw)
      if (!parsed || typeof parsed !== 'object') return {}
      const out: LocalMap = {}
      for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
        if (typeof v === 'string') {
          // Legacy format: bare status string. Treat as oldest so the server wins.
          out[k] = { status: v as TriageStatus, updatedAt: 0 }
        } else if (v && typeof v === 'object' && 'status' in v) {
          const e = v as LocalEntry
          out[k] = {
            status: e.status,
            updatedAt: typeof e.updatedAt === 'number' ? e.updatedAt : 0,
            ...(e.pending ? { pending: true } : {}),
          }
        }
      }
      return out
    } catch {
      return {}
    }
  }

  function writeLocalEntries(all: LocalMap): void {
    try {
      localStorage.setItem(storageKey, JSON.stringify(all))
    } catch {
      /* localStorage disabled — server is then the only store */
    }
  }

  /** Load all dispositions, reconciling server (authoritative) with local.
   *
   * Merge rules per key:
   *   • both present  → the server's, whose clock the times are compared on,
   *                     unless the local one was written while this request was
   *                     in flight, or is still `pending` and newer.
   *   • server only   → take the server value.
   *   • local only    → the server *succeeded* and has no such key, so it was
   *                     cleared elsewhere → drop it (don't revive). The
   *                     exceptions are the same two: a write made meanwhile, and
   *                     a still-`pending` one the server hasn't seen yet.
   *
   * Never throws — on a network failure the local cache is returned untouched
   * (absence is NOT treated as a delete in that case).
   */
  async function loadStatuses(): Promise<Marks> {
    const asked = Date.now()
    try {
      const { items } = await api.stateList<TriageStatus>(kind)
      const server: Record<string, LocalEntry> = {}
      for (const it of items) {
        if (it.key && it.value) server[it.key] = { status: it.value, updatedAt: parseTs(it.updated_at) }
      }
      // Re-read local AFTER the await so writes made during the request are seen.
      const local = readLocalEntries()
      const merged: LocalMap = {}
      for (const key of new Set([...Object.keys(local), ...Object.keys(server)])) {
        const l = local[key]
        const s = server[key]
        if (l && (l.updatedAt >= asked || (l.pending && l.updatedAt >= (s?.updatedAt ?? 0)))) {
          merged[key] = l // unsynced local write the server hasn't caught up to
        } else if (s) {
          merged[key] = s
        }
        // local-only & not pending → cleared on another device → drop it.
      }
      writeLocalEntries(merged)
      // Pure read — do NOT markSyncOk (would mask a pending write failure).
      return toMarks(merged)
    } catch {
      // Pure read failure isn't a write failure; leave sync health untouched.
      return toMarks(readLocalEntries())
    }
  }

  /** Persist one subject's disposition. Updates the local cache immediately
   * (timestamped + marked pending), then writes through to the server. Returns
   * `local` when the server could not take it (offline / no database), so the
   * caller can warn the analyst rather than let them believe the team can see it,
   * and `denied` on a 403, after putting the previous mark back. */
  async function saveStatus(id: string, status: TriageStatus, startsAt?: string | null): Promise<SaveResult> {
    const ts = markNow(status, startsAt).updatedAt
    // Write through locally first, marked pending. 'open' is kept as a tombstone
    // (not deleted) so a concurrent loadStatuses can't revive an older server value.
    const before = readLocalEntries()
    const previous = before[id] as LocalEntry | undefined
    before[id] = { status, updatedAt: ts, pending: true }
    writeLocalEntries(before)
    try {
      if (status === 'open') await api.stateDelete(kind, id)
      else await api.statePut(kind, id, status)
      // Confirm sync: clear the pending flag (re-read to keep any newer write).
      const after = readLocalEntries()
      const cur = after[id]
      if (cur && cur.updatedAt === ts) {
        if (status === 'open') delete after[id] // tombstone confirmed → clean up
        else after[id] = { status, updatedAt: ts }
        writeLocalEntries(after)
      }
      markSyncOk(surface)
      return 'saved'
    } catch (e) {
      if ((e as ApiError).status === 403) {
        const after = readLocalEntries()
        if (after[id]?.updatedAt === ts) {
          if (previous) after[id] = previous
          else delete after[id]
          writeLocalEntries(after)
        }
        return 'denied'
      }
      markSyncFailed(surface)
      return 'local'
    }
  }

  /** True when the server-side store is reachable (used to warn that
   * disposition is local-only). Never throws. */
  async function probeSync(): Promise<boolean> {
    // Pure connectivity read: report reachability to the caller but don't touch
    // global sync health — a read succeeding must not clear a write failure (the
    // "reads work, ES has no write" case), and a read failing isn't a write fail.
    try {
      await api.stateList<TriageStatus>(kind)
      return true
    } catch {
      return false
    }
  }

  return {
    getStatusLocal: (id, startsAt) => effective(readLocalEntries()[id], startsAt),
    loadStatuses,
    saveStatus,
    probeSync,
  }
}

// ── instances ───────────────────────────────────────────────────────────────

const triage = createStatusStore('triage_status', 'rst.triageStatus', 'triage')

// Named re-exports keep every existing triage call site unchanged.
export const getStatusLocal = triage.getStatusLocal
export const loadStatuses = triage.loadStatuses
export const saveStatus = triage.saveStatus
export const probeSync = triage.probeSync

/** Disposition for real-time alerts. Separate kind + storage key from triage. */
export const alertStatus = createStatusStore('alert_status', 'rst.alertStatus', 'alerts')
