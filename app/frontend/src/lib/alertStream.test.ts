// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { openAlertStream } from './alertStream'

class FakeSource {
  static CLOSED = 2
  static all: FakeSource[] = []
  readyState = 0
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  onmessage: ((e: { data: string }) => void) | null = null
  constructor() { FakeSource.all.push(this) }
  close() { this.readyState = 2 }
}

const handlers = { onConnected: vi.fn(), onCaughtUp: vi.fn(), onEvent: vi.fn() }

beforeEach(() => {
  vi.useFakeTimers()
  FakeSource.all = []
  vi.stubGlobal('EventSource', FakeSource)
})
afterEach(() => {
  vi.clearAllMocks()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('openAlertStream', () => {
  it('asks for a reload after a reconnect, not on the first open', () => {
    openAlertStream(handlers)
    const es = FakeSource.all[0]
    es.onopen!()
    expect(handlers.onCaughtUp).not.toHaveBeenCalled()
    es.onerror!()
    expect(handlers.onConnected).toHaveBeenLastCalledWith(false)
    es.onopen!()
    expect(handlers.onConnected).toHaveBeenLastCalledWith(true)
    expect(handlers.onCaughtUp).toHaveBeenCalledTimes(1)
  })

  it('opens a new connection when the browser gave up on the old one', () => {
    openAlertStream(handlers)
    const first = FakeSource.all[0]
    first.readyState = FakeSource.CLOSED // e.g. a 502 from the proxy during a restart
    first.onerror!()
    vi.advanceTimersByTime(5000)
    expect(FakeSource.all).toHaveLength(2)
    FakeSource.all[1].onopen!()
    expect(handlers.onCaughtUp).toHaveBeenCalledTimes(1)
  })

  it('waits longer after each failed try, up to a minute, and starts over once connected', () => {
    const fail = () => {
      const es = FakeSource.all[FakeSource.all.length - 1]
      es.readyState = FakeSource.CLOSED
      es.onerror!()
    }
    const waited = () => {
      const n = FakeSource.all.length
      let s = 0
      while (FakeSource.all.length === n && s < 600) { vi.advanceTimersByTime(1000); s += 1 }
      return s
    }
    openAlertStream(handlers)
    expect([1, 2, 3, 4, 5, 6].map(() => { fail(); return waited() })).toEqual([5, 10, 20, 40, 60, 60])
    FakeSource.all[FakeSource.all.length - 1].onopen!()
    fail()
    expect(waited()).toBe(5)
  })

  it('stops for good when closed, and skips what it cannot read', () => {
    const close = openAlertStream(handlers)
    const es = FakeSource.all[0]
    es.onmessage!({ data: 'not json' })
    expect(handlers.onEvent).not.toHaveBeenCalled()
    es.onmessage!({ data: '{"alert_id":"a"}' })
    expect(handlers.onEvent).toHaveBeenCalledWith({ alert_id: 'a' })
    es.readyState = FakeSource.CLOSED
    es.onerror!()
    close()
    vi.advanceTimersByTime(60_000)
    expect(FakeSource.all).toHaveLength(1)
  })
})
