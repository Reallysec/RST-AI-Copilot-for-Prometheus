// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Page } from '@playwright/test'
import { entitledAll } from './_shared'

/*
 * 许可过期 / 被吊销 / 失联 / 无效都退回开源版：免费功能照常可用、不出锁定横幅，8 项
 * 企业版功能锁着，许可页如实显示状态。网关这一侧由后端单测覆盖；这里把
 * /api/license/status 换成对应的答复（签一张真的过期证要先等过 7 天宽限期），看前端
 * 是否和后端一致。
 */

type Lapsed = 'expired' | 'revoked' | 'heartbeat_lost' | 'invalid'

async function lapsed(page: Page, status: Lapsed) {
  await page.route('**/api/license/status', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        status, license_id: 'E2E-LAPSED', license_type: 'enterprise', email: 'e2e@example.invalid',
        issue_date: '2025-01-01T00:00:00Z', expiry_date: '2026-01-01T00:00:00Z', max_nodes: -1, max_users: -1,
        features: ['*'], product: 'rst_prometheus_ai_copilot', loaded_at: null, last_heartbeat_ok_at: null,
        last_heartbeat_attempt_at: null, last_heartbeat_error: null, load_error: null,
        edition: 'community', entitled: entitledAll(false),
      }),
    }),
  )
}

const CASES: [Lapsed, string][] = [
  ['expired', '许可证已过期'], ['revoked', '许可证已被吊销'], ['heartbeat_lost', '许可证心跳丢失'], ['invalid', '许可证无效'],
]

for (const [status, title] of CASES) {
  test(`${title}：按开源版继续运行`, async ({ page }) => {
    await lapsed(page, status)
    await page.goto('/v2/')
    await expect(page.getByRole('heading', { name: '智能查询' })).toBeVisible()
    await expect(page.getByRole('link', { name: '去激活' })).toHaveCount(0)

    await page.goto('/v2/reports')
    await expect(page.getByRole('group', { name: '报表周期', exact: true })).toBeVisible()
    await expect(page.getByText(/当前为预览/)).toHaveCount(0)
    await expect(page.getByText(/定时生成和推送报表是企业版功能/)).toBeVisible()

    await page.goto('/v2/capacity')
    await expect(page.getByText('容量预测属于企业版，当前为预览')).toBeVisible()

    await page.goto('/v2/license')
    await expect(page.getByText(title)).toBeVisible()
    await expect(page.getByText(/按免费的开源版继续运行/)).toBeVisible()
  })
}
