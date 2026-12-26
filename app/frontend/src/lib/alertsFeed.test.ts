// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'
import type { RealtimeAlert } from '@/lib/api'
import { annotationText, applyLiveEvent, buildDisplayItems, formatTs, groupKeyOf, matchesFilters } from './alertsFeed'

function alert(over: Partial<RealtimeAlert> & { alert_id: string }): RealtimeAlert {
  return {
    fingerprint: over.alert_id,
    alertname: 'InterfaceDown',
    rule_id: 'InterfaceDown',
    rule_name: 'InterfaceDown',
    severity: 'critical',
    '@timestamp': '2026-09-04T00:00:00.000Z',
    starts_at: '2026-09-04T00:00:00.000Z',
    state: 'active',
    subject_field: 'instance',
    subject_value: 'sw-01',
    summary: 'Gi0/1 down',
    labels: {},
    annotations: {},
    origin: 'alertmanager',
    ...over,
  }
}

describe('groupKeyOf', () => {
  it('keys on alertname + device', () => {
    expect(groupKeyOf(alert({ alert_id: 'a' }))).toBe('InterfaceDown|sw-01')
    expect(groupKeyOf(alert({ alert_id: 'a', subject_value: null }))).toBe('InterfaceDown|')
  })
})

describe('buildDisplayItems', () => {
  const a = alert({ alert_id: 'a' })
  const b = alert({ alert_id: 'b' })
  const c = alert({ alert_id: 'c', subject_value: 'sw-02' })

  it('emits a flat row per alert when grouping is off', () => {
    const items = buildDisplayItems([a, b, c], false, new Set())
    expect(items).toHaveLength(3)
    expect(items.every((i) => i.kind === 'row')).toBe(true)
  })

  it('only groups a run of two or more consecutive same-key alerts', () => {
    const items = buildDisplayItems([a, b, c], true, new Set())
    expect(items.map((i) => i.kind)).toEqual(['group', 'row'])
    const group = items[0]
    if (group.kind !== 'group') throw new Error('expected a group head')
    expect(group.count).toBe(2)
    expect(group.head).toBe(a)
  })

  it('appends every member as a child row when the group is expanded', () => {
    const key = groupKeyOf(a) + ':' + a.alert_id
    const items = buildDisplayItems([a, b, c], true, new Set([key]))
    expect(items.map((i) => i.kind)).toEqual(['group', 'row', 'row', 'row'])
    expect(new Set(items.map((i) => i.id)).size).toBe(items.length)
  })
})

describe('matchesFilters', () => {
  const a = alert({ alert_id: 'a' })
  const none = { severity: '', state: '', q: '', timeRange: '' }

  it('passes everything when no filter is set', () => {
    expect(matchesFilters(a, none)).toBe(true)
  })

  it('gates on severity and state; open means not resolved', () => {
    expect(matchesFilters(a, { ...none, severity: 'warning' })).toBe(false)
    expect(matchesFilters(a, { ...none, state: 'open' })).toBe(true)
    expect(matchesFilters(alert({ alert_id: 'r', state: 'resolved' }), { ...none, state: 'open' })).toBe(false)
    expect(matchesFilters(a, { ...none, state: 'suppressed' })).toBe(false)
  })

  it('matches free text against alertname, device and summary', () => {
    expect(matchesFilters(a, { ...none, q: 'SW-01' })).toBe(true)
    expect(matchesFilters(a, { ...none, q: 'gi0/1' })).toBe(true)
    expect(matchesFilters(a, { ...none, q: 'nope' })).toBe(false)
  })

  it('drops alerts outside the window', () => {
    expect(matchesFilters(a, none, '2026-09-05T00:00:00.000Z')).toBe(false)
    expect(matchesFilters(a, none, undefined, '2026-09-03T00:00:00.000Z')).toBe(false)
  })
})

describe('applyLiveEvent', () => {
  const a = alert({ alert_id: 'a' })

  it('prepends a new alert and replaces a known one in place', () => {
    const added = applyLiveEvent([a], alert({ alert_id: 'b' }))
    expect(added.isNew).toBe(true)
    expect(added.list.map((x) => x.alert_id)).toEqual(['b', 'a'])
    const changed = applyLiveEvent(added.list, { ...a, state: 'suppressed' })
    expect(changed.isNew).toBe(false)
    expect(changed.list[1].state).toBe('suppressed')
  })

  it('marks a loaded alert resolved and ignores a resolve for an unknown one', () => {
    const r = applyLiveEvent([a], { alert_id: 'a', state: 'resolved' })
    expect(r.list[0].state).toBe('resolved')
    expect(r.list[0].resolved_at).toBeTruthy()
    const same = [a]
    expect(applyLiveEvent(same, { alert_id: 'zz', state: 'resolved' }).list).toBe(same)
  })
})

describe('formatTs', () => {
  it('renders an em dash for a missing value and echoes an unparseable one', () => {
    expect(formatTs()).toBe('—')
    expect(formatTs('not a date')).toBe('not a date')
  })
})

describe('annotationText', () => {
  const zh = alert({
    alert_id: 'a',
    summary: 'Interface HGE1/0/1 on agg-03 is down',
    annotations: {
      summary: 'Interface HGE1/0/1 on agg-03 is down',
      summary_zh: 'agg-03 接口 HGE1/0/1 中断',
      description: 'admin up but operationally down',
      description_zh: '管理状态为 up，但运行状态 down',
    },
  })

  it('shows the rule pack Chinese text in a Chinese UI', () => {
    expect(annotationText(zh, 'summary', 'zh')).toBe('agg-03 接口 HGE1/0/1 中断')
    expect(annotationText(zh, 'description', 'zh')).toBe('管理状态为 up，但运行状态 down')
  })

  it('keeps English in an English UI', () => {
    expect(annotationText(zh, 'summary', 'en')).toBe('Interface HGE1/0/1 on agg-03 is down')
    expect(annotationText(zh, 'description', 'en')).toBe('admin up but operationally down')
  })

  it('falls back to English, then the flat summary, when a rule has no Chinese text', () => {
    const en = alert({ alert_id: 'b', annotations: { summary: 'Gi0/1 down' } })
    expect(annotationText(en, 'summary', 'zh')).toBe('Gi0/1 down')
    expect(annotationText(alert({ alert_id: 'c' }), 'summary', 'zh')).toBe('Gi0/1 down')
    expect(annotationText(alert({ alert_id: 'c' }), 'description', 'zh')).toBe('')
  })
})
