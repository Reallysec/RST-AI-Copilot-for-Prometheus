// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Add01Icon, Download04Icon, Loading03Icon, MoreHorizontalCircle01Icon, Radar01Icon, ServerStack01Icon, Upload04Icon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { type ApiError } from '@/lib/api'
import {
  networkApi, type Capacity, type Device, type DeviceDetail, type DeviceEdit, type DiscoverResult, type DiscoverStatus,
  type IfPolicy, type Role,
} from '@/lib/networkApi'
import { useT, uiLocale } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { networkCopy, type NetworkKey } from '@/locales/network'
import { shellCopy } from '@/locales/shell'
import { Busy } from '@/components/network/shared'
import { roleLabel } from '@/lib/networkFormat'
import { GatedButton } from '@/components/gated-button'
import { useGate } from '@/hooks/useGate'
import { useConfirm } from '@/hooks/useConfirm'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FramePanel } from '@/components/reui/frame'
import { PageHeader } from '@/components/shell/page-header'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Pill } from '@/components/ui/Pill'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { HintTip } from '@/components/hint-tip'

/*
 * 设备台账（替代 E 的资产身份）。分诊和调查要知道「这台设备是谁的、在哪、什么角色、
 * 有没有 HA」，接口要知道「这个 ifIndex 是哪条链路」。
 *
 * 来源三路：自动发现（Prometheus 的 snmp 目标 + sysObjectID 识别厂商）、CSV 导入、手工编辑。
 * 手工或 CSV 写过的字段后端会记成「钉住」，之后的自动发现不再覆盖 —— 客户 CMDB 是真相。
 * 接口策略（D1）、HA（D6）、型号会话上限（D2）都从这里经 /metrics/inventory 进 Prometheus。
 */

const ROLES: Role[] = ['core', 'aggregation', 'access', 'border', 'firewall']
const POLICIES: IfPolicy[] = ['default', 'critical', 'ignore']
const POLICY_KEY: Record<IfPolicy, NetworkKey> = {
  default: 'invPolicyDefault',
  critical: 'invPolicyCritical',
  ignore: 'invPolicyIgnore',
}
const SOURCE_KEY: Record<Device['source'], NetworkKey> = {
  discovered: 'invSourceDiscovered',
  csv: 'invSourceCsv',
  manual: 'invSourceManual',
}

type Tab = 'devices' | 'capacity'

/** D14: hourly auto-discovery — interval, last run and outcome, next run. */
function DiscoverSchedule({ s }: { s: DiscoverStatus }) {
  const t = useT(networkCopy)
  const at = (v: string) => new Date(v).toLocaleString(uiLocale())
  if (!s.interval_seconds) return <p className="text-sm text-muted-foreground">{t('invSchedOff')}</p>
  const last = s.last
  const parts = [t('invSchedEvery', { n: Math.round(s.interval_seconds / 60) })]
  if (!last) parts.push(t('invSchedNever'))
  else {
    parts.push(t('invSchedLast', {
      at: at(last.started_at),
      trigger: t(last.trigger === 'manual' ? 'invTriggerManual' : 'invTriggerScheduled'),
    }))
    if (last.ok === null) parts.push(t('invSchedRunning'))
    else if (last.ok && last.result) parts.push(t('invSchedOk', { n: last.result.devices, created: last.result.created }))
    else parts.push(t('invSchedFailed', { error: last.error }))
  }
  if (s.next_at) parts.push(t('invSchedNext', { at: at(s.next_at) }))
  return (
    <p className={cn('text-sm text-muted-foreground', last?.ok === false && 'text-destructive')}>{parts.join(' · ')}</p>
  )
}

export function InventoryPage() {
  const t = useT(networkCopy)
  const sh = useT(shellCopy)
  const write = useGate('write')
  const canWrite = write.allowed
  const [tab, setTab] = useState<Tab>('devices')
  const [devices, setDevices] = useState<Device[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState('')
  const [discovery, setDiscovery] = useState<DiscoverResult | null>(null)
  const [sched, setSched] = useState<DiscoverStatus | null>(null)
  const [openInstance, setOpenInstance] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    networkApi.discoverStatus().then(setSched, () => setSched(null))
    try {
      setDevices((await networkApi.devices()).devices)
    } catch (e) {
      setError((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [t])

  useEffect(() => {
    void load()
  }, [load])

  const discover = async () => {
    setBusy(true)
    try {
      const r = await networkApi.discover()
      // 结果由下面那块常驻的 Alert 给（带分厂商明细）；再弹一条同文的 toast 是说两遍。
      setDiscovery(r)
      await load()
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setBusy(false)
    }
  }

  const importFile = async (file: File) => {
    setBusy(true)
    try {
      const r = await networkApi.importCsv(await file.text())
      toast.success(t('invImportDone', { created: r.created, updated: r.updated }))
      if (r.errors.length) toast.warning(t('invImportErrors', { list: r.errors.join('; ') }))
      await load()
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setBusy(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const shown = useMemo(() => {
    const q = filter.trim().toLowerCase()
    if (!devices) return []
    if (!q) return devices
    return devices.filter((d) =>
      [d.instance, d.hostname, d.model, d.site, d.owner, d.vendor, d.mgmt_ip].some((v) => v?.toLowerCase().includes(q)),
    )
  }, [devices, filter])

  return (
    <div className="@container flex w-full flex-col gap-5">
      <PageHeader
        title={sh('navInventory')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {/* 页头只留一个主操作「自动发现」；手工添加 / 导入 / 导出是偶尔才做的事，收进「…」。 */}
            <DropdownMenu>
              <DropdownMenuTrigger
                render={<Button variant="outline" size="icon" aria-label={t('invMoreActions')} />}
              >
                <HugeiconsIcon icon={MoreHorizontalCircle01Icon} strokeWidth={2} className="size-4" aria-hidden="true" />
              </DropdownMenuTrigger>
              <DropdownMenuContent side="bottom" align="end" className="w-44">
                <DropdownMenuGroup>
                  <DropdownMenuItem disabled={!write.allowed} title={write.reason || undefined} onClick={() => setAdding(true)}>
                    <HugeiconsIcon icon={Add01Icon} strokeWidth={2} className="size-4" aria-hidden="true" />
                    {t('invAdd')}
                  </DropdownMenuItem>
                  <DropdownMenuItem disabled={busy || !write.allowed} title={write.reason || undefined} onClick={() => fileRef.current?.click()}>
                    <HugeiconsIcon icon={Upload04Icon} strokeWidth={2} className="size-4" aria-hidden="true" />
                    {t('invImport')}
                  </DropdownMenuItem>
                  <DropdownMenuItem render={<a href={networkApi.exportUrl} download="inventory.csv" />}>
                    <HugeiconsIcon icon={Download04Icon} strokeWidth={2} className="size-4" aria-hidden="true" />
                    {t('invExport')}
                  </DropdownMenuItem>
                </DropdownMenuGroup>
              </DropdownMenuContent>
            </DropdownMenu>
            <GatedButton disabled={busy} onClick={() => void discover()}>
              <HugeiconsIcon icon={busy ? Loading03Icon : Radar01Icon} strokeWidth={2} className={cn('size-4', busy && 'animate-spin')} />
              {busy ? t('invDiscovering') : t('invDiscover')}
            </GatedButton>
            <input
              ref={fileRef}
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void importFile(f)
              }}
            />
          </div>
        }
      />

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {sched && <DiscoverSchedule s={sched} />}

      {discovery && (
        <Alert>
          <AlertDescription className="flex flex-col gap-1">
            <span>{t('invDiscoverDone', { n: discovery.devices, created: discovery.created, ifaces: discovery.interfaces })}</span>
            <span>
              {t('invDiscoverByVendor', {
                list: Object.entries(discovery.by_vendor).map(([v, n]) => `${v} ${n}`).join(' · '),
              })}
            </span>
            {discovery.label_mismatch.length > 0 && (
              <span>
                {t('invDiscoverMismatch', {
                  list: discovery.label_mismatch.map((m) => `${m.instance} (${m.identified} ≠ ${m.label})`).join(', '),
                })}
              </span>
            )}
            {discovery.no_sysobjectid.length > 0 && (
              <span>{t('invDiscoverNoOid', { list: discovery.no_sysobjectid.join(', ') })}</span>
            )}
          </AlertDescription>
        </Alert>
      )}

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)}>
        <TabsList>
          <TabsTrigger value="devices">{t('invTabDevices')}</TabsTrigger>
          <TabsTrigger value="capacity">{t('invTabCapacity')}</TabsTrigger>
        </TabsList>
      </Tabs>

      {tab === 'devices' && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Input
              className="max-w-sm"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder={t('invSearch')}
              aria-label={t('invSearch')}
            />
            {devices && <span className="ml-auto text-xs text-muted-foreground">{t('invCount', { n: shown.length })}</span>}
          </div>
          {loading && !devices && <Busy />}
          {devices && devices.length === 0 && (
            <Empty className="border border-dashed">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <HugeiconsIcon icon={ServerStack01Icon} strokeWidth={2} />
                </EmptyMedia>
                <EmptyTitle>{t('invEmptyTitle')}</EmptyTitle>
                <EmptyDescription>{t('invEmptyBody')}</EmptyDescription>
              </EmptyHeader>
            </Empty>
          )}
          {devices && devices.length > 0 && (
            <Frame spacing="sm">
              <FramePanel className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t('colInstance')}</TableHead>
                      <TableHead>{t('invColVendor')}</TableHead>
                      <TableHead>{t('invColModel')}</TableHead>
                      <TableHead>{t('invColRole')}</TableHead>
                      <TableHead>{t('invColSite')}</TableHead>
                      <TableHead>{t('invColOwner')}</TableHead>
                      <TableHead>{t('invColHa')}</TableHead>
                      <TableHead className="text-right">{t('invColIfaces')}</TableHead>
                      <TableHead>{t('invColSource')}</TableHead>
                      <TableHead>{t('invColLastSeen')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {shown.map((d) => (
                      <TableRow key={d.instance} className="cursor-pointer" onClick={() => setOpenInstance(d.instance)}>
                        <TableCell className="font-medium">
                          {d.instance}
                          {d.mgmt_ip ? <span className="block text-xs text-muted-foreground">{d.mgmt_ip}</span> : null}
                        </TableCell>
                        <TableCell>{d.vendor || t('none')}</TableCell>
                        <TableCell>{d.model || t('none')}</TableCell>
                        <TableCell>{roleLabel(t, d.role)}</TableCell>
                        <TableCell>{d.site || t('none')}</TableCell>
                        <TableCell>{d.owner || t('none')}</TableCell>
                        <TableCell>{d.ha_configured ? <Pill tone="blue">HA</Pill> : t('none')}</TableCell>
                        <TableCell className="text-right tabular-nums">{d.interface_count ?? 0}</TableCell>
                        <TableCell>{t(SOURCE_KEY[d.source] ?? 'invSourceManual')}</TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {d.last_seen ? new Date(d.last_seen).toLocaleString(uiLocale()) : <Pill tone="sev-medium">{t('invNotCollected')}</Pill>}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </FramePanel>
            </Frame>
          )}
        </>
      )}

      {tab === 'capacity' && <CapacityTable canWrite={canWrite} />}

      <DeviceSheet
        instance={openInstance}
        canWrite={canWrite}
        onClose={() => setOpenInstance(null)}
        onChanged={() => void load()}
      />
      <AddDeviceDialog open={adding} onClose={() => setAdding(false)} onCreated={() => void load()} />
    </div>
  )
}

// ───────────────────────────── device form ─────────────────────────────

const TEXT_FIELDS: Array<[keyof DeviceEdit, NetworkKey]> = [
  ['hostname', 'invFieldHostname'],
  ['mgmt_ip', 'invFieldMgmtIp'],
  ['vendor', 'invFieldVendor'],
  ['model', 'invFieldModel'],
  ['site', 'invFieldSite'],
  ['rack', 'invFieldRack'],
  ['owner', 'invFieldOwner'],
]

function DeviceForm({
  value,
  onChange,
  disabled,
}: {
  value: DeviceEdit
  onChange: (v: DeviceEdit) => void
  disabled?: boolean
}) {
  const t = useT(networkCopy)
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {TEXT_FIELDS.map(([k, label]) => (
        <div key={k} className="flex flex-col gap-1.5">
          <Label htmlFor={`dev-${k}`}>{t(label)}</Label>
          <Input
            id={`dev-${k}`}
            value={String(value[k] ?? '')}
            disabled={disabled}
            onChange={(e) => onChange({ ...value, [k]: e.target.value })}
          />
        </div>
      ))}
      <div className="flex flex-col gap-1.5">
        <Label>{t('invFieldRole')}</Label>
        <Select value={value.role || ''} onValueChange={(v) => onChange({ ...value, role: String(v) })} disabled={disabled}>
          <SelectTrigger aria-label={t('invFieldRole')}>
            <SelectValue>{(v) => (v ? roleLabel(t, String(v)) : t('roleUnknown'))}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            {ROLES.map((r) => <SelectItem key={r} value={r}>{roleLabel(t, r)}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      <div className="flex items-center justify-between gap-3 sm:col-span-2">
        <div>
          <Label htmlFor="dev-ha">{t('invFieldHa')}</Label>
          <p className="text-xs text-muted-foreground">{t('invFieldHaHint')}</p>
        </div>
        <Switch id="dev-ha" checked={!!value.ha_configured} disabled={disabled} onCheckedChange={(v) => onChange({ ...value, ha_configured: v })} />
      </div>
      <div className="flex items-center justify-between gap-3 sm:col-span-2">
        <Label htmlFor="dev-monitored">{t('invFieldMonitored')}</Label>
        <Switch id="dev-monitored" checked={value.monitored !== false} disabled={disabled} onCheckedChange={(v) => onChange({ ...value, monitored: v })} />
      </div>
    </div>
  )
}

function DeviceSheet({
  instance,
  canWrite,
  onClose,
  onChanged,
}: {
  instance: string | null
  canWrite: boolean
  onClose: () => void
  onChanged: () => void
}) {
  const t = useT(networkCopy)
  const [detail, setDetail] = useState<DeviceDetail | null>(null)
  const [draft, setDraft] = useState<DeviceEdit>({})
  const [saving, setSaving] = useState(false)
  const [confirm, confirmDialog] = useConfirm()

  useEffect(() => {
    setDetail(null)
    if (!instance) return
    networkApi.device(instance).then((d) => {
      setDetail(d)
      setDraft({
        hostname: d.hostname, mgmt_ip: d.mgmt_ip, vendor: d.vendor, model: d.model, role: d.role,
        site: d.site, rack: d.rack, owner: d.owner, ha_configured: d.ha_configured, monitored: d.monitored,
      })
    }).catch((e: ApiError) => toast.error(e?.message || t('loadFailed')))
  }, [instance, t])

  const save = async () => {
    if (!detail) return
    const changed = Object.fromEntries(
      Object.entries(draft).filter(([k, v]) => (detail as unknown as Record<string, unknown>)[k] !== v),
    ) as DeviceEdit
    setSaving(true)
    try {
      await networkApi.updateDevice(detail.instance, changed)
      onChanged()
      onClose()
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    if (!detail || !(await confirm(t('invDeleteConfirm', { instance: detail.instance }), { destructive: true, action: t('delete') }))) return
    try {
      await networkApi.deleteDevice(detail.instance)
      onChanged()
      onClose()
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    }
  }

  const setPolicy = async (ifIndex: string, policy: IfPolicy) => {
    if (!detail) return
    try {
      await networkApi.setPolicy(detail.instance, ifIndex, policy)
      setDetail({ ...detail, interfaces: detail.interfaces.map((i) => (i.if_index === ifIndex ? { ...i, policy } : i)) })
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    }
  }

  const status = (admin: number | null, oper: number | null) =>
    admin === 2 ? t('invStatusAdminDown') : oper === 1 ? t('invStatusUp') : oper == null ? t('none') : t('invStatusDown')

  return (
    <Sheet open={instance !== null} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-3xl">
        <SheetHeader>
          <SheetTitle>{instance}</SheetTitle>
        </SheetHeader>
        {!detail ? (
          <div className="p-4"><Busy /></div>
        ) : (
          <div className="flex flex-col gap-5 p-4">
            <DeviceForm value={draft} onChange={setDraft} disabled={!canWrite} />
            {detail.pinned.length > 0 && (
              <p className="text-xs text-muted-foreground">{t('invPinnedHint')} ({detail.pinned.join(', ')})</p>
            )}
            <dl className="grid gap-1 text-xs text-muted-foreground">
              <div><dt className="inline font-medium">{t('invFieldSysOid')}: </dt><dd className="inline font-mono">{detail.sys_object_id || t('none')}</dd></div>
              <div><dt className="inline font-medium">{t('invFieldSysDescr')}: </dt><dd className="inline whitespace-pre-wrap">{detail.sys_descr || t('none')}</dd></div>
            </dl>
            <div className="flex gap-2">
              <GatedButton onClick={() => void save()} disabled={saving}>{t('save')}</GatedButton>
              <GatedButton variant="outline" className="ml-auto" onClick={() => void remove()}>{t('delete')}</GatedButton>
            </div>

            <div className="flex flex-col gap-2">
              {/* 三档策略各管什么是隐含行为，进问号；表里的策略列本身一眼可见。 */}
              <h3 className="flex items-center gap-1.5 text-sm font-medium">{t('invIfaces')}<HintTip text={t('invPolicyHint')} /></h3>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>ifIndex</TableHead>
                    <TableHead>{t('colInterface')}</TableHead>
                    <TableHead>{t('colAlias')}</TableHead>
                    <TableHead className="text-right">{t('invIfSpeed')}</TableHead>
                    <TableHead>{t('invIfStatus')}</TableHead>
                    <TableHead>{t('invIfPolicy')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {detail.interfaces.map((i) => (
                    <TableRow key={i.if_index}>
                      <TableCell className="tabular-nums">{i.if_index}</TableCell>
                      <TableCell>{i.if_name}</TableCell>
                      <TableCell className="max-w-48 truncate" title={i.if_alias}>{i.if_alias || t('none')}</TableCell>
                      <TableCell className="text-right tabular-nums">{i.speed_mbps ? `${i.speed_mbps >= 1000 ? `${i.speed_mbps / 1000}G` : `${i.speed_mbps}M`}` : t('none')}</TableCell>
                      <TableCell>{status(i.admin_status, i.oper_status)}</TableCell>
                      <TableCell>
                        <Select value={i.policy} onValueChange={(v) => void setPolicy(i.if_index, v as IfPolicy)} disabled={!canWrite}>
                          <SelectTrigger className="h-8 w-[100px]" aria-label={t('invIfPolicy')}>
                            <SelectValue>{(v) => t(POLICY_KEY[v as IfPolicy])}</SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            {POLICIES.map((p) => <SelectItem key={p} value={p}>{t(POLICY_KEY[p])}</SelectItem>)}
                          </SelectContent>
                        </Select>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        )}
        {confirmDialog}
      </SheetContent>
    </Sheet>
  )
}

function AddDeviceDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const t = useT(networkCopy)
  const [instance, setInstance] = useState('')
  const [draft, setDraft] = useState<DeviceEdit>({ monitored: true })
  const [saving, setSaving] = useState(false)

  const submit = async () => {
    setSaving(true)
    try {
      await networkApi.createDevice({ ...draft, instance: instance.trim() })
      setInstance('')
      setDraft({ monitored: true })
      onCreated()
      onClose()
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t('invAddTitle')}</DialogTitle>
        </DialogHeader>
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="dev-instance">{t('invFieldInstance')}</Label>
            <Input id="dev-instance" value={instance} onChange={(e) => setInstance(e.target.value)} />
          </div>
          <DeviceForm value={draft} onChange={setDraft} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{t('cancel')}</Button>
          <Button onClick={() => void submit()} disabled={saving || !instance.trim()}>{t('save')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ───────────────────────────── session capacity ─────────────────────────────

function CapacityTable({ canWrite }: { canWrite: boolean }) {
  const t = useT(networkCopy)
  const [rows, setRows] = useState<Capacity[] | null>(null)
  const [model, setModel] = useState('')
  const [max, setMax] = useState('')

  const load = useCallback(async () => {
    try {
      setRows((await networkApi.capacities()).capacities)
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    }
  }, [t])

  useEffect(() => {
    void load()
  }, [load])

  const save = async (m: string, n: number) => {
    try {
      await networkApi.setCapacity(m, n)
      setModel('')
      setMax('')
      await load()
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    }
  }

  const remove = async (m: string) => {
    try {
      await networkApi.deleteCapacity(m)
      await load()
    } catch (e) {
      toast.error((e as ApiError)?.message || t('loadFailed'))
    }
  }

  const n = Number(max)
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-muted-foreground">{t('invCapHint')}</p>
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="cap-model">{t('invCapModel')}</Label>
          <Input id="cap-model" value={model} onChange={(e) => setModel(e.target.value)} disabled={!canWrite} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="cap-max">{t('invCapMax')}</Label>
          <Input id="cap-max" type="number" min={1} value={max} onChange={(e) => setMax(e.target.value)} disabled={!canWrite} />
        </div>
        <GatedButton disabled={!model.trim() || !(n > 0)} onClick={() => void save(model.trim(), n)}>{t('invCapAdd')}</GatedButton>
      </div>
      {!rows ? (
        <Busy />
      ) : (
        <Frame spacing="sm">
          <FramePanel className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('invCapModel')}</TableHead>
                  <TableHead className="text-right">{t('invCapMax')}</TableHead>
                  <TableHead />
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.model}>
                    <TableCell className="font-medium">{r.model}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.max_sessions.toLocaleString(uiLocale())}</TableCell>
                    <TableCell>
                      <Pill tone={r.builtin ? 'gray' : 'blue'}>{t(r.builtin ? 'invCapPreset' : 'invCapCustom')}</Pill>
                    </TableCell>
                    <TableCell className="text-right">
                      <GatedButton variant="ghost" size="sm" onClick={() => void remove(r.model)}>{t('delete')}</GatedButton>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </FramePanel>
        </Frame>
      )}
    </div>
  )
}
