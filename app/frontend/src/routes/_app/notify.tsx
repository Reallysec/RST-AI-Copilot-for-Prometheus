// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { createFileRoute } from '@tanstack/react-router'

import { NotifyPage } from '@/pages/NotifyPage'

/** `?tab=audit` 直接打开某个页签 —— 审计页在审计关闭时把人送到这里开开关。 */
export const NOTIFY_TABS = ['targets', 'deliveries', 'smtp', 'audit'] as const
export type NotifyTab = (typeof NOTIFY_TABS)[number]

export interface NotifySearch {
  tab?: NotifyTab
}

export const Route = createFileRoute('/_app/notify')({
  validateSearch: (search: Record<string, unknown>): NotifySearch => ({
    tab: NOTIFY_TABS.includes(search.tab as NotifyTab) ? (search.tab as NotifyTab) : undefined,
  }),
  component: NotifyPage,
})
