// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { format } from 'date-fns'

import { translate } from '@/lib/i18n'
import { componentsCopy } from '@/locales/components'

/** 预设的键就是时长本身（`15m` / `6h` / `7d`），不是一张枚举表。
 *  各页的预设清单不一样（告警要 5 分钟，审计不需要），而键能自解析就不必为此
 *  维护一张全集 —— 也让告警页里已经存下来的视图（`5m` / `6h` / `12h`）继续有效。 */
export type PresetKey = string

export const DEFAULT_PRESETS: PresetKey[] = ['15m', '1h', '24h', '7d', '30d']

const _UNIT_MS: Record<string, number> = { m: 60_000, h: 3_600_000, d: 86_400_000 }
const _UNIT_KEY = { m: 'unitMinute', h: 'unitHour', d: 'unitDay' } as const

export function presetMs(key: string): number | null {
  const m = /^(\d+)([mhd])$/.exec(key.trim())
  return m ? Number(m[1]) * _UNIT_MS[m[2]] : null
}

export function presetLabel(key: string): string {
  const m = /^(\d+)([mhd])$/.exec(key.trim())
  if (!m) return key
  return translate(componentsCopy, 'recentN', {
    n: m[1],
    unit: translate(componentsCopy, _UNIT_KEY[m[2] as 'm' | 'h' | 'd']),
  })
}

export type TimeRange =
  | { kind: 'all' }
  | { kind: 'preset'; preset: PresetKey }
  /** 绝对区间，ISO 字符串。`until` 可缺省表示「到现在」。 */
  | { kind: 'custom'; since: string; until?: string }

/* 序列化成一个字符串。已存的视图、URL 参数、偏好里放的都是它 —— 预设原样是
   `6h`，所以老数据不用迁移；自定义是 `custom:<since>..<until>`。 */
export function serializeRange(v: TimeRange): string {
  if (v.kind === 'all') return ''
  if (v.kind === 'preset') return v.preset
  return `custom:${v.since}..${v.until ?? ''}`
}

export function parseRange(raw: string | null | undefined): TimeRange {
  const s = (raw ?? '').trim()
  if (!s) return { kind: 'all' }
  if (s.startsWith('custom:')) {
    const [since, until] = s.slice('custom:'.length).split('..')
    return since ? { kind: 'custom', since, until: until || undefined } : { kind: 'all' }
  }
  return presetMs(s) ? { kind: 'preset', preset: s } : { kind: 'all' }
}

export const ALL_TIME: TimeRange = { kind: 'all' }

/** 把选择解析成查询用的 since/until。预设在这里才算成时间戳，所以每次调用都是新的。 */
export function resolveRange(v: TimeRange): { since?: string; until?: string } {
  if (v.kind === 'all') return {}
  if (v.kind === 'preset') {
    const ms = presetMs(v.preset)
    return ms ? { since: new Date(Date.now() - ms).toISOString() } : {}
  }
  return { since: v.since, until: v.until }
}

export function rangeLabel(v: TimeRange): string {
  if (v.kind === 'all') return translate(componentsCopy, 'allTime')
  if (v.kind === 'preset') return presetLabel(v.preset)
  const from = new Date(v.since)
  const to = v.until ? new Date(v.until) : null
  return `${format(from, 'MM-dd HH:mm')} → ${to ? format(to, 'MM-dd HH:mm') : translate(componentsCopy, 'now')}`
}
