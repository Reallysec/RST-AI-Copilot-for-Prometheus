// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useMe, type MeResponse } from '@/lib/auth'
import { useT } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'

/** `write` = 不是只读账号；`admin` = 后端那条路由挂了 require_admin。 */
export type GateLevel = 'write' | 'admin'

export interface GateState {
  allowed: boolean
  /** 不允许时给人看的那句话；允许时是空串。 */
  reason: string
}

/**
 * 这个账号能不能做这一档的操作。
 *
 * 两种「先放行」是刻意的，和 `useCanWrite` 一致：
 * - `/api/me` 还没回来（`me == null`）—— 否则每次进页面按钮都要先灰一下再亮。
 * - `role === null`，即这套部署对这个调用者没有角色意见（ops token、代理头身份）。
 *   那是「按角色出现之前的行为放行，由后端答复」，不是一个角色。
 */
export function gateFor(
  me: Pick<MeResponse, 'role' | 'is_admin'> | null,
  level: GateLevel,
): { allowed: boolean; reasonKey: 'readOnlyRole' | 'adminOnlyAction' | null } {
  if (!me || me.role === null) return { allowed: true, reasonKey: null }
  if (level === 'admin') {
    return me.is_admin
      ? { allowed: true, reasonKey: null }
      : { allowed: false, reasonKey: 'adminOnlyAction' }
  }
  return me.role !== 'viewer'
    ? { allowed: true, reasonKey: null }
    : { allowed: false, reasonKey: 'readOnlyRole' }
}

export function useGate(level: GateLevel): GateState {
  const me = useMe()
  const c = useT(commonCopy)
  const { allowed, reasonKey } = gateFor(me, level)
  return { allowed, reason: reasonKey ? c(reasonKey) : '' }
}

/** 这个账号是不是管理员。等价于 `useGate('admin').allowed`，给需要整块隐藏/说明的地方用。 */
export function useIsAdmin(): boolean {
  return useGate('admin').allowed
}
