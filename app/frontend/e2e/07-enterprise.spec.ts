// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test } from '@playwright/test'
import { apiAs, deactivate, entitledAll, INCIDENT, json, mintOfflineLicense, scenario, waitFor } from './_shared'

/*
 * 企业版功能，用测试专用授权：e2e/.auth 下的临时密钥签一张离线 license，经许可页
 * 「离线激活」导入（这一步同时是许可页的用例）。只有 debug 构建（plain Python）信任
 * 这把测试公钥，发版镜像不认 —— 对着发版镜像跑时激活失败，本文件整体跳过。
 * 没有许可时的样子在 06。
 *
 * lab 数据：saturation_fast 场景（agg-05 ↔ core-01 15 分钟内涨到 97%）给容量预测一个
 * 真实的趋势；只在本栈自己的 lab 里开，用完关掉。
 */

let licensed = true

test.describe.configure({ mode: 'serial' })

test.beforeAll(() => {
  scenario('on', 'saturation_fast')
})

test.afterAll(async () => {
  scenario('off', 'saturation_fast')
  const api = await apiAs()
  await deactivate(api)
  await api.dispose()
})

test('许可页：离线激活测试 license，版本变为企业版', async ({ page }) => {
  const api = await apiAs()
  const token = await mintOfflineLicense(api)
  await api.dispose()
  await page.goto('/v2/license')
  await page.getByRole('tab', { name: /离线激活/ }).click()
  await page.getByRole('main').getByRole('textbox').first().fill(token)
  // 不勾选同意商业许可协议就不能激活；协议全文能打开看。
  const activate = page.getByRole('main').getByRole('button', { name: '激活', exact: true })
  await expect(activate).toBeDisabled()
  await page.getByRole('button', { name: /企业版商业许可协议 v\d/ }).click()
  await expect(page.getByRole('dialog').getByRole('heading', { name: /Commercial License Agreement/ })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByTestId('license-terms').click()
  const done = page.waitForResponse((r) => r.url().endsWith('/api/license/activate'))
  await activate.click()
  const r = await done
  licensed = r.ok()
  test.skip(!licensed, 'this gateway does not trust the e2e test key (shipped, compiled image)')
  await expect(page.getByText('有效').first()).toBeVisible()
  await expect(page.getByRole('button', { name: '撤销当前 license' })).toBeVisible()

  const check = await apiAs()
  const s = await json<{ edition: string; entitled: Record<string, boolean> }>(check.get('/api/license/status'))
  await check.dispose()
  expect(s.edition).toBe('enterprise')
  expect(s.entitled).toEqual(entitledAll(true))
})

test('事件报告：有许可就能生成', async () => {
  test.skip(!licensed, 'needs the test license')
  const api = await apiAs()
  const r = await json<{ markdown?: string }>(api.post('/api/report/incident', { data: INCIDENT }))
  await api.dispose()
  expect(r.markdown).toBeTruthy()
})

test('定时报表：排期表单可用', async ({ page }) => {
  test.skip(!licensed, 'needs the test license')
  await page.goto('/v2/reports')
  await page.getByRole('button', { name: '查看 定时生成' }).click()
  await expect(page.getByRole('button', { name: '保存排期' })).toBeEnabled()
  await expect(page.getByText(/定时生成和推送报表是企业版功能/)).toHaveCount(0)
})

test('容量预测：lab 的 agg-05 上行口在预测里', async ({ page }) => {
  test.skip(!licensed, 'needs the test license')
  // saturation_fast 需要几分钟的 rate 窗口才有斜率
  test.setTimeout(12 * 60_000) // 下面最多等 10 分钟：一小时内跑过上一轮时，残留数据会先把斜率压成负数
  const api = await apiAs()
  await waitFor(async () => {
    const c = await json<{ items: { instance: string; kind: string }[] }>(api.get('/api/network/capacity?window=1h&horizon_days=30'))
    return c.items.some((i) => i.kind === 'link' && i.instance === 'agg-05')
  }, 10 * 60_000, 15_000)
  await api.dispose()
  await page.goto('/v2/capacity')
  await expect(page.getByText('容量预测属于企业版，当前为预览')).toHaveCount(0)
  await page.getByRole('combobox', { name: '拟合窗口' }).click()
  await page.getByRole('option', { name: '1h' }).click()
  await expect(page.getByRole('row').filter({ hasText: 'agg-05' }).first()).toBeVisible({ timeout: 30_000 })
})

test('报表：周报里的容量预测外推 30 天（D37）', async ({ page }) => {
  test.skip(!licensed, 'needs the test license')
  await page.goto('/v2/reports')
  await page.getByRole('group', { name: '报表周期', exact: true }).getByRole('button', { name: '周报', exact: true }).click()
  // 拟合说明进了标题旁的问号（按钮的可访问名就是那句说明）：照旧核对拟合窗口 7 天、外推 30 天。
  await expect(page.getByRole('button', { name: /按本报表周期（近 7 天）拟合趋势，外推 30 天/ }).first()).toBeVisible({ timeout: 90_000 })
  await expect(page.getByRole('columnheader', { name: '预测', exact: true }).first()).toBeVisible()
  await expect(page.getByText('告警概况').first()).toBeVisible()
})

test.describe('English', () => {
  test.use({ locale: 'en-US' })

  test('License page shows the activated edition', async ({ page }) => {
    test.skip(!licensed, 'needs the test license')
    await page.goto('/v2/license')
    await expect(page.getByText('Valid').first()).toBeVisible()
    await expect(page.getByRole('button', { name: 'Deactivate this license' })).toBeVisible()
  })
})
