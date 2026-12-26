// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { alertStatus, statusFor, type Marks } from './triageStatus'

const KEY = 'rst.alertStatus'
let local: Record<string, string>
let items: Array<{ key: string; value: string; updated_at: string | null }>
let putStatus: number
let online: boolean

beforeEach(() => {
  local = {}
  items = []
  putStatus = 200
  online = true
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => local[k] ?? null,
    setItem: (k: string, v: string) => { local[k] = v },
    removeItem: (k: string) => { delete local[k] },
  })
  vi.stubGlobal('window', new EventTarget())
  vi.stubGlobal('fetch', async (_url: string, init?: RequestInit) => {
    if (!online) throw new TypeError('offline')
    if (init?.method) return new Response(JSON.stringify({ ok: true, detail: 'x' }), { status: putStatus })
    return new Response(JSON.stringify({ items }))
  })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('statusFor', () => {
  const marks: Marks = { fp1: { status: 'handled', updatedAt: Date.parse('2026-12-01T08:00:00Z') } }

  it('applies a mark to the firing it was set on', () => {
    expect(statusFor(marks, 'fp1', '2026-12-01T07:59:00Z')).toBe('handled')
  })

  it('ignores a mark older than the current firing', () => {
    expect(statusFor(marks, 'fp1', '2026-12-05T02:00:00Z')).toBe('open')
  })

  it('compares moments, not text, across time zones and nanoseconds', () => {
    expect(statusFor(marks, 'fp1', '2026-12-01T15:59:00.123456789+08:00')).toBe('handled')
    expect(statusFor(marks, 'fp1', '2026-12-01T16:03:00+08:00')).toBe('open')
  })

  it('reads a time without a zone as UTC, like the backend', () => {
    expect(statusFor(marks, 'fp1', '2026-12-01T08:03:00')).toBe('open')
    expect(statusFor(marks, 'fp1', '2026-12-01T07:59:59')).toBe('handled')
  })

  it('allows for a Prometheus clock up to two minutes ahead of the database, and no more', () => {
    expect(statusFor(marks, 'fp1', '2026-12-01T08:01:30Z')).toBe('handled')
    expect(statusFor(marks, 'fp1', '2026-12-01T08:02:01Z')).toBe('open')
  })

  it('keeps the mark when the start time is unknown', () => {
    expect(statusFor(marks, 'fp1', null)).toBe('handled')
    expect(statusFor(marks, 'other', null)).toBe('open')
  })
})

describe('alertStatus store', () => {
  it('returns the server time of each mark', async () => {
    items = [{ key: 'fp1', value: 'fp', updated_at: '2026-12-01T08:00:00+00:00' }]
    expect(await alertStatus.loadStatuses()).toEqual({
      fp1: { status: 'fp', updatedAt: Date.parse('2026-12-01T08:00:00Z') },
    })
  })

  it('a mark set with a slow browser clock still covers the firing on screen', async () => {
    vi.useFakeTimers({ now: Date.parse('2026-12-01T07:00:00Z') })
    const startsAt = '2026-12-01T08:00:00Z'
    expect(await alertStatus.saveStatus('fp1', 'handled', startsAt)).toBe('saved')
    expect(alertStatus.getStatusLocal('fp1', startsAt)).toBe('handled')
  })

  it('trusts the server time over a confirmed local one from a fast browser clock', async () => {
    local[KEY] = JSON.stringify({ fp1: { status: 'handled', updatedAt: Date.now() - 1000 } })
    items = [{ key: 'fp1', value: 'handled', updated_at: '2026-12-01T08:00:00Z' }]
    const marks = await alertStatus.loadStatuses()
    expect(marks.fp1.updatedAt).toBe(Date.parse('2026-12-01T08:00:00Z'))
  })

  it('takes the mark back when the server refuses it', async () => {
    const before = { fp1: { status: 'escalated', updatedAt: 5 } }
    local[KEY] = JSON.stringify(before)
    putStatus = 403
    expect(await alertStatus.saveStatus('fp1', 'handled')).toBe('denied')
    expect(await alertStatus.saveStatus('fp2', 'fp')).toBe('denied')
    expect(JSON.parse(local[KEY])).toEqual(before)
  })

  it('keeps the mark on this machine when the server cannot be reached', async () => {
    online = false
    expect(await alertStatus.saveStatus('fp1', 'handled')).toBe('local')
    expect(JSON.parse(local[KEY]).fp1).toMatchObject({ status: 'handled', pending: true })
  })
})
