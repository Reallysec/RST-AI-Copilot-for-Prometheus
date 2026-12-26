// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { PromRule } from '@/lib/alertsApi'

/** The alert-rules editor's flat form ⇄ a Prometheus rule object. */
export interface RuleForm {
  kind: 'alerting' | 'recording'
  name: string
  expr: string
  for: string
  severity: 'critical' | 'warning'
  summary: string
  description: string
  /** other labels, one `key=value` per line */
  extraLabels: string
}

export const EMPTY_FORM: RuleForm = {
  kind: 'alerting', name: '', expr: '', for: '5m', severity: 'warning', summary: '', description: '', extraLabels: '',
}

export function ruleToForm(r: PromRule): RuleForm {
  const { severity, ...rest } = r.labels ?? {}
  return {
    kind: r.record ? 'recording' : 'alerting',
    name: r.alert ?? r.record ?? '',
    expr: r.expr ?? '',
    for: r.for ?? '',
    severity: severity === 'critical' ? 'critical' : 'warning',
    summary: r.annotations?.summary ?? '',
    description: r.annotations?.description ?? '',
    extraLabels: Object.entries(rest).map(([k, v]) => `${k}=${v}`).join('\n'),
  }
}

export function formToRule(f: RuleForm): PromRule {
  const labels: Record<string, string> = {}
  for (const line of f.extraLabels.split('\n')) {
    const i = line.indexOf('=')
    if (i > 0) labels[line.slice(0, i).trim()] = line.slice(i + 1).trim()
  }
  if (f.kind === 'recording') {
    const r: PromRule = { record: f.name.trim(), expr: f.expr.trim() }
    if (Object.keys(labels).length) r.labels = labels
    return r
  }
  const r: PromRule = { alert: f.name.trim(), expr: f.expr.trim(), labels: { ...labels, severity: f.severity } }
  if (f.for.trim()) r.for = f.for.trim()
  const annotations: Record<string, string> = {}
  if (f.summary.trim()) annotations.summary = f.summary.trim()
  if (f.description.trim()) annotations.description = f.description.trim()
  if (Object.keys(annotations).length) r.annotations = annotations
  return r
}
