// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/* 网络运维报表的接口形状（backend/report_agg.py + reports.py）。 */

export type ReportPeriod = 'daily' | 'weekly' | 'monthly'

export interface LinkRow {
  instance: string
  ifName: string
  ifAlias: string
}

export interface ReportSummary {
  alerts: {
    total: number
    severity: { critical: number; warning: number }
    top_alerts: { alertname: string; count: number; severity: string }[]
    top_devices: { instance: string; count: number }[]
    timeline: { ts: number; count: number }[]
    firing_now: { critical: number; warning: number } | null
    degraded: string | null
  }
  links: { links: (LinkRow & { peak: number; avg: number })[]; degraded: string | null }
  errors: {
    errors: (LinkRow & { count: number })[]
    discards: (LinkRow & { count: number })[]
    degraded: string | null
  }
  availability: {
    devices: number
    avg_reachability: number | null
    avg_snmp: number | null
    worst: { instance: string; reachability: number | null; snmp: number | null }[]
    degraded: string | null
  }
  capacity: {
    /** 'utilization' = current ranking only (no license, D30); 'forecast' = licensed fit over the report period (D31). */
    method: string
    horizon_days: number
    fit_window_days?: number | null
    /** Forecast columns only with method 'forecast'; predicted null + insufficient = history shorter than the fit window. */
    links: (LinkRow & { current: number; predicted?: number | null; days_to_threshold?: number | null; insufficient?: boolean })[]
    firewalls: { instance: string; current: number; predicted?: number | null; days_to_threshold?: number | null; insufficient?: boolean }[]
    /** Only from the licensed forecast: device resources reaching their threshold. */
    devices?: { instance: string; kind: string; current: number; threshold: number; predicted: number; days_to_threshold: number }[]
    needs_license?: boolean
    degraded: string | null
  }
  findings: {
    total: number
    by_kind: Record<string, number>
    items: { kind: string; created_at: number; title: string; summary: string; severity: string }[]
    degraded: string | null
  }
}

export interface NetworkReport {
  id?: number | null
  period: ReportPeriod
  label: string
  generated_at: string
  start_at: string
  end_at: string
  markdown: string
  summary: ReportSummary
  degraded: { source: string; label: string; reason: string }[]
  license_status?: string
}

export interface ArchivedReport {
  id: number
  period: ReportPeriod
  source: 'manual' | 'scheduled'
  boundary_key: string | null
  generated_at: string
  start_at: string
  end_at: string
  label: string | null
  created_by: string | null
  degraded: { source: string; label: string; reason: string }[] | null
  health: { prometheus?: boolean; alertmanager?: boolean } | null
  summary?: ReportSummary
  markdown?: string
}
