// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, describe, expect, it, vi } from 'vitest'

import { api } from './api'

function respond(status: number, body: unknown) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status })))
}

describe('api.ready (/readyz → Prometheus banner)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('ready on 200', async () => {
    respond(200, { status: 'ready', prometheus_configured: true, prometheus: 'ok' })
    await expect(api.ready()).resolves.toEqual({ ready: true, configured: true })
  })

  it('not ready when the gateway says Prometheus is down or unconfigured', async () => {
    respond(503, { detail: { status: 'not_ready', prometheus: 'unreachable', prometheus_configured: true } })
    await expect(api.ready()).resolves.toEqual({ ready: false, configured: true })
    respond(503, { detail: { status: 'not_ready', prometheus: 'unconfigured', prometheus_configured: false } })
    await expect(api.ready()).resolves.toEqual({ ready: false, configured: false })
  })

  it('a 503 caused only by the database does not blame Prometheus', async () => {
    respond(503, { detail: { status: 'not_ready', db: 'unreachable', prometheus: 'ok', prometheus_configured: true } })
    await expect(api.ready()).resolves.toEqual({ ready: true, configured: true })
  })

  it('a proxy error is not "Prometheus not connected"', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('Bad Gateway', { status: 502 })))
    await expect(api.ready()).rejects.toBeTruthy()
  })
})
