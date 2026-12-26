// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/**
 * 企业版功能 id 的前端镜像 —— 唯一真源是后端 `backend/editions.py`，
 * `test_editions.py` 盯着两边的 id 和顺序对得上。没列在这里的功能开源版都有，不设门。
 */
export const ENTERPRISE_FEATURES = [
  'agentic_investigation',
  'incident_report',
  'scheduled_reports',
  'capacity_forecast',
  'sso_oidc',
  'audit_forwarding',
  'llm_failover',
  'offline_issuance',
] as const

export type PaidFeature = (typeof ENTERPRISE_FEATURES)[number]
