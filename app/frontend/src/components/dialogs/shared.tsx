// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { LabelMono } from '@/components/ui/Pill'

/* 调查弹窗和解读弹窗共用的「等宽小标题 + 内容」区块壳（原来两边各抄一份）。 */
export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <LabelMono>{title}</LabelMono>
      {children}
    </section>
  )
}
