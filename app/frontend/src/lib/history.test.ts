// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { afterEach, expect, test, vi } from 'vitest'
import { loadHistory } from './history'
import { setUserScope } from './userScope'

afterEach(() => vi.unstubAllGlobals())

test('loadHistory migrates Elastic-era entries: dsl → promql, index dropped', () => {
  const q = { expr: 'up == 0', type: 'instant' }
  const stored = [
    { id: 'a', ts: 2, question: 'old', index: 'logs-*', dsl: q, confidence: 'high' },
    { id: 'b', ts: 1, question: 'new', promql: q },
    { id: 'c', ts: 0, index: 'no-question' },
  ]
  vi.stubGlobal('localStorage', { getItem: () => JSON.stringify(stored), setItem: () => {}, removeItem: () => {} })
  setUserScope({ authenticated: true, login_enabled: true, sso_enabled: false, user: { username: 'alice' } })

  const got = loadHistory()

  expect(got).toEqual([
    { id: 'a', ts: 2, question: 'old', promql: q, confidence: 'high' },
    { id: 'b', ts: 1, question: 'new', promql: q },
  ])
  expect(got[0]).not.toHaveProperty('index')
  expect(got[0]).not.toHaveProperty('dsl')
})
