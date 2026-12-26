// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, CheckmarkCircle02Icon, Download01Icon, Loading03Icon, RefreshIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { GatedButton } from '@/components/gated-button'
import { api, type ReleaseOverview } from '@/lib/api'
import { BlockLoading } from '@/components/shared/block-states'
import { SettingField } from '@/components/shared/setting-field'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { HintTip } from '@/components/hint-tip'
import { ReleaseNotes } from '@/components/settings/release-notes'
import { SettingsCard } from '@/components/settings/settings-card'
import { UpdateHistoryCard } from '@/components/settings/update-history-card'
import { useT } from '@/lib/i18n'
import { releaseCopy } from '@/locales/release'
import { settingsCopy } from '@/locales/settings'

/* ---------------- 在线更新 ---------------- */

/*
 * Online image update. Read-only mirror of the release pipeline: the container
 * only downloads + verifies + stages a newer image; the actual install
 * (docker load / retag / health-gate / rollback) is the host-side
 * deploy/rst-update.sh — a container can't run docker. So this card gets the
 * operator to "staged & ready" and then tells them to run ./deploy/rst-update.sh.
 * Backend endpoints (both X-RST-Admin-Token gated):
 *   GET  /api/admin/release/status    → running/staged version + available offer
 *   POST /api/admin/release/check     → ask the update source now, returns status
 *   POST /api/admin/release/download  → download + verify + stage, returns status
 */
export function OnlineUpdateCard() {
  const t = useT(settingsCopy)
  const r = useT(releaseCopy)
  const [notes, setNotes] = useState<{ key: string; data: ReleaseOverview | null } | null>(null)
  const [status, setStatus] = useState<Awaited<ReturnType<typeof api.releaseStatus>> | null>(null)
  const [loading, setLoading] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const [checking, setChecking] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  async function load() {
    setLoading(true)
    setErr(null)
    try {
      setStatus(await api.releaseStatus())
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial load on mount
    load()
  }, [])

  // 说明和更新记录只在版本变了时重取。取不到不挡更新：待更新的版本会写「没有取到更新说明」。
  const loaded = status !== null
  const notesKey = [status?.running_version, status?.available?.version, status?.staged_version].join('|')
  useEffect(() => {
    if (!loaded) return
    let alive = true
    const done = (data: ReleaseOverview | null) => { if (alive) setNotes({ key: notesKey, data }) }
    api.releaseNotes().then(done, () => done(null))
    return () => { alive = false }
  }, [loaded, notesKey])

  async function checkNow() {
    setChecking(true)
    setErr(null)
    try {
      const st = await api.releaseCheck()
      setStatus(st)
      if (!st.check_ok) toast.warning(t('updateUnchecked'))
      else if (st.available) toast.success(t('updateFound', { version: st.available.version }))
      else toast.success(t('updateLatest'))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setChecking(false)
    }
  }

  async function download() {
    setDownloading(true)
    setErr(null)
    try {
      await api.releaseDownload()
      await load() // refresh running/staged/available from the source of truth
      toast.success(t('updateStaged'))
    } catch (e) {
      // Backend returns a Chinese detail (「当前没有可下载的新版本」/「下载/暂存失败：…」);
      // pass it straight through.
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setDownloading(false)
    }
  }

  const available = status?.available ?? null
  const staged = status?.staged_version ?? null
  // Backend only ever offers a version strictly newer than running, so "有 offer
  // 且尚未暂存该版本" = 可下载。已暂存该版本 = 就绪、按钮禁用。
  const canDownload = !!available && available.version !== staged
  // 「已暂存但还没装」不能写成「已是最新」—— 那会让人以为没事可做，而实际上
  // 还差宿主机上的一条命令。
  const stagedReady = !!available && available.version === staged
  // 一次都没和更新源（许可服务器心跳）通过话：不知道有没有新版，不能说「已是最新」。
  const unchecked = !loading && status != null && status.checked === false && !available && !staged
  // RST_UPDATE_CHECK=0：管理员关掉了，不是没连上。
  const checkOff = !loading && status?.check_disabled === true
  const target = canDownload ? available.version : staged
  const pending = notes?.data?.pending
  const targetNotes = target && pending?.version_to === target ? pending.notes : []

  return (
    <div className="flex flex-col gap-4">
    <SettingsCard
      title={t('updateCardTitle')}
      footer={
        err || staged ? (
          /* `FrameFooter` 自己就是 flex-col，这里不用再套一层间距容器。 */
          <>
            {err && (
              <Alert variant="destructive">
                <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
                <AlertDescription>{err}</AlertDescription>
              </Alert>
            )}
            {staged && (
              <Alert variant="success">
                <HugeiconsIcon icon={CheckmarkCircle02Icon} strokeWidth={2} className="size-4" />
                <AlertDescription>
                  {/* `AlertDescription` 是 grid，直接子节点各占一行 —— 整句要包在
                      一个 p 里，否则版本号和命令会各占一行。 */}
                  <p>
                    {t('updateReady', { version: staged })}
                  </p>
                </AlertDescription>
              </Alert>
            )}
          </>
        ) : null
      }
    >
      <SettingField title={t('updateProduct')} hint={t('updateProductDesc')}>
        <div className="flex flex-col items-start gap-0.5 @md/field-group:items-end">
          <span className="text-sm font-medium">{status?.app_name ?? '—'}</span>
          <code className="font-mono text-xs text-muted-foreground">{status?.product_id ?? ''}</code>
        </div>
      </SettingField>

      <SettingField title={t('updateSource')}>
        <code className="font-mono text-xs break-all text-muted-foreground @md/field-group:text-end">
          {status?.update_url ?? '—'}
        </code>
      </SettingField>

      <SettingField
        title={t('updateCurrentVersion')}
        last={!target && !downloading}
      >
        <div className="flex flex-wrap items-center gap-2 @md/field-group:justify-end">
          <code className="font-mono text-sm">{loading ? '…' : status?.running_version ?? '—'}</code>
          {!loading && (
            <Badge
              size="sm"
              variant={canDownload ? 'primary-light' : stagedReady ? 'success-light' : 'secondary'}
            >
              {canDownload
                ? t('updateFound', { version: available.version })
                : stagedReady
                  ? t('updateStagedPending', { version: staged })
                  : checkOff
                    ? t('updateCheckOffShort')
                    : unchecked
                      ? t('updateUncheckedShort')
                      : t('updateLatest')}
            </Badge>
          )}
          {/* 徽章里原来塞着整句「还没连上更新源（每天自动检查…离线用离线包）」；徽章只留状态，原因进问号。 */}
          {!loading && !canDownload && !stagedReady && (checkOff || unchecked) && (
            <HintTip text={t(checkOff ? 'updateCheckOff' : 'updateUnchecked')} />
          )}
          <GatedButton
            gate="admin"
            variant="outline"
            className="rounded-full"
            size="sm"
            onClick={() => void checkNow()}
            disabled={loading || checking || downloading || checkOff}
          >
            <HugeiconsIcon
              icon={checking ? Loading03Icon : RefreshIcon}
              strokeWidth={2}
              className={checking ? 'size-3.5 animate-spin' : 'size-3.5'}
            />
            {checking ? t('updateChecking') : t('updateCheckNow')}
          </GatedButton>
        </div>
      </SettingField>

      {/* 下载这一行只在真有东西可下时出现。原来是一颗常驻的禁用按钮，文字复读上一行
          徽章的状态（「已是最新」「已暂存」）。 */}
      {(canDownload || downloading) && (
        <SettingField title={t('updateDownloadTitle')} last={!target}>
          <div className="flex @md/field-group:justify-end">
            <GatedButton
              gate="admin"
              className="rounded-full"
              size="sm"
              onClick={() => void download()}
              disabled={loading || checking || downloading}
            >
              <HugeiconsIcon
                icon={downloading ? Loading03Icon : Download01Icon}
                strokeWidth={2}
                className={downloading ? 'size-3.5 animate-spin' : 'size-3.5'}
              />
              {downloading ? t('updateDownloading') : t('updateDownload')}
            </GatedButton>
          </div>
        </SettingField>
      )}

      {target && (
        <section aria-label={r('whatsNew')} className="flex flex-col gap-3 p-4">
          <h3 className="text-sm font-medium">{r('fromTo', { from: status?.running_version ?? '—', to: target })}</h3>
          <div className="max-h-96 overflow-y-auto" tabIndex={0} role="region" aria-label={r('whatsNew')}>
            {/* 还在取的时候不说「没有取到」。 */}
            {notes?.key === notesKey ? <ReleaseNotes notes={targetNotes} /> : <BlockLoading className="py-6" />}
          </div>
        </section>
      )}
    </SettingsCard>
    <UpdateHistoryCard data={notes?.data ?? null} />
    </div>
  )
}
