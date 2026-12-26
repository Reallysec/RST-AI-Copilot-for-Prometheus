// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useGate } from '@/hooks/useGate'
import { STATUS_ORDER, statusLabel, type TriageStatus } from '@/lib/triageStatus'
import { cn } from '@/lib/utils'

/*
 * 行内处置下拉，实时告警和分诊队列共用。处置是团队共享的，只读账号改不了（后端
 * 也会 403）：和 GatedButton 一样保持可聚焦、说得出原因，只是打不开。
 * 外层吞掉点击，选状态不会顺带打开这一行的详情。
 */
export function StatusSelect({ status, onStatus, label, className, renderValue = statusLabel }: {
  status: TriageStatus
  onStatus: (s: TriageStatus) => void
  label: string
  className?: string
  renderValue?: (s: TriageStatus) => ReactNode
}) {
  const gate = useGate('write')
  return (
    <div onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
      <Select value={status} onValueChange={(v) => { if (gate.allowed) onStatus((v ?? status) as TriageStatus) }}>
        <SelectTrigger
          size="sm"
          className={cn(className, !gate.allowed && 'opacity-60 cursor-not-allowed')}
          aria-label={label}
          aria-disabled={!gate.allowed || undefined}
          title={gate.allowed ? undefined : gate.reason}
          onPointerDown={(e) => { if (!gate.allowed) e.preventDefault() }}
          onKeyDown={(e) => { if (!gate.allowed && e.key !== 'Tab') e.preventDefault() }}
        >
          <SelectValue>{(v) => renderValue(String(v) as TriageStatus)}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          {STATUS_ORDER.map((s) => <SelectItem key={s} value={s}>{statusLabel(s)}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
  )
}
