// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { execFileSync } from 'node:child_process'
import { expect, test, type Page } from '@playwright/test'
import { RUN, apiAs, json, waitFor } from './_shared'

/*
 * 不能漏看告警：处置标记只对当次触发有效；断线期间的告警重连后要补上；只读账号不能处置。
 * 告警直接发给本栈的 Alertmanager（网关每 10 秒取一次），时间可控，不依赖 lab 场景。
 */
const AM = 'rst-ai-copilot-for-prometheus-demo-alertmanager'
const GATEWAY = 'rst-ai-copilot-for-prometheus-gateway'
// 结束时间要早于 Alertmanager 自己的时钟，否则它沿用原来更晚的结束时间，告警不会恢复。
const JUST_NOW = -0.1
const at = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString()

function fire(name: string, start: string, end: string) {
  execFileSync('docker', ['exec', AM, 'amtool', '--alertmanager.url=http://localhost:9093', 'alert', 'add', name,
    'instance=core-01', 'severity=critical', `--start=${start}`, `--end=${end}`], { stdio: 'pipe' })
}

type Row = { fingerprint: string; alertname: string; starts_at: string; ends_at: string | null }
async function stored(name: string, ok: (r: Row) => boolean): Promise<Row> {
  const api = await apiAs()
  try {
    return await waitFor(async () => {
      const r = await json<{ alerts?: Row[]; items?: Row[] }>(api.get('/api/alerts?limit=200'))
      return (r.alerts ?? r.items ?? []).find((a) => a.alertname === name && ok(a))
    }, 60_000, 2000)
  } finally { await api.dispose() }
}

const row = (page: Page, name: string) => page.getByTestId('alert-row').filter({ hasText: name }).first()

test('标为已处置的告警再次触发时重新显示', async ({ page }) => {
  test.setTimeout(3 * 60_000)
  const name = `E2eRefire${RUN}`
  fire(name, at(-10), at(60))
  const first = await stored(name, () => true)
  await page.goto('/v2/alerts')
  await expect(row(page, name)).toBeVisible()
  await row(page, name).getByRole('combobox', { name: '处置状态（团队共享）' }).click()
  await page.getByRole('option', { name: '已处置', exact: true }).click()
  await expect(row(page, name)).toBeHidden()
  await page.reload()
  await expect(page.getByText(/显示已处置 \/ 误报（\d+）/)).toBeVisible()
  await expect(row(page, name)).toBeHidden()

  fire(name, first.starts_at, at(JUST_NOW))                          // resolved
  await stored(name, (a) => !!a.ends_at)
  fire(name, at(5), at(60))                                   // a new firing, well after the mark
  await stored(name, (a) => a.starts_at > first.starts_at)
  await page.reload()
  await expect(row(page, name)).toBeVisible()
  await expect(row(page, name).getByRole('combobox', { name: '处置状态（团队共享）' })).toContainText('未处置')
  fire(name, at(5), at(6))
})

test('网关重启期间的告警，重连后不刷新页面也会出现', async ({ page }) => {
  test.setTimeout(4 * 60_000)
  const name = `E2eMissed${RUN}`
  await page.goto('/v2/alerts')
  await expect(page.getByTestId('alert-row').first()).toBeVisible({ timeout: 60_000 })
  execFileSync('docker', ['stop', GATEWAY], { stdio: 'pipe' })
  fire(name, at(-1), at(60))
  await page.waitForTimeout(12_000)                           // long enough for the page to notice
  execFileSync('docker', ['start', GATEWAY], { stdio: 'pipe' })
  await expect(row(page, name)).toBeVisible({ timeout: 120_000 })
  fire(name, at(-1), at(JUST_NOW))
})

test('只读账号看得到告警，不能改处置状态', async ({ browser }) => {
  const api = await apiAs()
  const username = `viewer-${RUN}`
  const password = `Vw-${RUN}-${Date.now()}`
  const r = await api.post('/api/users', { data: { username, password, role: 'viewer' } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const viewer = await apiAs(username, password)
  const ctx = await browser.newContext({ storageState: await viewer.storageState(), ignoreHTTPSErrors: true, locale: 'zh-CN' })
  try {
    const page = await ctx.newPage()
    await page.goto('/v2/alerts')
    const any = page.getByTestId('alert-row').first()
    await expect(any).toBeVisible({ timeout: 60_000 })
    const dispo = any.getByRole('combobox', { name: '处置状态（团队共享）' })
    if (await dispo.count()) await expect(dispo).toBeDisabled()
  } finally {
    await ctx.close(); await viewer.dispose()
    await api.delete(`/api/users/${username}`); await api.dispose()
  }
})
