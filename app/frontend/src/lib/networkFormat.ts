// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { type Translate, uiLocale } from '@/lib/i18n'
import { durationParts, type CapacityItem } from '@/lib/networkApi'
import type { NetworkKey } from '@/locales/network'

/* 网络页的数值 / 时长 / 角色格式化。文案一律走 network 文案包。 */

const ROLE_KEY: Record<string, NetworkKey> = {
  core: 'roleCore',
  aggregation: 'roleAggregation',
  access: 'roleAccess',
  border: 'roleBorder',
  firewall: 'roleFirewall',
}

export function roleLabel(t: Translate<NetworkKey>, role: string): string {
  return t(ROLE_KEY[role] ?? 'roleUnknown')
}

const DURATION_KEY = { over: 'durOver', min: 'durMin', hour: 'durHour', day: 'durDay' } as const

export function duration(t: Translate<NetworkKey>, seconds: number): string {
  const { unit, n } = durationParts(seconds)
  return t(DURATION_KEY[unit], { n })
}

export function pct(v: number, digits = 1): string {
  return `${(v * 100).toFixed(digits)}%`
}

/** 容量页的数值：链路是 0–1 比例，CPU/内存是百分数，温度摄氏，会话是条数。 */
export function formatCapacityValue(kind: CapacityItem['kind'], v: number): string {
  if (kind === 'link') return pct(v)
  if (kind === 'temperature') return `${v.toFixed(1)}°C`
  if (kind === 'sessions') return Math.round(v).toLocaleString(uiLocale())
  return `${v.toFixed(1)}%`
}
