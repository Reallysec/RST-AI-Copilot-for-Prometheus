// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { RealtimeAlert } from '@/lib/api'

/*
 * The live alert connection. The server does not replay what it sent while the
 * page was disconnected, so a connection that comes back has a gap behind it and
 * `onCaughtUp` tells the page to reload.
 *
 * EventSource retries a dropped connection by itself, but gives up after an HTTP
 * error, such as the proxy's 502 while the gateway restarts. That case is
 * retried here, less and less often: behind an SSO proxy whose session has
 * expired, every try can start another sign-in.
 */

const RETRY_MS = 5_000
const RETRY_MAX_MS = 60_000

export type AlertEvent = Partial<RealtimeAlert> & { alert_id: string }

export function openAlertStream(on: {
  onConnected: (up: boolean) => void
  /** Connected again after a failure. Never called for a normal first open. */
  onCaughtUp: () => void
  onEvent: (ev: AlertEvent) => void
}): () => void {
  let es: EventSource
  let retry: ReturnType<typeof setTimeout> | undefined
  let dropped = false
  let wait = RETRY_MS

  function connect() {
    es = new EventSource('/api/alerts/stream')
    es.onopen = () => {
      wait = RETRY_MS
      on.onConnected(true)
      if (!dropped) return
      dropped = false
      on.onCaughtUp()
    }
    es.onerror = () => {
      dropped = true
      on.onConnected(false)
      if (es.readyState === EventSource.CLOSED) {
        clearTimeout(retry)
        retry = setTimeout(connect, wait)
        wait = Math.min(wait * 2, RETRY_MAX_MS)
      }
    }
    es.onmessage = (e) => {
      let ev: AlertEvent
      try {
        ev = JSON.parse(e.data)
      } catch {
        return
      }
      on.onEvent(ev)
    }
  }

  connect()
  return () => {
    clearTimeout(retry)
    es.close()
  }
}
