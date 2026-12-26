// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page } from '@playwright/test'
import { RUN, apiAs, json, promRuleNames, waitFor } from './_shared'

/*
 * 告警规则（开源版可用）：AI 生成不设门；手写 → 校验 → 提交审批 → 批准写回 Prometheus →
 * 回滚；网络规则包安装 / 卸载。
 * 审批、下线、回滚、卸载前都弹产品自己的确认框（AlertDialog），点完按钮再调 acceptConfirm。
 */
const A = `E2eUplinkSaturation${RUN}`
const B = `E2eUplinkErrors${RUN}`

// 确认按钮写的是动作词（批准 / 下线 / 回滚 / 卸载），不是「确定」
async function acceptConfirm(page: Page, contains: string, action: string) {
  const dlg = page.getByRole('alertdialog')
  await expect(dlg).toContainText(contains)
  await dlg.getByRole('button', { name: action, exact: true }).click()
}

async function fetchRules(): Promise<string[]> {
  const api = await apiAs()
  const r = await json<{ rules: { name: string; status: string }[] }>(api.get('/api/alert-rules'))
  await api.dispose()
  return r.rules.filter((x) => x.status === 'active').map((x) => x.name)
}

/** What Prometheus has loaded after the write-back + /-/reload. */
async function promHas(name: string, present: boolean): Promise<void> {
  await waitFor(async () => promRuleNames().includes(name) === present, 30_000, 2000)
}

test('数据回来前后页签不挪位置（否则刚打开就点页签会点空）', async ({ page }) => {
  let release!: () => void
  const held = new Promise<void>((r) => (release = r))
  await page.route('**/api/alert-rules', async (route) => {
    await held
    await route.continue()
  })
  await page.goto('/v2/alert-rules')
  const tabs = page.getByRole('tablist').first()
  await expect(tabs).toBeVisible()
  const before = (await tabs.boundingBox())!.y
  release()
  await expect(page.getByText(/规则写入 .* 热加载/)).toBeVisible()
  expect((await tabs.boundingBox())!.y).toBe(before)
})

test.describe.serial('告警规则：手写 → 审批 → 写回 → 回滚', () => {
  test('开源版：AI 生成可用，没有升级提示', async ({ page }) => {
    await page.goto('/v2/alert-rules')
    await expect(page.getByRole('heading', { name: '告警规则' })).toBeVisible()
    await expect(page.getByText(/规则写入 .* 热加载/)).toBeVisible()
    await expect(page.getByRole('main').getByText(/企业版/)).toHaveCount(0)
    // 需求没写时按钮是灰的，写了就能点；栈里没配大模型，不真的点下去。
    const generate = page.getByRole('button', { name: '生成规则' })
    await expect(generate).toBeDisabled()
    await page.getByLabel('需求').fill('核心交换机上行口带宽超过 80% 持续 5 分钟')
    await expect(generate).toBeEnabled()
  })

  test('手写一条，校验通过后提交审批', async ({ page }) => {
    await page.goto('/v2/alert-rules')
    await page.getByLabel('告警名').fill(A)
    await page.getByLabel('PromQL 表达式').fill(
      'max by (instance, ifName) (rate(ifHCInOctets{job="snmp", ifAlias=~"uplink.*"}[5m]) * 8 / (ifHighSpeed{job="snmp"} * 1e6 > 0)) > 0.95',
    )
    await page.getByLabel('持续时长（for）').fill('5m')
    await page.getByLabel('摘要（annotations.summary）').fill('{{ $labels.instance }} 上行口入向利用率超过 95%')
    await page.getByRole('button', { name: '校验', exact: true }).click()
    await expect(page.getByText('校验通过')).toBeVisible()
    await page.getByRole('button', { name: '提交审批' }).click()
    await expect(page.getByText('已提交，等待审批')).toBeVisible()
  })

  test('批准并写回，Prometheus 热加载', async ({ page }) => {
    await page.goto('/v2/alert-rules')
    await page.getByRole('tab', { name: '规则与审批' }).click()
    const row = page.getByRole('row').filter({ hasText: A })
    await expect(row).toContainText('待审批')
    await row.getByRole('button', { name: '批准并写回' }).click()
    await acceptConfirm(page, A, '批准')
    await expect(page.getByText(/已生效，版本 v\d+/)).toBeVisible()
    await expect(row).toContainText('已生效')
    expect(await fetchRules()).toContain(A)
    await promHas(A, true)
  })

  test('再批一条后回滚到上一版，后加的那条下线', async ({ page }) => {
    // B 走 API 提交和批准（流程同上，不重复点界面）
    const api = await apiAs()
    const { rule } = await json<{ rule: { id: string } }>(
      api.post('/api/alert-rules', {
        data: {
          rule: {
            alert: B,
            expr: 'rate(ifInErrors{job="snmp", ifAlias=~"uplink.*"}[5m]) > 10',
            for: '10m',
            labels: { severity: 'warning' },
            annotations: { summary: 'uplink errors' },
          },
        },
      }),
    )
    await json(api.post(`/api/alert-rules/${rule.id}/approve`))
    await api.dispose()

    await page.goto('/v2/alert-rules')
    await page.getByRole('tab', { name: '版本与回滚' }).click()
    // 版本按新到旧：第一行是当前（含 B），第二行是只有 A 的那一版
    const rows = page.getByRole('row').filter({ has: page.getByRole('cell') })
    await expect(rows.first()).toContainText('当前')
    const previous = rows.nth(1)
    await previous.getByRole('button', { name: '回滚到此版本' }).click()
    await acceptConfirm(page, '回滚到 v', '回滚')
    await expect(page.getByText(/已回滚，新版本 v\d+/)).toBeVisible()
    const active = await fetchRules()
    expect(active).toContain(A)
    expect(active).not.toContain(B)
    await promHas(B, false)
    await promHas(A, true)
  })

  test('下线测试规则（清理）', async ({ page }) => {
    await page.goto('/v2/alert-rules')
    await page.getByRole('tab', { name: '规则与审批' }).click()
    const row = page.getByRole('row').filter({ hasText: A })
    await row.getByRole('button', { name: '下线' }).click()
    await acceptConfirm(page, A, '下线')
    await expect(page.getByText(/已下线，版本 v\d+/)).toBeVisible()
    expect(await fetchRules()).not.toContain(A)
    await promHas(A, false)
  })
})

test('网络规则包：安装后卸载', async ({ page }) => {
  await page.goto('/v2/alert-rules')
  await page.getByRole('tab', { name: '网络规则包' }).click()
  await expect(page.getByText('网络运维规则包')).toBeVisible()
  const install = page.getByRole('button', { name: /^(安装|重新安装)$/ })
  await install.click()
  await expect(page.getByText(/已安装 \d+ 条规则/)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/上次安装 .* 条/)).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'NetworkInterfaceDown' }).first()).toBeVisible()
  // 演示栈的 Prometheus 已经直接挂了规则包；装进托管目录会重复，测完卸掉。
  await page.getByRole('button', { name: '卸载' }).click()
  await acceptConfirm(page, '卸载网络规则包', '卸载')
  await expect(page.getByText('已卸载')).toBeVisible()
})

test.describe('English', () => {
  test.use({ locale: 'en-US' })

  test('Alert rules: AI generation is available without a license', async ({ page }) => {
    await page.goto('/v2/alert-rules')
    await expect(page.getByRole('heading', { name: 'Alert rules' })).toBeVisible()
    await expect(page.getByRole('tab', { name: 'Network rule pack' })).toBeVisible()
    await page.getByLabel('Requirement').fill('Core uplink above 80% for 5 minutes')
    await expect(page.getByRole('button', { name: 'Generate rule' })).toBeEnabled()
  })
})
