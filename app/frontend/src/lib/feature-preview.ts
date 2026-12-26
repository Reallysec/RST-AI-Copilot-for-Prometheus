// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createContext, useContext } from 'react'

import type { PaidFeature } from '@/lib/api'
import { openUpgrade } from '@/lib/entitlements'

/*
 * 预览模式（整页企业版功能、许可不含时照常渲染）的上下文。<FeatureGate/> 提供，
 * 页面里用下面两个 hook —— 见 components/license/feature-gate.tsx。
 */
export const PreviewContext = createContext<PaidFeature | null>(null)

/** 预览中的功能 id；有许可（或不在门后）时为 null。 */
export function usePreviewFeature(): PaidFeature | null {
  return useContext(PreviewContext)
}

/** `if (blocked()) return` —— 预览时弹升级框并返回 true。 */
export function useUpgradeGuard(): () => boolean {
  const feature = useContext(PreviewContext)
  return () => {
    if (!feature) return false
    openUpgrade(feature)
    return true
  }
}
