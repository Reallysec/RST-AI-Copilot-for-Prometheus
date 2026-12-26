// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { request } from '@/lib/api'

/*
 * Silences, Copilot-managed alerting rules, and the network rule pack.
 * Kept out of api.ts (a shared hot file); same `request` underneath.
 */

export interface SilenceMatcher {
  name: string
  value: string
  isRegex?: boolean
  isEqual?: boolean
}

export interface Silence {
  id: string
  matchers: SilenceMatcher[]
  startsAt: string
  endsAt: string
  createdBy: string
  comment: string
  status: { state: 'active' | 'pending' | 'expired' }
}

export interface PromRule {
  alert?: string
  record?: string
  expr: string
  for?: string
  keep_firing_for?: string
  labels?: Record<string, string>
  annotations?: Record<string, string>
}

export type RuleStatus = 'pending' | 'active' | 'rejected' | 'removed'

export interface ManagedRule {
  id: string
  name: string
  kind: 'alerting' | 'recording'
  rule: PromRule
  status: RuleStatus
  source: 'generated' | 'manual' | null
  question: string | null
  created_by: string | null
  created_at: string
  reviewed_by: string | null
  reviewed_at: string | null
}

export interface RuleVersion {
  version: number
  action: 'approve' | 'remove' | 'rollback'
  rule_ids: string[]
  actor: string | null
  note: string | null
  created_at: string
}

export interface RuleValidation {
  ok: boolean
  errors: string[]
  unverified: boolean
  formatted?: string | null
}

export interface RulesDir {
  dir: string | null
  writable: boolean
}

export interface PackRule {
  key: string
  group: string
  name: string
  kind: 'alerting' | 'recording'
  expr: string
  for?: string
  severity?: string
  summary?: string
  enabled: boolean
  /** recording 规则才有：读它的告警规则（规则包里启用的 + 已审批的），含经其他录制规则间接读的。 */
  depended_by?: string[]
}

export interface RulePackStatus {
  pack: string
  source_version: string
  sha256: string
  installed: boolean
  last_install: { sha256: string; rule_count: number; actor: string | null; installed_at: string } | null
  outdated: boolean
  rules: PackRule[]
  dir: RulesDir
}

const post = (body: unknown) => ({ method: 'POST', body: JSON.stringify(body) })

export const alertsApi = {
  /** First human action on these alerts (MTTA). Best effort — callers ignore failures. */
  ack: (fingerprints: string[]) => request<{ acked: number }>('/api/alerts/ack', post({ fingerprints })),

  silences: (state?: string) =>
    request<{ silences: Silence[] }>(`/api/silences${state ? `?state=${encodeURIComponent(state)}` : ''}`),
  createSilence: (body: {
    matchers?: SilenceMatcher[]
    fingerprint?: string
    duration_hours?: number
    ends_at?: string
    comment: string
  }) => request<{ silenceID: string; matchers: SilenceMatcher[] }>('/api/silences', post(body)),
  expireSilence: (id: string) =>
    request<{ ok: boolean }>(`/api/silences/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  rules: () =>
    request<{ rules: ManagedRule[]; versions: RuleVersion[]; dir: RulesDir; file: string }>('/api/alert-rules'),
  validateRule: (rule: PromRule) => request<RuleValidation>('/api/alert-rules/validate', post({ rule })),
  submitRule: (rule: PromRule, question?: string, source: 'generated' | 'manual' = 'manual') =>
    request<{ rule: ManagedRule; validation: RuleValidation }>('/api/alert-rules', post({ rule, question, source })),
  approveRule: (id: string) =>
    request<{ ok: boolean; version: number }>(`/api/alert-rules/${encodeURIComponent(id)}/approve`, post({})),
  rejectRule: (id: string) =>
    request<{ ok: boolean }>(`/api/alert-rules/${encodeURIComponent(id)}/reject`, post({})),
  removeRule: (id: string) =>
    request<{ ok: boolean; version: number }>(`/api/alert-rules/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  rollback: (version: number) =>
    request<{ ok: boolean; version: number; active: string[] }>('/api/alert-rules/rollback', post({ version })),

  rulePack: () => request<RulePackStatus>('/api/rule-pack'),
  installPack: () => request<{ installed: boolean; rule_count: number }>('/api/rule-pack/install', post({})),
  uninstallPack: () => request<{ installed: boolean }>('/api/rule-pack/uninstall', post({})),
  togglePackRule: (key: string, enabled: boolean) =>
    request<{ key: string; enabled: boolean; reloaded: boolean }>('/api/rule-pack/toggle', post({ key, enabled })),
}

/** Matchers that silence every alert of one alertname on the given devices. */
export function clusterMatchers(alertname: string, instances: string[]): SilenceMatcher[] {
  const m: SilenceMatcher[] = [{ name: 'alertname', value: alertname }]
  if (instances.length === 1) m.push({ name: 'instance', value: instances[0] })
  else if (instances.length > 1)
    m.push({ name: 'instance', value: instances.map(escapeRegex).join('|'), isRegex: true })
  return m
}

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}
