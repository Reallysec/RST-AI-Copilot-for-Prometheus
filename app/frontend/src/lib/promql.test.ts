// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'

import { formatValue, matrixToChart, MAX_CHART_SERIES, varyingLabels, vectorRows, type PromSeries } from './promql'

const s = (instance: string, ifName: string, values: Array<[number, string]>): PromSeries => ({
  metric: { __name__: 'x', instance, ifName, job: 'snmp' },
  values,
})

describe('promql shaping', () => {
  it('legends use only the labels that differ', () => {
    const series = [s('core-01', 'GE1', [[1, '1']]), s('core-01', 'GE2', [[1, '2']])]
    expect(varyingLabels(series)).toEqual(['ifName'])
  })

  it('matrix rows merge timestamps and keep the largest series', () => {
    const many = Array.from({ length: 15 }, (_, i) => s('d', `p${i}`, [[1, String(i)], [2, String(i * 2)]]))
    const { rows, keys } = matrixToChart(many)
    expect(keys).toHaveLength(MAX_CHART_SERIES)
    expect(keys[0].label).toBe('p14')
    expect(rows).toHaveLength(2)
    expect(rows[1].s0).toBe(28)
  })

  it('vector rows sort by value and tolerate NaN', () => {
    const rows = vectorRows([
      { metric: { instance: 'a' }, value: [1, '3'] },
      { metric: { instance: 'b' }, value: [1, 'NaN'] },
      { metric: { instance: 'c' }, value: [1, '10'] },
    ])
    expect(rows.map((r) => r.label)).toEqual(['c', 'a', 'b'])
    expect(rows[2].value).toBeNull()
  })

  it('formats values compactly', () => {
    expect(formatValue(2748819536.9)).toBe('2.75G')
    expect(formatValue(100000)).toBe('100k')
    expect(formatValue(1000)).toBe('1k')
    expect(formatValue(0.000123)).toBe('0.000123')
    expect(formatValue(null)).toBe('—')
  })
})
