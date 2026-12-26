// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { defineConfig, devices } from '@playwright/test'

/*
 * E2E — RST AI Copilot for Prometheus, against a full stack (gateway image + Caddy +
 * PostgreSQL + Prometheus/Alertmanager/Grafana + the simulated network lab):
 *
 *   node e2e/license-key.mjs
 *   docker compose --env-file <e2e.env> -p rst-e2e -f docker-compose.prod.yml \
 *     -f docker-compose.lab-demo.yml -f deploy/e2e/docker-compose.e2e.yml up -d --build
 *                                     (from the repo root; <e2e.env>: see deploy/e2e/)
 *   $env:RST_E2E_PASSWORD='...'; npx playwright test               (from app/frontend)
 *
 * Specs run in file order on one worker: several of them change shared state
 * (license edition, lab scenarios, rules) and restore it when done.
 * RST_E2E_BASE_URL overrides the address (default https://localhost:18443,
 * Caddy with its internal CA). Report: e2e/report/  Results: e2e/results.json
 */
export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [
    ['list'],
    ['json', { outputFile: 'e2e/results.json' }],
    ['html', { outputFolder: 'e2e/report', open: 'never' }],
  ],
  use: {
    baseURL: process.env.RST_E2E_BASE_URL || 'https://localhost:18443',
    ignoreHTTPSErrors: true,
    // Headless shell by default; RST_E2E_CHANNEL=chromium / chrome when it cannot be installed.
    channel: process.env.RST_E2E_CHANNEL || undefined,
    launchOptions: process.env.RST_E2E_BROWSER ? { executablePath: process.env.RST_E2E_BROWSER } : undefined,
    // Without a per-user language preference the UI follows navigator.language.
    // Chinese is the default here; English specs set locale 'en-US' themselves.
    locale: 'zh-CN',
    storageState: './e2e/.auth/state.json',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } },
    },
  ],
})
