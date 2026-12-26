// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page, type Route } from '@playwright/test'

/*
 * 首页示例问题的「让 AI 再想几个角度」，不依赖网关和真模型：/api 全部由这里替身。
 * 每点一次都要花一次 AI 额度，所以想出来的角度要留得住，也不能同时发两个请求。
 * 不连网关也能跑：npx playwright test --config=playwright.mock.config.ts
 */

const ME = {
  authenticated: true, login_enabled: true, sso_enabled: false, is_admin: true, role: 'admin',
  multi_user: false, user: { username: 'admin', roles: ['admin'], source: 'local' },
  app_version: 'test',
}

function json(route: Route, body: unknown) {
  return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
}

/* /api 全部替身；onAngles 在返回「想出来的角度」之前调用，用来卡住请求。 */
async function stubApi(page: Page, onAngles: () => Promise<void> = async () => {}) {
  await page.addInitScript(() => {
    localStorage.setItem('rst.uiPrefs', JSON.stringify({ lang: 'zh', updatedAt: Date.now() }))
  })
  await page.route((url) => url.pathname.startsWith('/api/') || url.pathname === '/readyz', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/readyz') return json(route, { status: 'ok', prometheus_configured: true })
    if (path === '/api/me') return json(route, ME)
    if (path === '/api/license/status') return json(route, { status: 'valid', edition: 'enterprise', entitled: {} })
    if (path.startsWith('/api/conversations')) return json(route, { conversations: [] })
    if (path === '/api/suggest-angles') {
      await onAngles()
      const body = `data: ${JSON.stringify({ type: 'angle', text: '替身角度甲' })}\n\ndata: ${JSON.stringify({ type: 'done' })}\n\n`
      return route.fulfill({ status: 200, contentType: 'text/event-stream', body })
    }
    // 概览、提问等其余接口与这里的用例无关，按失败处理。
    return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not stubbed"}' })
  })
}

test('suggested angles survive switching cards, and only one request runs at a time', async ({ page }) => {
  let requests = 0
  let release = () => {}
  const held = new Promise<void>((resolve) => { release = resolve })
  await stubApi(page, async () => {
    requests += 1
    await held
  })

  await page.goto('/v2/')
  const card = (text: string) => page.locator('main button[aria-expanded]').filter({ hasText: text })
  const first = card('网络现在有没有异常？')
  const second = card('链路是不是快跑满了？')
  const more = page.getByRole('button', { name: /让 AI 再想几个角度|在想…/ })
  const angle = page.getByRole('button', { name: /替身角度甲/ })

  await first.click()
  await more.click()
  await expect.poll(() => requests).toBe(1)

  // 还在想的时候切到别的卡片：不能再发一个。
  await second.click()
  await expect(second).toHaveAttribute('aria-expanded', 'true')
  await expect(more).toBeDisabled()

  // 结果记在发起的那个问题上，不串到当前打开的卡片。
  release()
  await expect(more).toBeEnabled()
  await expect(angle).toHaveCount(0)

  // 收起再展开，角度还在，也没有再花一次调用。
  await first.click()
  await expect(angle).toBeVisible()
  await first.click()
  await expect(angle).toHaveCount(0)
  await first.click()
  await expect(angle).toBeVisible()
  expect(requests).toBe(1)
})

test('a draft goes into the ask box once and does not come back after sending or in a new conversation', async ({ page }) => {
  await stubApi(page)
  await page.goto('/v2/')
  const box = page.locator('#copilot-composer')

  await page.locator('main button[aria-expanded]').filter({ hasText: '网络现在有没有异常？' }).click()
  await page.getByRole('button', { name: '都不是我想问的，自己写一句…' }).click()
  await expect(box).toHaveValue('网络现在有没有异常？')
  await expect(box).toBeFocused()

  // 发出去之后提问框挪到对话下面，里面应该是空的。
  await box.press('Enter')
  await expect(page.getByRole('group', { name: '我' })).toBeVisible()
  await expect(box).toHaveValue('')

  // 打了一半的字不跟进新会话。
  await box.fill('没发出去的半句')
  await page.getByRole('button', { name: '开始新会话' }).filter({ hasNotText: /\S/ }).first().click()
  await expect(page.locator('main button[aria-expanded]').first()).toBeVisible()
  await expect(box).toHaveValue('')
})

test('starting a new query from the command palette clears the draft', async ({ page }) => {
  await stubApi(page)
  await page.goto('/v2/')
  const box = page.locator('#copilot-composer')
  await box.fill('随便问一句')
  await box.press('Enter')
  await expect(page.getByRole('group', { name: '我' })).toBeVisible()

  await box.fill('没发出去的半句')
  await page.keyboard.press('Control+k')
  await page.getByRole('option', { name: /新建会话/ }).click()
  await expect(page.locator('main button[aria-expanded]').first()).toBeVisible()
  await expect(box).toHaveValue('')
})

test('the top progress bar shows for a page change but not for a deep-link cleanup', async ({ page }) => {
  await stubApi(page)
  // 记下进度线出现过几次：它只留几百毫秒，直接断言会漏。
  await page.addInitScript(() => {
    const w = window as unknown as { bars: number }
    w.bars = 0
    new MutationObserver((records) => {
      for (const r of records) for (const n of r.addedNodes) {
        if (n instanceof Element && n.matches('.fixed.top-0.h-0\\.5')) w.bars += 1
      }
    }).observe(document, { childList: true, subtree: true })
  })
  const bars = () => page.evaluate(() => (window as unknown as { bars: number }).bars)

  await page.goto('/v2/alerts?rule=x')
  await expect(page).toHaveURL(/\/v2\/alerts$/)
  await page.waitForTimeout(500)
  expect(await bars()).toBe(0)

  // 拖慢目标页的代码，保证这次换页看得见等待。
  await page.route(/SilencesPage/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400))
    await route.continue()
  })
  await page.getByRole('link', { name: '静默' }).click()
  await expect.poll(bars).toBe(1)
  await expect(page.locator('.fixed.top-0.h-0\\.5')).toHaveCount(0)
})
