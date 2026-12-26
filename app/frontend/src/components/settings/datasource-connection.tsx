// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, Database02Icon, Loading03Icon, PlugSocketIcon,
} from '@hugeicons/core-free-icons'

import { GatedButton } from '@/components/gated-button'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { IconTile } from '@/components/reui/icon-tile'
import { Input } from '@/components/ui/input'
import {
  Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle,
} from '@/components/ui/item'
import { Switch } from '@/components/ui/switch'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { useT } from '@/lib/i18n'
import { settingsCopy } from '@/locales/settings'
import {
  hasAuth, verifyTlsOn, type DsAuth, type DsKey, type DsSettings, type DsTestState, type Source,
} from './datasource-connection-state'

/*
 * 数据源连接表单本体 —— 设置页的三张卡和首次安装弹窗共用这一份。
 * 一行一个数据源：图标砖 + 名称 + 状态 Badge + 动作按钮。
 */

const NAME: Record<Source, string> = {
  prometheus: 'Prometheus',
  alertmanager: 'Alertmanager',
  grafana: 'Grafana',
}

const PLACEHOLDER: Record<Source, string> = {
  prometheus: 'http://prometheus:9090',
  alertmanager: 'http://alertmanager:9093',
  grafana: 'https://grafana.example.com',
}

export function DsStatusRow({
  source,
  url,
  test,
  onTest,
  disabled,
}: {
  source: Source
  url: string
  test: DsTestState
  onTest: () => void
  disabled?: boolean
}) {
  const t = useT(settingsCopy)
  const status =
    test.phase === 'ok'
      ? { variant: 'success-light' as const, label: t('connOk') }
      : test.phase === 'failed'
        ? { variant: 'destructive-light' as const, label: t('connFail') }
        : test.phase === 'testing'
          ? { variant: 'secondary' as const, label: t('connTesting') }
          : { variant: 'warning-light' as const, label: t('connUnverified') }

  return (
    <Item className="items-center px-4 py-3">
      <ItemMedia className="translate-y-0! self-center!">
        <IconTile variant="soft" size="sm">
          <HugeiconsIcon icon={Database02Icon} strokeWidth={2} className="size-4" />
        </IconTile>
      </ItemMedia>
      <ItemContent className="min-w-0 gap-0">
        <ItemTitle className="w-full min-w-0 gap-2">
          <span className="truncate">{NAME[source]}</span>
          <Badge size="sm" variant={status.variant}>{status.label}</Badge>
        </ItemTitle>
        <ItemDescription className="line-clamp-1 font-mono text-xs">
          {url.trim() || t('noUrlYet')}
          {test.phase === 'ok' && test.version ? ` · v${test.version}` : ''}
        </ItemDescription>
      </ItemContent>
      <ItemActions className="ml-auto shrink-0 justify-end">
        {/* 后端只给管理员测 —— 在按钮上就挡住，两个入口共用这一行。 */}
        <GatedButton
          gate="admin"
          variant="outline"
          size="sm"
          onClick={onTest}
          disabled={disabled || test.phase === 'testing'}
        >
          <HugeiconsIcon
            icon={test.phase === 'testing' ? Loading03Icon : PlugSocketIcon}
            strokeWidth={2}
            className={test.phase === 'testing' ? 'size-3.5 animate-spin' : 'size-3.5'}
          />
          {test.phase === 'testing' ? t('testing') : t('testConnection')}
        </GatedButton>
      </ItemActions>
    </Item>
  )
}

/** 地址 / 认证方式 / 凭据（+ https 才出现的 TLS 开关）；Grafana 是地址 + 数据源 UID。 */
export function DsFields({
  source,
  draft,
  patch,
  auth,
  onAuthChange,
  loading,
}: {
  source: Source
  draft: DsSettings
  patch: (k: DsKey, v: string) => void
  auth?: DsAuth
  onAuthChange?: (a: DsAuth) => void
  loading?: boolean
}) {
  const t = useT(settingsCopy)
  const urlKey = `${source}.url` as DsKey
  const id = (f: string) => `ds-${source}-${f}`

  const urlField = (last: boolean, hint?: string) => (
    <SettingField title={t('fieldUrl')} hint={hint} labelFor={id('url')} last={last}>
      <Input
        id={id('url')}
        value={draft[urlKey]}
        onChange={(e) => patch(urlKey, e.target.value)}
        placeholder={PLACEHOLDER[source]}
        disabled={loading}
        className="font-mono text-xs"
      />
    </SettingField>
  )

  if (!hasAuth(source)) {
    return (
      <>
        {urlField(false, t('grafanaUrlDesc'))}
        <SettingField title={t('fieldDatasourceUid')} hint={t('datasourceUidDesc')} labelFor={id('uid')} last>
          <Input
            id={id('uid')}
            value={draft['grafana.datasource_uid']}
            onChange={(e) => patch('grafana.datasource_uid', e.target.value)}
            placeholder="prometheus"
            disabled={loading}
            className="font-mono text-xs"
          />
        </SettingField>
      </>
    )
  }

  const isHttps = draft[urlKey].trim().toLowerCase().startsWith('https://')
  const current = auth ?? 'none'
  return (
    <>
      {urlField(false)}

      <SettingField title={t('fieldAuth')} contentClassName="@md/field-group:w-auto" last={current === 'none' && !isHttps}>
        <div className="flex @md/field-group:justify-end">
          <ToggleGroup
            multiple={false}
            value={[current]}
            onValueChange={(v) => v[0] && onAuthChange?.(v[0] as DsAuth)}
            variant="outline"
            size="sm"
            aria-label={t('fieldAuth')}
            disabled={loading}
          >
            <ToggleGroupItem value="none">{t('authNone')}</ToggleGroupItem>
            <ToggleGroupItem value="basic">{t('authBasic')}</ToggleGroupItem>
            <ToggleGroupItem value="bearer">{t('authBearer')}</ToggleGroupItem>
          </ToggleGroup>
        </div>
      </SettingField>

      {current === 'bearer' && (
        <SettingField title={t('fieldToken')} hint={t('tokenDesc')} labelFor={id('token')} last={!isHttps}>
          <Input
            id={id('token')}
            type="password"
            value={draft[`${source}.bearer_token`]}
            onChange={(e) => patch(`${source}.bearer_token`, e.target.value)}
            disabled={loading}
            autoComplete="new-password"
            className="font-mono text-xs"
          />
        </SettingField>
      )}

      {current === 'basic' && (
        <>
          <SettingField title={t('fieldUser')} labelFor={id('user')}>
            <Input
              id={id('user')}
              value={draft[`${source}.user`]}
              onChange={(e) => patch(`${source}.user`, e.target.value)}
              disabled={loading}
              autoComplete="off"
            />
          </SettingField>
          <SettingField title={t('fieldPassword')} labelFor={id('password')} last={!isHttps}>
            <Input
              id={id('password')}
              type="password"
              value={draft[`${source}.password`]}
              onChange={(e) => patch(`${source}.password`, e.target.value)}
              disabled={loading}
              autoComplete="new-password"
            />
          </SettingField>
        </>
      )}

      {/* TLS 开关只在 https 地址下出现 —— http 上它无处生效。 */}
      {isHttps && (
        <SettingField
          title={t('fieldVerifyTls')}
          hint={t('verifyTlsDesc')}
          labelFor={id('verify')}
          contentClassName="@md/field-group:w-auto"
          last
        >
          <div className="flex @md/field-group:justify-end">
            <Switch
              id={id('verify')}
              checked={verifyTlsOn(draft[`${source}.verify_tls`])}
              onCheckedChange={(v) => patch(`${source}.verify_tls`, v ? 'true' : 'false')}
              disabled={loading}
            />
          </div>
        </SettingField>
      )}
    </>
  )
}

/** 探活失败的原因。 */
export function DsTestNotice({ test }: { test: DsTestState }) {
  if (test.phase !== 'failed') return null
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>{test.error}</AlertDescription>
    </Alert>
  )
}
