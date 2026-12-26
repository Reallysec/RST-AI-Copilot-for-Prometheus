// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'
import { filterCommands } from '@/lib/commandFilter'

const cmds = [
  { label: '批量分诊', keywords: 'triage fenzhen alert 告警 批量', hint: '/triage' },
  { label: '告警规则', keywords: 'alert rule gaojing guize promql', hint: '/alert-rules' },
  { label: '新建查询', keywords: 'new query xinjian 新建' },
]

describe('filterCommands', () => {
  it('returns everything for an empty / whitespace query', () => {
    expect(filterCommands(cmds, '')).toHaveLength(3)
    expect(filterCommands(cmds, '   ')).toHaveLength(3)
  })

  it('matches the Chinese label', () => {
    expect(filterCommands(cmds, '分诊').map((c) => c.label)).toEqual(['批量分诊'])
  })

  it('matches pinyin / english keywords, case-insensitively', () => {
    expect(filterCommands(cmds, 'PROMQL').map((c) => c.label)).toEqual(['告警规则'])
  })

  it('matches the hint (route path)', () => {
    expect(filterCommands(cmds, '/triage').map((c) => c.label)).toEqual(['批量分诊'])
  })

  it('requires every term, not just one (AND, not OR)', () => {
    expect(filterCommands(cmds, 'alert rule')).toHaveLength(1)
    expect(filterCommands(cmds, 'rule triage')).toHaveLength(0)
  })

  it('does not mutate or alias the input array', () => {
    const out = filterCommands(cmds, '')
    expect(out).not.toBe(cmds)
  })
})
