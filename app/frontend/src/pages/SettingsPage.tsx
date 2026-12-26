// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon } from '@hugeicons/core-free-icons'

import { api } from '@/lib/api'
import { useSettingsDraft } from '@/hooks/useSettingsDraft'
import { DsFields, DsStatusRow, DsTestNotice } from '@/components/settings/datasource-connection'
import {
  DS_KEYS, hasAuth, sourceOf, useDsAuth, useDsProbe, type DsKey, type DsSettings, type Source,
} from '@/components/settings/datasource-connection-state'
import { OnlineUpdateCard } from '@/components/settings/online-update-card'
import { SaveBar } from '@/components/settings/save-bar'
import { SettingsCard } from '@/components/settings/settings-card'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { useT } from '@/lib/i18n'
import { settingsCopy, type SettingsKey } from '@/locales/settings'
import { PageHeader } from '@/components/shell/page-header'
import { AdminOnlyView } from '@/components/gated-button'
import { useIsAdmin } from '@/hooks/useGate'
import { FieldDescription } from '@/components/ui/field'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'

/*
 * Gateway settings — operational config the customer admin can flip without
 * SSH'ing into the gateway. Backed by /api/settings (writes settings.yml +
 * patches os.environ; the data-source clients read the environment on every
 * call, so a save takes effect on the next request).
 *
 * Editable here:
 *   - data sources: prometheus.* / alertmanager.* / grafana.* (DS_KEYS)
 *   - masking_mode
 *
 * 审计 + 多通道转发搬去了「通知」页（`components/settings/audit-card`）。写的是
 * 差量，两个屏各管一段设置互不覆盖。
 */

const SETTINGS_KEYS = [...DS_KEYS, 'masking_mode'] as const

type SettingsBlob = Record<(typeof SETTINGS_KEYS)[number], string>

const MASKING_MODES = ['cloud', 'private', 'airgapped'] as const

const MASKING_KEY: Record<(typeof MASKING_MODES)[number], SettingsKey> = {
  cloud: 'maskCloud',
  private: 'maskPrivate',
  airgapped: 'maskAirgapped',
}

const CARD_TITLE: Record<Source, SettingsKey> = {
  prometheus: 'cardPromTitle',
  alertmanager: 'cardAmTitle',
  grafana: 'cardGrafanaTitle',
}

/*
 * GET /api/settings 也要管理员（里面有 webhook URL、数据源地址和用户名）。非管理员
 * 不挂载下面那个组件：挂载了只会拿一个 403 换一整页错误。
 */
export function SettingsPage() {
  const t = useT(settingsCopy)
  const isAdmin = useIsAdmin()
  if (!isAdmin) return <AdminOnlyView title={t('title')} />
  return <SettingsView />
}

function SettingsView() {
  const t = useT(settingsCopy)
  const [maskingInfo, setMaskingInfo] = useState<{ current_mode: string; available_modes: string[] } | null>(null)

  /* 每个数据源一份探活状态。`idle` 是「这套参数还没验证过」—— 改了该数据源任一
     字段就回到 idle，保存闸跟着关上：存进一个连不上的地址，整站都没有数据。 */
  const prom = useDsProbe('prometheus')
  const am = useDsProbe('alertmanager')
  const grafana = useDsProbe('grafana')
  const probes = { prometheus: prom, alertmanager: am, grafana }

  const { probe: probeProm } = prom
  const { probe: probeAm } = am
  const onLoaded = useCallback(() => {
    void api.maskingInfo().then(setMaskingInfo).catch(() => {})
    // 空参数 = 用当前生效的配置探一次，页面一打开就能看到「连上没有」。
    void probeProm({})
    void probeAm({})
  }, [probeProm, probeAm])

  const beforeSave = useCallback(
    (diff: Record<string, string>) => {
      const touched = new Set(Object.keys(diff).map(sourceOf).filter((s): s is Source => s !== null))
      // 清空地址（不再接这个数据源）不需要先测通。
      const untested = [...touched].filter(
        (s) => probes[s].test.phase !== 'ok' && (diff[`${s}.url`] ?? 'x').trim() !== '',
      )
      return untested.length ? t('mustTestFirst') : null
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [prom.test.phase, am.test.phase, grafana.test.phase, t],
  )

  const {
    draft, patch: patchKey, dirty, loading, saving, error, save, revert,
  } = useSettingsDraft({ keys: SETTINGS_KEYS, beforeSave, onLoaded })

  const patch = useCallback(
    (key: keyof SettingsBlob, value: string) => {
      patchKey(key, value)
      const src = sourceOf(key)
      if (src) probes[src].setTest({ phase: 'idle' })
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [patchKey, prom.setTest, am.setTest, grafana.setTest],
  )
  const promAuth = useDsAuth(draft, 'prometheus', patch)
  const amAuth = useDsAuth(draft, 'alertmanager', patch)
  const auths = { prometheus: promAuth, alertmanager: amAuth }

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />

      {error && (
        <Alert variant="destructive">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {/* 安装后的第一步就在这里 —— 放在最上面。 */}
      <section aria-label={t('secDatasources')} className="flex flex-col gap-5">
        {(['prometheus', 'alertmanager', 'grafana'] as const).map((source) => {
          const p = probes[source]
          const a = hasAuth(source) ? auths[source] : undefined
          return (
            <SettingsCard
              key={source}
              title={t(CARD_TITLE[source])}
              footer={p.test.phase === 'failed' ? <DsTestNotice test={p.test} /> : null}
            >
              <DsStatusRow
                source={source}
                url={draft[`${source}.url`]}
                test={p.test}
                onTest={() => void p.probeDraft(draft as DsSettings)}
                disabled={loading}
              />
              <DsFields
                source={source}
                draft={draft as DsSettings}
                patch={patch as (k: DsKey, v: string) => void}
                auth={a?.auth}
                onAuthChange={a?.choose}
                loading={loading}
              />
            </SettingsCard>
          )
        })}
      </section>

      <section aria-label={t('secDataAccess')}>
        <DataAccessCard draft={draft} patch={patch} maskingInfo={maskingInfo} loading={loading} />
      </section>

      <section aria-label={t('secVersion')}>
        <OnlineUpdateCard />
      </section>

      <SaveBar
        dirty={dirty}
        saving={saving}
        onSave={() => void save()}
        onRevert={() => { revert(); promAuth.reset(); amAuth.reset() }}
      />
    </div>
  )
}

/* ---------------- 数据脱敏 ---------------- */

function DataAccessCard({
  draft,
  patch,
  maskingInfo,
  loading,
}: {
  draft: SettingsBlob
  patch: (k: keyof SettingsBlob, v: string) => void
  maskingInfo: { current_mode: string; available_modes: string[] } | null
  loading: boolean
}) {
  const t = useT(settingsCopy)
  const unavailable =
    maskingInfo != null &&
    draft.masking_mode !== '' &&
    !maskingInfo.available_modes.includes(draft.masking_mode)

  return (
    <SettingsCard title={t('cardDataTitle')}>
      <SettingField title={t('fieldMasking')} last>
        <ToggleGroup
          multiple={false}
          value={draft.masking_mode ? [draft.masking_mode] : []}
          onValueChange={(v) => patch('masking_mode', v[0] ?? '')}
          variant="outline"
          size="sm"
          aria-label={t('fieldMasking')}
        >
          {MASKING_MODES.map((mode) => (
            <ToggleGroupItem
              key={mode}
              value={mode}
              disabled={loading || (maskingInfo ? !maskingInfo.available_modes.includes(mode) : false)}
            >
              {t(MASKING_KEY[mode])}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        {unavailable && (
          <FieldDescription className="text-destructive">
            {t('maskingBlocked', {
              mode: draft.masking_mode,
              available: maskingInfo.available_modes.join(', '),
            })}
          </FieldDescription>
        )}
      </SettingField>
    </SettingsCard>
  )
}
