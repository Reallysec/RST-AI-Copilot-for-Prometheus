// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

/*
 * 网络（开源版免费）：设备台账（自动发现、CSV 导入、接口策略）、运行态势、
 * 监控覆盖（lab 的 acc-11 在台账里但没被采集）、容量预测在开源版锁定（企业版功能）。
 */
const LAB_CSV = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../lab/inventory.csv')

async function openDevice(page: Page, instance: string) {
  await page.goto('/v2/inventory')
  await page.getByPlaceholder('按设备名、型号、站点、负责人筛选').fill(instance)
  await page.getByRole('row').filter({ hasText: instance }).first().click()
}

test.describe.serial('设备台账', () => {
  test('自动发现：从 SNMP 采集目标生成台账', async ({ page }) => {
    await page.goto('/v2/inventory')
    await expect(page.getByRole('heading', { name: '设备台账' })).toBeVisible()
    await page.getByRole('button', { name: '自动发现' }).click()
    await expect(page.getByText(/发现 30 台设备（新增 \d+），\d+ 个接口。/).first()).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText(/^\d+ 台设备$/)).toBeVisible()
    await expect(page.getByRole('row').filter({ hasText: 'core-01' }).first()).toContainText('huawei')
  })

  test('导入 lab 的 inventory.csv：补上只在台账里的 acc-11', async ({ page }) => {
    await page.goto('/v2/inventory')
    await page.locator('input[type=file]').setInputFiles(LAB_CSV)
    await expect(page.getByText(/导入完成：新增 \d+，更新 \d+。/).first()).toBeVisible()
    const row = page.getByRole('row').filter({ hasText: 'acc-11' })
    await expect(row).toBeVisible()
    await expect(row).toContainText('未采集')
  })

  test('接口策略：没描述的口设为「忽略」后，覆盖检查不再点它', async ({ page }) => {
    await openDevice(page, 'acc-01')
    const iface = page.getByRole('row').filter({ hasText: 'Gi1/0/3' })
    await expect(iface).toBeVisible()
    await iface.getByRole('combobox', { name: '告警策略' }).click()
    await page.getByRole('option', { name: '忽略' }).click()
    await expect(iface.getByRole('combobox', { name: '告警策略' })).toContainText('忽略')

    await page.goto('/v2/coverage')
    await expect(page.getByText('接口缺描述').first()).toBeVisible({ timeout: 30_000 })
    const undescribed = (dev: string) => page.getByRole('listitem').filter({ hasText: dev }).filter({ hasText: 'Gi1/0/3' })
    await expect(undescribed('acc-02')).toBeVisible()
    await expect(undescribed('acc-01')).toHaveCount(0)

    // 改回默认
    await openDevice(page, 'acc-01')
    await iface.getByRole('combobox', { name: '告警策略' }).click()
    await page.getByRole('option', { name: '默认' }).click()
    await expect(iface.getByRole('combobox', { name: '告警策略' })).toContainText('默认')
  })
})

test('监控覆盖：acc-11 在台账里但没被采集（未纳管 → 注意）', async ({ page }) => {
  await page.goto('/v2/coverage')
  await expect(page.getByRole('heading', { name: '监控覆盖' })).toBeVisible()
  await expect(page.getByText('台账里有但没被采集').first()).toBeVisible({ timeout: 30_000 })
  const item = page.getByRole('listitem').filter({ hasText: 'acc-11' })
  await expect(item).toContainText('台账：未纳管')
  await expect(item).toContainText('C9200L-48P-4X')
  // 首页总览的监控覆盖卡：未采集 1 台
  await page.goto('/v2/')
  const covCard = page.getByRole('main').getByRole('link').filter({ hasText: '监控覆盖' })
  await expect(covCard).toContainText('1 台未采集')
  await expect(covCard).toContainText('%')
  await covCard.click()
  await expect(page).toHaveURL(/\/v2\/coverage/)
})

test('运行态势：可达率、链路、告警与 MTTA / MTTR', async ({ page }) => {
  await page.goto('/v2/posture')
  await expect(page.getByRole('heading', { name: '运行态势' })).toBeVisible()
  await expect(page.getByText('设备可达率')).toBeVisible()
  await expect(page.getByText(/ICMP · \d+\/\d+ 可达/)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText('带宽利用率 TOP 10')).toBeVisible()
  await expect(page.getByText(/MTTA \/ MTTR/)).toBeVisible()
})

test('容量预测：开源版锁定为预览', async ({ page }) => {
  await page.goto('/v2/capacity')
  await expect(page.getByRole('heading', { name: '容量预测' })).toBeVisible()
  await expect(page.getByText('容量预测属于企业版，当前为预览')).toBeVisible()
  await expect(page.getByRole('link', { name: '导入许可' })).toBeVisible()
  // 点「刷新」不发请求，直接弹升级框
  await page.getByRole('main').getByRole('button', { name: '刷新', exact: true }).click()
  await expect(page.getByRole('dialog').getByRole('heading', { name: '容量预测需要企业版' })).toBeVisible()
})

test.describe('English', () => {
  test.use({ locale: 'en-US' })

  test('Inventory, coverage and posture render in English', async ({ page }) => {
    await page.goto('/v2/inventory')
    await expect(page.getByRole('button', { name: 'Discover' })).toBeVisible()
    await expect(page.getByRole('row').filter({ hasText: 'acc-11' })).toBeVisible()
    await page.goto('/v2/coverage')
    await expect(page.getByText(/acc-11/).first()).toBeVisible({ timeout: 30_000 })
    await page.goto('/v2/capacity')
    await expect(page.getByRole('link', { name: /license/i }).first()).toBeVisible()
  })
})
