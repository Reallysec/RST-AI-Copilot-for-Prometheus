// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { translate } from '@/lib/i18n'
import { durationParts, isSectionError } from '@/lib/networkApi'
import { duration, formatCapacityValue, pct, roleLabel } from '@/lib/networkFormat'
import { networkCopy, type NetworkKey } from '@/locales/network'

const t = (k: NetworkKey, p?: Record<string, string | number>) => translate(networkCopy, k, p)

describe('network formatting', () => {
  it('splits durations into a unit the copy can render', () => {
    expect(durationParts(0)).toEqual({ unit: 'over', n: '0' })
    expect(durationParts(90)).toEqual({ unit: 'min', n: '2' })
    expect(durationParts(3 * 3600)).toEqual({ unit: 'hour', n: '3.0' })
    expect(durationParts(5 * 86400)).toEqual({ unit: 'day', n: '5.0' })
    expect(duration(t, 3 * 3600)).toMatch(/3\.0/)
  })

  it('formats capacity values by kind', () => {
    expect(formatCapacityValue('link', 0.8)).toBe('80.0%')
    expect(formatCapacityValue('cpu', 85)).toBe('85.0%')
    expect(formatCapacityValue('temperature', 75)).toBe('75.0°C')
    expect(formatCapacityValue('sessions', 1200.4)).toBe((1200).toLocaleString())
    expect(pct(0.00123, 3)).toBe('0.123%')
  })

  it('labels unknown roles instead of showing the raw value', () => {
    expect(roleLabel(t, 'core')).toBe(t('roleCore'))
    expect(roleLabel(t, '')).toBe(t('roleUnknown'))
  })

  it('tells a failed posture section from data', () => {
    expect(isSectionError({ error: 'x' })).toBe(true)
    expect(isSectionError([])).toBe(false)
    expect(isSectionError({ total: 1, up: 1, down: [], ratio: 1 })).toBe(false)
  })
})
