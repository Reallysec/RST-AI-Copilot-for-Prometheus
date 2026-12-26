// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { defineConfig, devices } from '@playwright/test'

/*
 * The query-edit spec against the README dev servers (Vite :5173 proxying
 * the gateway on :8000). The full-stack config in playwright.config.ts keeps
 * the lab suite; this one does not wait on snmp_exporter.
 *
 *   RST_E2E_PASSWORD=Admin@123 npx playwright test --config=playwright.dev.config.ts
 */
export default defineConfig({
  testDir: './e2e',
  testMatch: '02b-edited-query.spec.ts',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.RST_E2E_BASE_URL || 'http://127.0.0.1:5173',
    locale: 'en-US',
    channel: process.env.RST_E2E_CHANNEL || 'chrome',
    viewport: { width: 1440, height: 900 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'desktop', use: { ...devices['Desktop Chrome'] } }],
})
