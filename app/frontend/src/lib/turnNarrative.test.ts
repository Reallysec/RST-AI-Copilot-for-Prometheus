// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { emptyResultNamesMetrics, sameQuery, showGenerationNarrative } from './turnNarrative'

describe('generation narrative', () => {
  it('stays with the generated query and leaves once the operator replaces it', () => {
    expect(showGenerationNarrative(false)).toBe(true)
    expect(showGenerationNarrative(true)).toBe(false)
  })

  it('names missing metrics only while the generated query is still the one on screen', () => {
    expect(emptyResultNamesMetrics(false, ['up'])).toBe(true)
    expect(emptyResultNamesMetrics(false, [])).toBe(false)
    expect(emptyResultNamesMetrics(true, ['up'])).toBe(false)
  })

  it('treats a re-run of the same expression as unchanged', () => {
    const generated = { expr: 'up', type: 'instant' as const }
    expect(sameQuery(generated, { expr: 'up', type: 'instant' })).toBe(true)
    expect(sameQuery(generated, { expr: ' up ', type: 'instant' })).toBe(true)
    expect(sameQuery(generated, { expr: 'up{job="snmp"} == 0', type: 'instant' })).toBe(false)
    expect(sameQuery(null, generated)).toBe(false)
  })

  it('ignores range fields on an instant query', () => {
    expect(sameQuery(
      { expr: 'up', type: 'instant' },
      { expr: 'up', type: 'instant', start: 'now-1h' },
    )).toBe(true)
    expect(sameQuery(
      { expr: 'up', type: 'range', start: 'now-1h', end: 'now', step: '1m' },
      { expr: 'up', type: 'range', start: 'now-6h', end: 'now', step: '1m' },
    )).toBe(false)
  })
})
