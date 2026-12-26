// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createPrivateKey, randomUUID, sign, constants } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { execFileSync } from 'node:child_process'
import { expect, request, type APIRequestContext, type Page } from '@playwright/test'

/*
 * Shared helpers for the e2e suite. The suite runs against a full stack:
 * docker-compose.prod.yml + docker-compose.lab-demo.yml + deploy/e2e/docker-compose.e2e.yml
 * (see that file). Everything goes through the real gateway behind Caddy.
 */

const _dir = path.dirname(fileURLToPath(import.meta.url))
export const AUTH_DIR = path.join(_dir, '.auth')
export const STATE_PATH = path.join(AUTH_DIR, 'state.json')
export const BASE_URL = process.env.RST_E2E_BASE_URL || 'https://localhost:18443'
export const ADMIN = process.env.RST_E2E_USER || 'admin'
export const PASSWORD = process.env.RST_E2E_PASSWORD || ''
/** The lab's snmpsim container of THIS stack (scenarios are toggled there, not in a shared lab). */
export const LAB_SIM = process.env.RST_E2E_LAB_SIM || 'rst-e2e-lab-snmpsim-1'

/** A logged-in API client (own cookie jar). */
export async function apiAs(username = ADMIN, password = PASSWORD): Promise<APIRequestContext> {
  const ctx = await request.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true })
  const r = await ctx.post('/api/auth/login', { data: { username, password } })
  if (!r.ok()) throw new Error(`login ${username} failed: ${r.status()} ${await r.text()}`)
  return ctx
}

export async function json<T = unknown>(p: Promise<import('@playwright/test').APIResponse>): Promise<T> {
  const r = await p
  if (!r.ok()) throw new Error(`${r.url()} → ${r.status()} ${await r.text()}`)
  return (await r.json()) as T
}

// ── lab scenarios ────────────────────────────────────────────────────────────

/** Toggle a lab fault scenario in this stack's own lab (never the shared one). */
export function scenario(action: 'on' | 'off', name: string): void {
  execFileSync('docker', ['exec', LAB_SIM, 'python', 'labgen.py', action, name], { stdio: 'pipe' })
}

export const PROM = process.env.RST_E2E_PROM || 'rst-ai-copilot-for-prometheus-demo-prometheus'

/** Alerting-rule names Prometheus itself has loaded (asked inside its container: no host port). */
export function promRuleNames(): string[] {
  const out = execFileSync('docker', ['exec', PROM, 'wget', '-qO-', 'http://localhost:9090/api/v1/rules?type=alert'], {
    encoding: 'utf-8',
  })
  const doc = JSON.parse(out) as { data: { groups: { rules: { name: string }[] }[] } }
  return doc.data.groups.flatMap((g) => g.rules.map((r) => r.name))
}

/** Number of series an instant query returns (asked inside the Prometheus container). */
export function promSeriesCount(expr: string): number {
  const out = execFileSync('docker', ['exec', PROM, 'wget', '-qO-', `http://localhost:9090/api/v1/query?query=${encodeURIComponent(expr)}`], {
    encoding: 'utf-8',
  })
  return (JSON.parse(out) as { data: { result: unknown[] } }).data.result.length
}

/** Wait until the gateway lists a firing alert `alertname` on `instance`. */
export async function waitForAlert(api: APIRequestContext, alertname: string, instance: string, timeoutMs = 5 * 60_000): Promise<void> {
  await waitFor(async () => {
    const r = await json<{ alerts: { alertname: string; subject_value?: string; state: string }[] }>(
      api.get(`/api/alerts?limit=200&rule=${encodeURIComponent(alertname)}`),
    )
    return r.alerts.some((a) => a.subject_value === instance && a.state !== 'resolved')
  }, timeoutMs, 10_000)
}

/** Poll until `fn` returns a truthy value (Prometheus scrape + rule `for:` take minutes). */
export async function waitFor<T>(fn: () => Promise<T | null | undefined | false>, timeoutMs: number, stepMs = 5000): Promise<T> {
  const until = Date.now() + timeoutMs
  for (;;) {
    const v = await fn().catch(() => null)
    if (v) return v
    if (Date.now() > until) throw new Error(`condition not met within ${timeoutMs} ms`)
    await new Promise((r) => setTimeout(r, stepMs))
  }
}

/** Expire silences a failed earlier run left behind (comment starts with "e2e"). */
export async function expireE2eSilences(api: APIRequestContext): Promise<void> {
  const r = await json<{ silences: { id: string; comment?: string; status?: { state: string } }[] }>(api.get('/api/silences'))
  for (const s of r.silences ?? []) {
    if (s.comment?.startsWith('e2e') && s.status?.state !== 'expired') await api.delete(`/api/silences/${s.id}`)
  }
}

// ── license (Enterprise specs) ───────────────────────────────────────────────

/** The 8 Enterprise feature ids (src/lib/features.ts); everything else is free. */
export const ENTERPRISE_IDS = [
  'agentic_investigation', 'incident_report', 'scheduled_reports', 'capacity_forecast',
  'sso_oidc', 'audit_forwarding', 'llm_failover', 'offline_issuance',
]

/** `entitled` as /api/license/status reports it when every feature is `on`. */
export const entitledAll = (on: boolean): Record<string, boolean> => Object.fromEntries(ENTERPRISE_IDS.map((f) => [f, on]))

//
// The stack trusts e2e/.auth/license_test_public.pem (deploy/e2e compose). We mint
// an offline token for this host with the matching private key. Only a plain
// (debug) build honours that key; against the shipped image activation fails
// and the Enterprise specs (07) skip themselves.

const PRIV = path.join(AUTH_DIR, 'license_test_private.pem')

function iso(d: Date): string {
  return d.toISOString()
}

export async function mintOfflineLicense(api: APIRequestContext, features: string[] = ['*']): Promise<string> {
  const { host_fingerprint } = await json<{ host_fingerprint: string }>(api.get('/api/license/host-fingerprint'))
  const now = new Date()
  const payload = {
    license_id: `E2E-${randomUUID().slice(0, 8)}`,
    product: 'rst_prometheus_ai_copilot',
    app_id: 'rst_prometheus_ai_copilot',
    license_type: 'enterprise',
    email: 'e2e@example.invalid',
    issue_date: iso(new Date(now.getTime() - 60_000)),
    expiry_date: iso(new Date(now.getTime() + 30 * 86400_000)),
    server_guid: 'UNBOUND',
    max_nodes: -1,
    max_users: -1,
    features,
    version: 2,
    mode: 'offline',
    bound_fingerprint: host_fingerprint,
  }
  const b64 = Buffer.from(JSON.stringify(payload)).toString('base64')
  const sig = sign('sha256', Buffer.from(b64), {
    key: createPrivateKey(fs.readFileSync(PRIV)),
    padding: constants.RSA_PKCS1_PSS_PADDING,
    saltLength: constants.RSA_PSS_SALTLEN_MAX_SIGN,
  })
  return `${b64}.${sig.toString('base64')}`
}

export async function deactivate(api: APIRequestContext): Promise<void> {
  await api.post('/api/license/deactivate')
}

/** A minimal incident-report request: 403 without a license (06), a report with one (07). */
export const INCIDENT = {
  alert: { alertname: 'E2eIncident', instance: 'core-01', severity: 'critical' },
  investigation: { alert_type: 'E2eIncident', severity: 'critical', summary: 'e2e incident report' },
  include_evidence: false,
}

// ── UI ───────────────────────────────────────────────────────────────────────

export async function gotoApp(page: Page, route: string): Promise<void> {
  await page.goto(`/v2${route}`)
  await expect(page.locator('h1').first()).toBeVisible()
}

/** Run-unique suffix, so re-runs against the same stack do not collide. */
export const RUN = Date.now().toString(36).slice(-5)
