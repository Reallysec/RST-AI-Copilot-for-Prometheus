// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page } from '@playwright/test'
import { RUN, apiAs, expireE2eSilences, json, scenario, waitForAlert } from './_shared'

/*
 * 实时告警 → 分诊（行内处置）→ 静默 → 撤销。
 *
 * 告警来自 lab 的 hw_fault 场景（core-01 电源 2 故障，规则 for: 1m）：只在本栈自己的
 * lab 里开，测完关掉。处置状态是团队共享的，测完改回「未处置」。
 */
const ALERT = 'NetworkDevicePowerSupplyFailure'
const DEVICE = 'core-01'

function alertRow(page: Page) {
  return page.getByTestId('alert-row').filter({ hasText: ALERT }).filter({ hasText: DEVICE }).first()
}

async function setDispo(page: Page, label: string) {
  await alertRow(page).getByRole('combobox', { name: '处置状态（团队共享）' }).click()
  await page.getByRole('option', { name: label, exact: true }).click()
}

/** Start from 未处置: dispositions are shared server state and outlive a failed run. */
test.beforeAll(async () => {
  test.setTimeout(6 * 60_000)
  scenario('on', 'hw_fault')
  const api = await apiAs()
  await waitForAlert(api, ALERT, DEVICE)
  const { items } = await json<{ items: { key: string }[] }>(api.get('/api/state/alert_status'))
  for (const it of items) await api.delete(`/api/state/alert_status/${encodeURIComponent(it.key)}`)
  await expireE2eSilences(api)
  await api.dispose()
})

test.afterAll(() => scenario('off', 'hw_fault'))

test.describe.serial('实时告警 → 分诊 → 静默 → 撤销', () => {
  const comment = `e2e ${RUN} core-01 电源模块更换`

  test('实时告警里有这条告警，行内分诊为「已处置」', async ({ page }) => {
    await page.goto('/v2/alerts')
    await expect(page.getByRole('heading', { name: '实时告警' })).toBeVisible()
    await expect(alertRow(page)).toBeVisible({ timeout: 60_000 })
    await setDispo(page, '已处置')
    // 已处置的默认收起；刷新后（服务端共享状态）勾上「显示已处置 / 误报」能看到，状态仍是已处置
    await expect(alertRow(page)).toBeHidden()
    await page.reload()
    // 隐藏条数写在开关文字上：「显示已处置 / 误报（n）」
    await expect(page.getByText(/显示已处置 \/ 误报（\d+）/)).toBeVisible()
    await page.getByText('显示已处置 / 误报').first().click()
    await expect(alertRow(page).getByRole('combobox', { name: '处置状态（团队共享）' })).toContainText('已处置')
    await setDispo(page, '未处置')
    await expect(alertRow(page).getByRole('combobox', { name: '处置状态（团队共享）' })).toContainText('未处置')
  })

  test('从告警详情建静默', async ({ page }) => {
    await page.goto('/v2/alerts')
    await alertRow(page).click()
    const sheet = page.getByRole('dialog').filter({ hasText: ALERT })
    await expect(sheet).toBeVisible()
    await sheet.getByRole('button', { name: '静默', exact: true }).click()
    const dlg = page.getByRole('dialog', { name: '新建静默' })
    await expect(dlg).toBeVisible()
    await expect(dlg.getByText(/按这条告警的全部标签匹配/)).toBeVisible()
    await dlg.getByPlaceholder('例如：GE1/0/1 割接，预计 2 小时').fill(comment)
    await dlg.getByRole('button', { name: '创建静默' }).click()
    await expect(page.getByText(/已创建静默/)).toBeVisible()
  })

  test('静默页能看到并撤销', async ({ page }) => {
    await page.goto('/v2/silences')
    const row = page.getByRole('row').filter({ hasText: comment })
    await expect(row).toBeVisible()
    await expect(row).toContainText(`alertname=${ALERT}`)
    await expect(row).toContainText(`instance=${DEVICE}`)
    await expect(row).toContainText('生效中')
    // 撤销前弹产品自己的确认框（AlertDialog）
    await row.getByRole('button', { name: '撤销' }).click()
    const confirmDlg = page.getByRole('alertdialog')
    await expect(confirmDlg).toContainText('撤销这条静默')
    await confirmDlg.getByRole('button', { name: '撤销' }).click()
    await expect(page.getByText('已撤销静默')).toBeVisible()
    await expect(page.getByRole('row').filter({ hasText: comment })).toHaveCount(0)
  })
})

test.describe('English', () => {
  test.use({ locale: 'en-US' })

  test('Live alerts and the silences list render', async ({ page }) => {
    await page.goto('/v2/alerts')
    await expect(page.getByRole('heading', { name: 'Alerts', exact: true })).toBeVisible()
    await expect(alertRow(page)).toBeVisible({ timeout: 60_000 })
    await page.goto('/v2/silences')
    await expect(page.getByRole('heading', { name: 'Silences' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'New silence' })).toBeVisible()
  })
})
