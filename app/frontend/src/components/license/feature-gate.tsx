// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useContext, type ReactNode } from 'react'
import { Link } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { Key01Icon, LicenseIcon, SquareLock02Icon } from '@hugeicons/core-free-icons'

import { Alert, AlertAction, AlertDescription, AlertTitle } from '@/components/reui/alert'
import { Button } from '@/components/ui/button'
import type { PaidFeature } from '@/lib/api'
import { useEntitlements } from '@/lib/entitlements'
import { PreviewContext } from '@/lib/feature-preview'
import { useT } from '@/lib/i18n'
import { upgradeCopy, type UpgradeKey } from '@/locales/upgrade'

/*
 * 整页企业版功能的门（目前只有容量预测）—— 预览模式：许可不含这项时，页面照常渲染，
 * 标题下加一条横幅（<PageHeader/> 画）说明「能看、不能运行」。
 *
 * 页面里会自动发请求的地方用 usePreviewFeature() 跳过，按钮调 useUpgradeGuard()：
 * 预览时直接弹升级框、不发请求（两个 hook 在 lib/feature-preview.ts）。
 * 后端 403 → 升级弹窗的兜底仍在。
 *
 * 用法：路由里 `<FeatureGate feature="capacity_forecast"><CapacityPage /></FeatureGate>`。
 */

export function FeatureGate({ feature, children }: { feature: PaidFeature; children: ReactNode }) {
  const { can, ready } = useEntitlements()
  // 状态没回来之前 can() 恒为 true：先渲染页面的话，会自动发请求的页面会先打一个
  // 403、弹出升级框。只有首次打开要等这一下，之后状态常驻。
  if (!ready) return null
  return <PreviewContext.Provider value={can(feature) ? null : feature}>{children}</PreviewContext.Provider>
}

/** 预览横幅，由 <PageHeader/> 画在标题下面；有许可时不渲染。 */
export function PreviewBanner() {
  const feature = useContext(PreviewContext)
  const t = useT(upgradeCopy)
  if (!feature) return null
  const name = t(`fName_${feature}` as UpgradeKey)
  return (
    <Alert variant="info" role="note">
      <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} aria-hidden="true" />
      <AlertTitle>{t('previewTitle', { feature: name })}</AlertTitle>
      <AlertDescription>{t('previewDesc')}</AlertDescription>
      <AlertAction className="flex-wrap">
        <Button variant="outline" size="sm" render={<Link to="/license" hash="editions" />}>
          <HugeiconsIcon icon={LicenseIcon} strokeWidth={2} data-icon="inline-start" aria-hidden="true" />
          {t('compare')}
        </Button>
        <Button size="sm" render={<Link to="/license" />}>
          <HugeiconsIcon icon={Key01Icon} strokeWidth={2} data-icon="inline-start" aria-hidden="true" />
          {t('importLicense')}
        </Button>
      </AlertAction>
    </Alert>
  )
}
