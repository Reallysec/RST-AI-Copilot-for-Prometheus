// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'
import type { RealtimeAlert } from '@/lib/api'
import {
  annotationText, applyLiveEvent, buildDisplayItems, catchUpBuffer, catchUpList, formatTs, groupKeyOf, leavesHole, matchesFilters,
} from './alertsFeed'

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

describe('catching up after a reconnect', () => {
  const at = (id: string, minute: number, over: Partial<RealtimeAlert> = {}) => {
    const ts = `2026-09-04T00:${String(minute).padStart(2, '0')}:00.000Z`
    return alert({ alert_id: id, '@timestamp': ts, starts_at: ts, ...over })
  }
  const ids = (l: RealtimeAlert[]) => l.map((a) => a.alert_id)
  const none = new Set<string>()
  const loaded = [at('c', 30), at('b', 20), at('a', 10)]

  it('adds the alerts raised during the gap, newest first', () => {
    const r = { fresh: [at('d', 40), ...loaded], complete: true, touched: none, state: 'open' }
    expect(ids(catchUpList(loaded, r, false))).toEqual(['d', 'c', 'b', 'a'])
    expect(catchUpBuffer([], loaded, r)).toEqual([at('d', 40)])
  })

  it('marks an alert that is gone from the open list as resolved, in place', () => {
    const r = { fresh: [at('c', 30), at('a', 10)], complete: true, touched: none, state: 'open' }
    const list = catchUpList(loaded, r, true)
    expect(ids(list)).toEqual(['c', 'b', 'a'])
    expect(list[1].state).toBe('resolved')
  })

  it('drops it under another state filter, where the reason is not known', () => {
    const r = { fresh: [at('c', 30), at('a', 10)], complete: true, touched: none, state: 'suppressed' }
    expect(ids(catchUpList(loaded, r, false))).toEqual(['c', 'a'])
  })

  it('keeps older loaded pages that the answer does not reach', () => {
    const r = { fresh: [at('d', 40), at('c', 30)], complete: false, touched: none, state: 'open' }
    const list = catchUpList(loaded, r, false)
    expect(ids(list)).toEqual(['d', 'c', 'b', 'a'])
    expect(list[2].state).toBe('active')
  })

  it('starts over when more came in than the answer holds, rather than leave a hole', () => {
    const r = { fresh: [at('f', 50), at('e', 45)], complete: false, touched: none, state: 'open' }
    expect(leavesHole(loaded, r)).toBe(true)
    expect(ids(catchUpList(loaded, r, false))).toEqual(['f', 'e'])
    expect(ids(catchUpList(loaded, r, true))).toEqual(['c', 'b', 'a'])
    expect(ids(catchUpBuffer([], loaded, r))).toEqual(['f', 'e'])
  })

  it('while held: new alerts wait, further pages go to the end, rows stay put', () => {
    const r = { fresh: [at('d', 40), at('c', 30, { state: 'suppressed' }), at('b', 20), at('a', 10), at('z', 5)], complete: true, touched: none, state: '' }
    const list = catchUpList(loaded, r, true)
    expect(ids(list)).toEqual(['c', 'b', 'a', 'z'])
    expect(list[0].state).toBe('suppressed')
    expect(ids(catchUpBuffer([at('x', 35)], loaded, r))).toEqual(['d'])
  })

  it('does not undo events that arrived while the request was under way', () => {
    const live = at('n', 41)
    const r = { fresh: [at('c', 30), at('b', 20), at('a', 10)], complete: true, touched: new Set(['n', 'b']), state: 'open' }
    const list = catchUpList([live, at('c', 30), at('b', 20, { state: 'resolved' }), at('a', 10)], r, false)
    expect(ids(list)).toEqual(['n', 'c', 'b', 'a'])
    expect(list[2].state).toBe('resolved')
  })

  it('fills an empty list even while held', () => {
    const r = { fresh: [at('d', 40)], complete: true, touched: none, state: 'open' }
    expect(ids(catchUpList([], r, true))).toEqual(['d'])
    expect(catchUpBuffer([], [], r)).toEqual([])
  })
})
