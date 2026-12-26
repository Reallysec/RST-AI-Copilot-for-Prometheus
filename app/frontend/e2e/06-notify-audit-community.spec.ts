// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { expect, test, type Browser } from '@playwright/test'
import { BASE_URL, INCIDENT, RUN, apiAs, entitledAll, json, scenario, waitFor, waitForAlert } from './_shared'

/*
 * 开源版（不激活许可）：通知目标（两个并列开关，D28/D32）、审计；免费功能真的能用
 * （手动报表、平台自检、分诊、基础调查、建用户）；8 项企业版功能锁着，许可页如实显示。
 * 有许可时的样子在 07。
 */

const viewer = { name: `e2e-viewer-${RUN}`, password: `View-${RUN}-pass` }

type Target = { id: string; name: string; findings: boolean; escalations?: boolean }

async function targets(): Promise<Target[]> {
  const api = await apiAs()
  const r = await json<{ targets: Target[] }>(api.get('/api/notify/config'))
  await api.dispose()
  return r.targets
}

test.describe.serial('通知目标：「接收升级推送」与「订阅 AI 调查结论」两个开关', () => {
  const name = `e2e 网络值班群 ${RUN}`

  test('新增 Webhook 目标：只订阅调查结论，不收升级', async ({ page }) => {
    await page.goto('/v2/notify')
    await expect(page.getByRole('heading', { name: '对外通道' })).toBeVisible()
    await page.getByRole('button', { name: '新增目标' }).click()
    const dlg = page.getByRole('dialog', { name: '新增投递目标' })
    await dlg.getByText('Webhook', { exact: true }).click()
    await dlg.getByLabel('名称').fill(name)
    await dlg.getByLabel('Webhook URL').fill('https://itsm.example.com/hooks/rst-e2e')
    const findings = dlg.getByRole('checkbox', { name: '订阅 AI 调查结论' })
    const escalations = dlg.getByRole('checkbox', { name: '接收告警升级推送' })
    await expect(escalations).toBeChecked() // D28：默认开
    await findings.check()
    await escalations.uncheck()
    await dlg.getByRole('button', { name: '保存' }).click()
    await expect(dlg).toBeHidden()
    const row = page.getByText(name)
    await expect(row).toBeVisible()
    const t = (await targets()).find((x) => x.name === name)
    expect(t).toMatchObject({ findings: true, escalations: false })
  })

  test('反过来：只收升级，不订阅结论（两个开关互不牵连）', async ({ page }) => {
    await page.goto('/v2/notify')
    await page.getByRole('button', { name: `${name} 的操作` }).click()
    await page.getByRole('menuitem', { name: '编辑' }).click()
    const dlg = page.getByRole('dialog', { name: '编辑投递目标' })
    await dlg.getByRole('checkbox', { name: '订阅 AI 调查结论' }).uncheck()
    await dlg.getByRole('checkbox', { name: '接收告警升级推送' }).check()
    await dlg.getByRole('button', { name: '保存' }).click()
    await expect(dlg).toBeHidden()
    const t = (await targets()).find((x) => x.name === name)
    expect(t).toMatchObject({ findings: false, escalations: true })
  })

  test.afterAll(async () => {
    const api = await apiAs()
    for (const t of await targets()) if (t.name.startsWith('e2e ')) await api.delete(`/api/notify/targets/${t.id}`)
    await api.dispose()
  })
})

test('审计：前面的写操作都记下了，能看详情', async ({ page }) => {
  await page.goto('/v2/audit')
  await expect(page.getByRole('heading', { name: '调用审计' })).toBeVisible()
  const table = page.getByRole('table')
  await expect(table.getByText('登录').first()).toBeVisible()
  // 03 / 04 里建过静默、批过规则
  await expect(table.getByText(/静默/).first()).toBeVisible()
  await expect(table.getByText(/规则/).first()).toBeVisible()
  await table.getByRole('button', { name: '查看详情' }).first().click()
  await expect(page.getByRole('dialog')).toBeVisible()
})

test('报表：手动生成免费，定时生成锁定，归档可看', async ({ page }) => {
  await page.goto('/v2/reports')
  await expect(page.getByText(/当前为预览/)).toHaveCount(0)
  await page.getByRole('group', { name: '报表周期', exact: true }).getByRole('button', { name: '日报', exact: true }).click()
  await expect(page.getByText('告警概况').first()).toBeVisible({ timeout: 90_000 })
  // 报表里只有容量预测是企业版：给当前利用率，不给预测列
  await expect(page.getByText('这里是当前利用率。容量预测是企业版功能。').first()).toBeVisible()
  await expect(page.getByRole('columnheader', { name: '预测', exact: true })).toHaveCount(0)
  // 刚生成的这份进了归档，点得开
  await expect(page.getByText('手动', { exact: true }).first()).toBeVisible()
  // 定时生成锁定
  await expect(page.getByText('定时生成和推送报表是企业版功能。在本页手动生成报表不受影响。')).toBeVisible()
  await page.getByRole('button', { name: '了解企业版' }).click()
  await expect(page.getByRole('dialog').getByRole('heading', { name: '定时报表需要企业版' })).toBeVisible()
})

test('平台自检：免费，进页就跑', async ({ page }) => {
  const done = page.waitForResponse((r) => /\/api\/platform\/check/.test(r.url()))
  await page.goto('/v2/platform')
  expect((await done).ok()).toBe(true)
  await expect(page.getByText(/当前为预览/)).toHaveCount(0)
  await expect(page.getByText('需处理').first()).toBeVisible({ timeout: 30_000 })
})

test('8 项企业版功能都没有解锁，其余不在许可状态里', async ({ page }) => {
  const api = await apiAs()
  const s = await json<{ edition: string; entitled: Record<string, boolean> }>(api.get('/api/license/status'))
  expect(s.edition).toBe('community')
  expect(s.entitled).toEqual(entitledAll(false))
  const incident = await api.post('/api/report/incident', { data: INCIDENT })
  expect(incident.status()).toBe(403)
  expect((await incident.json()).code).toBe('incident_report_needs_enterprise')
  const capacity = await api.get('/api/network/capacity?window=1h&horizon_days=30')
  expect(capacity.status()).toBe(403)
  expect(await capacity.json()).toMatchObject({ code: 'feature_needs_enterprise', params: { feature: 'capacity_forecast' } })
  await api.dispose()

  // 侧栏只有容量预测挂锁
  await page.goto('/v2/')
  await expect(page.getByLabel('企业版功能')).toHaveCount(1)
})

test('许可页：开源版', async ({ page }) => {
  await page.goto('/v2/license')
  await expect(page.getByRole('heading', { name: '产品激活' })).toBeVisible()
  await expect(page.getByText(/当前状态：未激活，即免费的开源版/)).toBeVisible()
  await expect(page.getByRole('tab', { name: /离线激活/ })).toBeVisible()
  // 试用入口和兄弟产品在同一处：许可页激活卡上方，以及升级弹窗里的那一行。
  const trial = page.getByRole('main').getByRole('link', { name: '到官网申请试用' })
  await expect(trial).toHaveAttribute('href', 'https://reallysec.com/products/prometheus-ai-copilot/trial')
  await expect(trial).toHaveAttribute('target', '_blank')
})

test('不含企业版模块的构建：许可页没有激活、试用和指纹', async ({ page }) => {
  let askedFingerprint = false
  page.on('request', (r) => { if (r.url().includes('/api/license/host-fingerprint')) askedFingerprint = true })
  await page.route('**/api/license/status', async (route) => {
    const body = await (await route.fetch()).json()
    await route.fulfill({ json: { ...body, status: 'unactivated', edition: 'community', can_activate: false } })
  })
  await page.goto('/v2/license')
  await expect(page.getByText(/这份构建不含企业版功能/)).toBeVisible()
  await expect(page.getByRole('tab', { name: /离线激活/ })).toHaveCount(0)
  await expect(page.getByRole('main').getByRole('link', { name: '到官网申请试用' })).toHaveCount(0)
  expect(askedFingerprint).toBe(false)
})

test('升级弹窗：试用那一行链到官网的试用页，焦点在「导入许可」上', async ({ page }) => {
  await page.goto('/v2/license')
  await expect(page.getByRole('heading', { name: '产品激活' })).toBeVisible()
  await page.evaluate(() => {
    window.dispatchEvent(new CustomEvent('rst:upgrade-needed', { detail: { feature: 'agentic_investigation' } }))
  })
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('heading', { name: '自主调查需要企业版' })).toBeVisible()
  const trial = dialog.getByRole('link', { name: /到官网申请试用/ })
  await expect(trial).toHaveAttribute('href', 'https://reallysec.com/products/prometheus-ai-copilot/trial')
  await expect(trial).toHaveAttribute('target', '_blank')
  await expect(dialog.getByRole('button', { name: '导入许可' })).toBeFocused()
})

test.describe.serial('分诊与基础调查免费（lab 的 core-01 电源故障）', () => {
  test.beforeAll(async () => {
    test.setTimeout(6 * 60_000)
    // 03 用过同一条告警：等它恢复了再开场景，否则 waitForAlert 会认到上一轮的残留，分诊时告警已经没了。
    const api = await apiAs()
    await waitFor(async () => {
      const r = await json<{ alerts: { state: string }[] }>(api.get('/api/alerts?limit=200&rule=NetworkDevicePowerSupplyFailure'))
      return r.alerts.every((a) => a.state === 'resolved')
    }, 5 * 60_000)
    await api.dispose()
    scenario('on', 'hw_fault')
  })

  test.afterAll(() => {
    scenario('off', 'hw_fault')
  })

  test('批量分诊：真实聚类，带设备上下文和降噪面板', async ({ page }) => {
    test.setTimeout(6 * 60_000)
    const api = await apiAs()
    await waitForAlert(api, 'NetworkDevicePowerSupplyFailure', 'core-01')
    await api.dispose()
    await page.goto('/v2/triage')
    await page.getByRole('button', { name: '开始分诊' }).click()
    const cluster = page.getByRole('row').filter({ hasText: 'NetworkDevicePowerSupplyFailure' }).first()
    await expect(cluster).toBeVisible({ timeout: 90_000 })
    await cluster.click()
    const sheet = page.getByRole('dialog').filter({ hasText: 'NetworkDevicePowerSupplyFailure' })
    await expect(sheet.getByText(/受影响设备（\d+）/)).toBeVisible()
    // 设备上下文：台账里的厂商 / 型号 / 角色 / 站点
    const dev = sheet.locator('div').filter({ has: page.locator('code', { hasText: /^core-01$/ }) }).last()
    await expect(dev).toContainText('huawei')
    await expect(dev).toContainText('CE12804')
    await expect(dev).toContainText('core')
    // 降噪面板（这台设备的抖动与重复告警）
    await expect(sheet.getByText('抖动与降噪（这台设备）')).toBeVisible()
    // 没配大模型：不编建议，明说未评分
    await expect(sheet.getByText('没有 AI 建议（未评分）')).toBeVisible()
  })

  test('基础调查：说明是基础版、报告锁定；开着的调查不被实时推送重新发起', async ({ page }) => {
    test.setTimeout(3 * 60_000)
    // 实时告警页每次重渲染都新建 alert 对象；调查曾按对象身份重跑，推送一来就再调一次模型、清掉已出的结果。
    const api = await apiAs()
    await waitForAlert(api, 'NetworkDevicePowerSupplyFailure', 'core-01')
    await api.dispose()
    let streams = 0
    page.on('request', (r) => { if (r.url().includes('/api/investigate-alert/stream')) streams++ })
    await page.goto('/v2/alerts')
    await page.getByTestId('alert-row').filter({ hasText: 'NetworkDevicePowerSupplyFailure' })
      .filter({ hasText: 'core-01' }).first().click()
    await page.getByRole('dialog').filter({ hasText: 'NetworkDevicePowerSupplyFailure' })
      .getByRole('button', { name: '深入调查' }).click()
    await page.waitForTimeout(45_000) // 跨过几轮推送 / 轮询
    expect(streams).toBe(1)

    // 没有许可走单轮的基础调查：给出结果，并说明企业版多了什么
    const dlg = page.getByTestId('investigation-dialog')
    await expect(dlg.getByText(/这是基础调查/)).toBeVisible({ timeout: 60_000 })
    await dlg.getByRole('button', { name: '了解企业版' }).click()
    const upgrade = page.getByRole('dialog').filter({ has: page.getByRole('heading', { name: '自主调查需要企业版' }) })
    await upgrade.getByRole('button', { name: '取消' }).click()
    await expect(dlg).toBeVisible() // 关掉升级框，调查结果还在
    await dlg.getByRole('button', { name: '导出 / 分享' }).click()
    await expect(page.getByRole('heading', { name: '事件报告需要企业版' })).toBeVisible()
  })
})

async function loginAs(browser: Browser, user: string, password: string) {
  const ctx = await browser.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true, locale: 'zh-CN', storageState: { cookies: [], origins: [] } })
  const page = await ctx.newPage()
  await page.goto('/v2/')
  await page.getByLabel('账号').fill(user)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  // 开源核心是 AGPL：登录后不用同意任何协议，直接进首页。
  await expect(page.getByRole('heading', { name: '智能查询' })).toBeVisible()
  return { ctx, page }
}

test('用户与角色：建一个只读账号，它不能写', async ({ page, browser }) => {
  await page.goto('/v2/users')
  await page.getByRole('button', { name: '新建用户' }).click()
  const dlg = page.getByRole('dialog', { name: '新建用户' })
  await dlg.getByLabel('账号').fill(viewer.name)
  await dlg.getByLabel('初始密码').fill(viewer.password)
  await dlg.getByLabel('角色').click()
  await page.getByRole('option', { name: /^只读/ }).click()
  await dlg.getByRole('button', { name: '创建' }).click()
  await expect(page.getByText('账号已创建').first()).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: viewer.name })).toContainText('只读')

  const v = await loginAs(browser, viewer.name, viewer.password)
  await v.page.goto('/v2/silences')
  const btn = v.page.getByRole('button', { name: '新建静默' })
  await expect(btn).toHaveAttribute('aria-disabled', 'true')
  await v.page.goto('/v2/users')
  await expect(v.page.getByRole('button', { name: '新建用户' })).toHaveCount(0)
  // 后端同样拒绝：只读角色的写请求 403
  const r = await v.page.request.post('/api/silences', {
    data: { matchers: [{ name: 'alertname', value: 'x', isRegex: false }], comment: 'e2e', duration_hours: 1 },
  })
  expect(r.status()).toBe(403)
  await v.ctx.close()
})

test.afterAll(async () => {
  const api = await apiAs()
  const r = await json<{ users: { username: string }[] }>(api.get('/api/users'))
  for (const u of r.users) if (u.username.startsWith('e2e-')) await api.delete(`/api/users/${encodeURIComponent(u.username)}`)
  await api.dispose()
})

test.describe('English', () => {
  test.use({ locale: 'en-US' })

  test('Notify, audit and license pages render in English', async ({ page }) => {
    await page.goto('/v2/notify')
    await expect(page.getByRole('button', { name: 'Add a destination' })).toBeVisible()
    await page.goto('/v2/audit')
    await expect(page.getByRole('button', { name: 'Export CSV' })).toBeVisible()
    await page.goto('/v2/license')
    await expect(page.getByText(/Open Source/).first()).toBeVisible()
    await expect(page.getByRole('main').getByRole('link', { name: 'Apply for a trial on reallysec.com' }))
      .toHaveAttribute('href', 'https://reallysec.com/en/products/prometheus-ai-copilot/trial')
  })
})
