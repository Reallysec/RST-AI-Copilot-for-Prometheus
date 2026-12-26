// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useSyncExternalStore } from 'react'
import { getPrefs, PREFS_EVENT } from '@/lib/prefs'

export type Reasoning = 'on' | 'off'

function subscribe(cb: () => void): () => void {
  window.addEventListener(PREFS_EVENT, cb)
  return () => window.removeEventListener(PREFS_EVENT, cb)
}

/** 当前的深度思考偏好；请求体直接带 `reasoning: useThinking()`。 */
export function useThinking(): Reasoning {
  return useSyncExternalStore(
    subscribe,
    () => (getPrefs().thinking === 'on' ? 'on' : 'off'),
    () => 'off',
  )
}
