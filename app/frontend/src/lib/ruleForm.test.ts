// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'
import { EMPTY_FORM, formToRule, ruleToForm } from './ruleForm'

describe('rule form', () => {
  it('round-trips an alerting rule, keeping extra labels and severity apart', () => {
    const rule = {
      alert: 'LinkDown', expr: 'ifOperStatus == 2', for: '2m',
      labels: { severity: 'critical', team: 'net' },
      annotations: { summary: '{{ $labels.ifName }} down', description: 'd' },
    }
    const f = ruleToForm(rule)
    expect(f).toMatchObject({ kind: 'alerting', severity: 'critical', extraLabels: 'team=net' })
    expect(formToRule(f)).toEqual(rule)
  })

  it('builds a recording rule without for / severity / annotations', () => {
    const f = { ...EMPTY_FORM, kind: 'recording' as const, name: ' job:up:sum ', expr: 'sum(up)', summary: 'x' }
    expect(formToRule(f)).toEqual({ record: 'job:up:sum', expr: 'sum(up)' })
  })

  it('ignores malformed label lines and drops empty optional fields', () => {
    const f = { ...EMPTY_FORM, name: 'A', expr: 'up == 0', for: '', extraLabels: 'oops\n=x\nsite = dc1' }
    expect(formToRule(f)).toEqual({ alert: 'A', expr: 'up == 0', labels: { site: 'dc1', severity: 'warning' } })
  })
})
