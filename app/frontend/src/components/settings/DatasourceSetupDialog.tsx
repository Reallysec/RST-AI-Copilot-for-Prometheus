// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { CheckmarkCircle02Icon, Loading03Icon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { GatedButton } from '@/components/gated-button'
import { api } from '@/lib/api'
import { DsFields, DsStatusRow, DsTestNotice } from '@/components/settings/datasource-connection'
import {
  EMPTY_DS, useDsAuth, useDsProbe, type DsKey, type DsSettings,
} from '@/components/settings/datasource-connection-state'
import { Frame, FramePanel } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { FieldGroup } from '@/components/ui/field'
import { useT } from '@/lib/i18n'
import { settingsCopy } from '@/locales/settings'

/*
 * 首次安装引导 —— 只在「这台机器从来没配过 Prometheus」时弹（`/readyz` 的
 * prometheus_configured 为 false）。不填这一项，产品里没有任何一个页面有内容。
 * 配过但此刻连不上 —— 不弹，留给 AppShell 顶部那条横幅。
 *
 * 只问 Prometheus：Alertmanager 和 Grafana 是可选的，稍后在设置页补。
 * 可关闭（「稍后配置」）：客户想先看看产品、先激活 license，都不该被卡在第一屏。
 */
export function DatasourceSetupDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const t = useT(settingsCopy)
  const [draft, setDraft] = useState<DsSettings>(EMPTY_DS)
  const [saving, setSaving] = useState(false)
  const { test, setTest, probeDraft } = useDsProbe('prometheus')

  function patch(key: DsKey, value: string) {
    setDraft((d) => ({ ...d, [key]: value }))
    setTest({ phase: 'idle' })
  }
  const auth = useDsAuth(draft, 'prometheus', patch)

  async function saveAndConnect() {
    setSaving(true)
    try {
      const promOnly = Object.fromEntries(
        Object.entries(draft).filter(([k, v]) => k.startsWith('prometheus.') && v !== ''),
      )
      await api.saveSettings(promOnly)
      toast.success(t('setupOk'))
      // 整页重载：这一步之前每个页面拿到的都是「没有数据源」的空结果。
      window.location.reload()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e))
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t('setupTitle')}</DialogTitle>
          <DialogDescription>{t('setupDesc')}</DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-2.5">
          <Frame dense className="w-full min-w-0">
            <FramePanel className="p-0!">
              <DsStatusRow
                source="prometheus"
                url={draft['prometheus.url']}
                test={test}
                onTest={() => void probeDraft(draft)}
                disabled={saving}
              />
              <FieldGroup className="gap-0 border-t border-border">
                <DsFields
                  source="prometheus"
                  draft={draft}
                  patch={patch}
                  auth={auth.auth}
                  onAuthChange={auth.choose}
                  loading={saving}
                />
              </FieldGroup>
            </FramePanel>
          </Frame>
          <DsTestNotice test={test} />
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={saving}>
            {t('setupLater')}
          </Button>
          {/* 没测通不给存。 */}
          <GatedButton gate="admin" onClick={() => void saveAndConnect()} disabled={saving || test.phase !== 'ok'}>
            <HugeiconsIcon
              icon={saving ? Loading03Icon : CheckmarkCircle02Icon}
              strokeWidth={2}
              className={saving ? 'size-3.5 animate-spin' : 'size-3.5'}
            />
            {saving ? t('setupSaving') : t('setupSave')}
          </GatedButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
