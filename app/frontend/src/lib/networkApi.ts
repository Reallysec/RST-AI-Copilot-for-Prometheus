// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/*
 * 网络专项（台账 / 态势 / 覆盖 / 容量 / 降噪）的接口。单独成文件，不往 api.ts 里堆：
 * api.ts 是各流共享的热点文件。后端见 backend/network/routes.py。
 */

export type Role = 'core' | 'aggregation' | 'access' | 'border' | 'firewall'
export type IfPolicy = 'default' | 'critical' | 'ignore'

export interface Device {
  instance: string
  hostname: string
  mgmt_ip: string
  vendor: string
  model: string
  role: string
  site: string
  rack: string
  owner: string
  sys_object_id: string
  sys_descr: string
  ha_configured: boolean
  monitored: boolean
  source: 'discovered' | 'csv' | 'manual'
  pinned: string[]
  last_seen: string | null
  interface_count?: number
}

export interface DeviceInterface {
  instance: string
  if_index: string
  if_name: string
  if_alias: string
  speed_mbps: number | null
  admin_status: number | null
  oper_status: number | null
  policy: IfPolicy
}

export type DeviceDetail = Device & { interfaces: DeviceInterface[] }
export type DeviceEdit = Partial<Pick<Device, 'hostname' | 'mgmt_ip' | 'vendor' | 'model' | 'role' | 'site' | 'rack' | 'owner' | 'ha_configured' | 'monitored'>>

export interface DiscoverResult {
  devices: number
  by_vendor: Record<string, number>
  no_sysobjectid: string[]
  label_mismatch: { instance: string; identified: string; label: string }[]
  created: number
  updated: number
  interfaces: number
}

export interface DiscoverStatus {
  interval_seconds: number
  last: {
    started_at: string
    finished_at: string | null
    trigger: 'scheduled' | 'manual'
    ok: boolean | null
    result: DiscoverResult | null
    error: string
  } | null
  next_at: string | null
}

export interface Capacity {
  model: string
  max_sessions: number
  builtin: boolean
}

export interface VendorInfo {
  id: string
  name_zh?: string
  name_en?: string
  tier?: number
}

export interface IfaceStat {
  instance: string
  ifName: string
  ifAlias: string
  direction?: string | null
  value: number
}

export interface Availability {
  total: number
  up: number
  down: string[]
  ratio: number | null
}

type Section<T> = T | { error: string }

export interface Posture {
  reachability: { icmp: Section<Availability>; snmp: Section<Availability> }
  links: Section<{ total: number; up: number; down: IfaceStat[] }>
  utilization_top: Section<IfaceStat[]>
  errors_top: Section<IfaceStat[]>
  discards_top: Section<IfaceStat[]>
  alerts: Section<{ total: number; critical: number; warning: number; other: number; by_alertname: [string, number][] }>
  mtt: Section<Mtt>
}

export interface MttStats {
  mtta_seconds: number | null
  mttr_seconds: number | null
  total: number
  acked: number
  resolved: number
}

export interface Mtt extends MttStats {
  window_hours: number
  by_severity: (MttStats & { key: string | null })[]
}

export type Verdict = 'ok' | 'warn' | 'fail' | 'unknown'

export interface CoverageCheck {
  id: 'not_collected' | 'not_in_inventory' | 'snmp_failures' | 'missing_description' | 'key_interface_rules' | 'rule_quality'
  verdict: Verdict
  count: number
  items: Record<string, unknown>[]
  rules_by_category?: Record<string, string[]>
  missing_by_category?: Record<string, number>
  key_interfaces?: number
  /** not_collected：台账设备总数 */
  devices?: number
  /** key_interface_rules：缺至少一类告警规则的关键接口数（去重） */
  uncovered_interfaces?: number
  total_rules?: number
}

export interface CapacityItem {
  kind: 'link' | 'cpu' | 'memory' | 'temperature' | 'sessions'
  instance: string
  ifIndex?: string | null
  ifName?: string | null
  ifAlias?: string | null
  direction?: string | null
  current: number
  threshold: number
  slope_per_hour: number
  seconds_to_threshold: number
  eta: number
}

export interface CapacityReport {
  window: string
  horizon_days: number
  generated_at: number
  items: CapacityItem[]
  errors: Record<string, string>
  sessions_without_capacity: string[]
}

export interface FlapItem {
  instance: string
  ifIndex: string
  ifName: string
  ifAlias: string
  changes: number
  policy: IfPolicy
  peer: string
  link: string
}

export interface NoiseReport {
  window: string
  flapping: FlapItem[]
  duplicates: { kind: string; alertname: string; instance?: string; instances?: string[]; count: number; group_by: string[] }[]
  inhibit_suggestions: { id: string; configured: boolean; would_suppress_now: number; snippet: string }[]
  errors: Record<string, string>
}

const enc = encodeURIComponent
const json = (method: string, body: unknown) => ({ method, body: JSON.stringify(body) })

export const networkApi = {
  devices: () => request<{ devices: Device[] }>('/api/network/inventory/devices'),
  device: (instance: string) => request<DeviceDetail>(`/api/network/inventory/devices/${enc(instance)}`),
  createDevice: (body: DeviceEdit & { instance: string }) =>
    request<Device>('/api/network/inventory/devices', json('POST', body)),
  updateDevice: (instance: string, body: DeviceEdit) =>
    request<Device>(`/api/network/inventory/devices/${enc(instance)}`, json('PATCH', body)),
  deleteDevice: (instance: string) =>
    request<{ ok: boolean }>(`/api/network/inventory/devices/${enc(instance)}`, { method: 'DELETE' }),
  setPolicy: (instance: string, ifIndex: string, policy: IfPolicy) =>
    request<{ ok: boolean }>(
      `/api/network/inventory/devices/${enc(instance)}/interfaces/${enc(ifIndex)}/policy`,
      json('PUT', { policy }),
    ),
  discover: () => request<DiscoverResult>('/api/network/inventory/discover', { method: 'POST' }),
  discoverStatus: () => request<DiscoverStatus>('/api/network/inventory/discover/status'),
  importCsv: (text: string) =>
    request<{ created: number; updated: number; errors: string[] }>('/api/network/inventory/import', {
      method: 'POST',
      body: text,
      headers: { 'Content-Type': 'text/csv' },
    }),
  exportUrl: '/api/network/inventory/export.csv',
  vendors: () => request<{ vendors: VendorInfo[]; roles: Role[] }>('/api/network/inventory/vendors'),
  capacities: () => request<{ capacities: Capacity[] }>('/api/network/inventory/capacities'),
  setCapacity: (model: string, max_sessions: number) =>
    request<{ ok: boolean }>('/api/network/inventory/capacities', json('PUT', { model, max_sessions })),
  deleteCapacity: (model: string) =>
    request<{ ok: boolean }>(`/api/network/inventory/capacities/${enc(model)}`, { method: 'DELETE' }),

  posture: () => request<Posture>('/api/network/posture'),
  coverage: () => request<{ checks: CoverageCheck[]; error?: string }>('/api/network/coverage'),
  capacity: (window: string, horizonDays: number) =>
    request<CapacityReport>(`/api/network/capacity?window=${enc(window)}&horizon_days=${horizonDays}`),
  capacityHistory: (item: CapacityItem, window: string) =>
    request<{ points: [number, number][] }>(
      `/api/network/capacity/history?kind=${item.kind}&instance=${enc(item.instance)}` +
        `&direction=${enc(item.direction ?? 'out')}&if_index=${enc(item.ifIndex ?? '')}&window=${enc(window)}`,
    ),
  noise: (window = '10m', instance?: string) =>
    request<NoiseReport>(`/api/network/noise?window=${enc(window)}${instance ? `&instance=${enc(instance)}` : ''}`),
}

/** 时长拆成「单位 + 数」，文案由页面按单位取（durOver / durMin / durHour / durDay）。 */
export function durationParts(seconds: number): { unit: 'over' | 'min' | 'hour' | 'day'; n: string } {
  if (seconds <= 0) return { unit: 'over', n: '0' }
  const h = seconds / 3600
  if (h < 1) return { unit: 'min', n: String(Math.max(1, Math.round(seconds / 60))) }
  if (h < 48) return { unit: 'hour', n: h.toFixed(1) }
  return { unit: 'day', n: (h / 24).toFixed(1) }
}

export function isSectionError<T>(s: Section<T>): s is { error: string } {
  return typeof s === 'object' && s !== null && !Array.isArray(s) && 'error' in s
}
