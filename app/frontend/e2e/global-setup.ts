// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import fs from 'node:fs'
import path from 'node:path'
import { ADMIN, PASSWORD, STATE_PATH, apiAs, deactivate, json, promSeriesCount, waitFor } from './_shared'

/*
 * Log in once and hand the session cookie to every spec (storageState), and
 * start from the open source edition (no license): a previous run may have left the test
 * license active. Password from the environment only:
 *   $env:RST_E2E_PASSWORD='...'; npx playwright test
 */
export default async function globalSetup() {
  if (!PASSWORD) {
    throw new Error(
      'e2e needs RST_E2E_PASSWORD (and RST_E2E_USER if not admin).\n' +
        "  PowerShell:  $env:RST_E2E_PASSWORD='<gateway admin password>'; npx playwright test",
    )
  }
  const api = await apiAs(ADMIN, PASSWORD)
  await deactivate(api)
  // A freshly started stack is "up" before it has data: the lab's SNMP job scrapes
  // every 30 s, so rate()/increase() queries (the English keyword query in 02, the
  // rule-pack and posture pages) stay empty until two scrapes landed, and the alert
  // list stays empty until the gateway's first Alertmanager poll. Wait for both.
  await waitFor(async () => promSeriesCount('rate(ifHCInOctets{job="snmp"}[5m])') > 0, 3 * 60_000, 3000)
  await waitFor(async () => (await json<{ last_ok: number | null }>(api.get('/api/alerts/sync/status'))).last_ok, 60_000, 2000)
  fs.mkdirSync(path.dirname(STATE_PATH), { recursive: true })
  await api.storageState({ path: STATE_PATH })
  await api.dispose()
}
