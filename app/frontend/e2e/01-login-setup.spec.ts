// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test } from '@playwright/test'
import { ADMIN, PASSWORD } from './_shared'

/*
 * 登录（中英各一条）与首次设置数据源。
 */

test.describe('登录', () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test('中文：错密码报错，正确密码进入智能查询', async ({ page }) => {
    await page.goto('/v2/')
    await expect(page.getByText('登录 AI Copilot for Prometheus')).toBeVisible()
    await page.getByLabel('账号').fill(ADMIN)
    await page.getByLabel('密码', { exact: true }).fill('wrong-password')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText(/账号或密码错误|登录失败次数过多/)
    await page.getByLabel('密码', { exact: true }).fill(PASSWORD)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await expect(page.getByRole('heading', { name: '智能查询' })).toBeVisible()
    await expect(page.getByPlaceholder(/用一句话问/)).toBeVisible()
  })

  test('登录页页脚给出源码地址', async ({ page }) => {
    await page.goto('/v2/')
    await expect(page.getByRole('link', { name: /获取源码/ }))
      .toHaveAttribute('href', 'https://github.com/reallysec/RST-AI-Copilot-for-Prometheus')
  })

  test.describe('English', () => {
    test.use({ locale: 'en-US' })

    test('signs in and lands on the query page', async ({ page }) => {
      await page.goto('/v2/')
      await expect(page.getByText('Sign in to AI Copilot for Prometheus')).toBeVisible()
      await page.getByLabel('Account').fill(ADMIN)
      await page.getByLabel('Password', { exact: true }).fill(PASSWORD)
      await page.getByRole('button', { name: 'Sign in', exact: true }).click()
      await expect(page.getByRole('link', { name: 'Ask AI' })).toBeVisible()
      await expect(page.getByRole('link', { name: 'Alerts', exact: true })).toBeVisible()
      await expect(page.locator('#copilot-composer')).toBeVisible()
    })
  })
})

test('首次设置数据源：测通后保存并连接', async ({ page }) => {
  // 这套栈已经配好了 Prometheus；把 /readyz 换成「从没配过」的答复，走一遍新装机器的弹窗。
  // 测试连接和保存打的是真接口。
  let fresh = true
  await page.route('**/readyz', (route) =>
    fresh
      ? route.fulfill({
          status: 503,
          contentType: 'application/json',
          body: JSON.stringify({ detail: { prometheus: 'unconfigured', prometheus_configured: false } }),
        })
      : route.continue(),
  )
  await page.goto('/v2/')
  const dialog = page.getByRole('dialog', { name: '连接到你的 Prometheus' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('button', { name: '保存并连接' })).toBeDisabled()
  await dialog.getByLabel('地址').fill('http://prometheus:9090')
  await dialog.getByRole('button', { name: '测试连接' }).click()
  await expect(dialog.getByText('已连接', { exact: true })).toBeVisible()
  fresh = false
  await dialog.getByRole('button', { name: '保存并连接' }).click()
  // 保存后整页重载；真实 /readyz 是就绪的，弹窗不再出现。
  await expect(page.getByRole('heading', { name: '智能查询' })).toBeVisible()
  await expect(dialog).toBeHidden()
})
