// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'

import { api, type ApiError, type NotifyConfig } from '@/lib/api'
import { translate } from '@/lib/i18n'
import { notifyCopy } from '@/locales/notify'

/*
 * 「报告投递（飞书）」这块原来是系统设置页尾的一张卡。渠道多起来之后它自己成了
 * 一屏（目标、记录、发件服务器），搬到了独立页面 `routes/NotifyPage`；这里只留
 * 三个可组合的块，页面负责加载配置和刷新。
 */
export function useNotifyConfig() {
  const [config, setConfig] = useState<NotifyConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setError(null)
    try {
      setConfig(await api.notifyConfig())
    } catch (e) {
      setError((e as ApiError).message || translate(notifyCopy, 'errLoadConfig'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  return { config, setConfig, loading, error }
}
