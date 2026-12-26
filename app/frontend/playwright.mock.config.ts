// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { defineConfig, devices } from '@playwright/test'

/*
 * 不连网关、不连 Prometheus：Vite 提供页面，用例自己把 /api 换成替身。只跑下面
 * testMatch 里的用例；正式的 e2e（playwright.config.ts）仍打完整的栈。
 *
 *   npx playwright test --config=playwright.mock.config.ts
 */
const PORT = Number(process.env.VITE_PORT) || 5173

export default defineConfig({
  testDir: './e2e',
  testMatch: ['10-chat-angles.spec.ts', '11-update-notes.spec.ts'],
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: 'zh-CN',
    channel: process.env.RST_E2E_CHANNEL || undefined,
    viewport: { width: 1440, height: 900 },
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  projects: [{ name: 'desktop', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/v2/`,
    reuseExistingServer: true,
    timeout: 60_000,
  },
})
