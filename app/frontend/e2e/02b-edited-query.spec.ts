// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test } from '@playwright/test'

/*
 * 智能查询的两条回归：
 * 1. 没配模型时，点名 `up` 指标不能被字典里的第一条故障示例
 *    （up{job="snmp"} == 0）替换掉。
 * 2. 手改 PromQL 并重新执行后，回答不再引用被丢掉的那条查询；
 *    刷新后从会话里重新打开，保存的是实际执行的表达式。
 *
 * 走真实网关和 Prometheus。大模型不需要。实验室栈和 README 里的
 * Vite + uvicorn 开发栈都能跑：本文件不依赖 snmp 模拟设备。
 */

// A suffix keeps this run's thread distinct from ones earlier runs left in the
// same database. It does not change the keyword match: the question still
// names `up` and matches no fault-example description.
const QUESTION = `show the up metric ${Date.now().toString(36)}`
const EDITED = 'up{job="no-such-job"}'

test('edited PromQL replaces the generated query, on screen and after reload', async ({ page }) => {
  await page.goto('/v2/')
  // By role: once signed in, the account menu button matches the label too.
  const account = page.getByRole('textbox', { name: /Account|账号/ })
  // A cold Vite compile reloads the page once. Wait until the form is the
  // page we will actually submit, then wait until the shell replaces it.
  if (await account.waitFor({ state: 'visible', timeout: 20_000 }).then(() => true).catch(() => false)) {
    await account.fill(process.env.RST_E2E_USER || 'admin')
    await page.getByLabel(/Password|密码/).fill(process.env.RST_E2E_PASSWORD || 'Admin@123')
    await page.getByRole('button', { name: /Sign in|登录/ }).click()
    await expect(account).toBeHidden()
  }
  await page.getByRole('textbox', { name: /Ask the copilot|向 Copilot 提问/ }).fill(QUESTION)
  await page.getByRole('button', { name: /^(Send|发送)$/ }).click()

  await expect(page.getByText('up', { exact: true })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/[1-9]\d* (series|条序列)/)).toBeVisible()
  await expect(page.getByRole('tab', { name: /Chart|图表/ })).toBeVisible()
  await expect(page.getByText(/up\{job="snmp"\} == 0/)).toHaveCount(0)
  await expect(page.getByText(/select no series|匹配不到任何序列/)).toHaveCount(0)

  await page.getByRole('button', { name: /View \/ edit PromQL|查看 \/ 修改 PromQL/ }).click()
  await page.getByRole('textbox', { name: 'PromQL' }).fill(EDITED)
  await page.getByRole('button', { name: /Run PromQL|执行 PromQL/ }).click()

  await expect(page.getByText(/matched no data|没有匹配的数据/)).toBeVisible()
  await expect(page.getByText(/select no series|匹配不到任何序列/)).toHaveCount(0)
  await expect(page.getByText(/Keyword match|关键词生成/)).toHaveCount(0)
  await expect(page.getByText(/Edited|已手改/)).toBeVisible()

  await page.reload()
  // The "+" next to the switcher has the same accessible name. The switcher
  // is the one whose visible label is the current thread.
  await page.getByRole('button', { name: /New conversation|新会话/ }).filter({ hasText: /New conversation|新会话/ }).click()
  await page.getByRole('dialog').getByRole('button', { name: QUESTION }).click()
  await expect(page.getByText(EDITED, { exact: true })).toBeVisible()
  await expect(page.getByText('up', { exact: true })).toHaveCount(0)
})
