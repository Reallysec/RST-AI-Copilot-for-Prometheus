// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon, ChevronRightIcon, SparklesIcon, Tick02Icon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { api } from '@/lib/api'
import {
  alertsApi, type ManagedRule, type PromRule, type RulePackStatus, type RulesDir, type RuleValidation, type RuleVersion,
} from '@/lib/alertsApi'
import { takeHandoff } from '@/lib/handoff'
import { EMPTY_FORM, formToRule, ruleToForm, type RuleForm } from '@/lib/ruleForm'
import { useT, uiLocale } from '@/lib/i18n'
import { severityLabel } from '@/lib/severity'
import { alertRulesCopy, type AlertRulesKey } from '@/locales/alertRules'
import { PageHeader } from '@/components/shell/page-header'
import { GatedButton } from '@/components/gated-button'
import { ThinkingToggle } from '@/components/ThinkingToggle'
import { HintTip } from '@/components/hint-tip'
import { useThinking } from '@/hooks/useThinking'
import { useGate } from '@/hooks/useGate'
import { useConfirm } from '@/hooks/useConfirm'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Pill } from '@/components/ui/Pill'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Textarea } from '@/components/ui/textarea'

/* 分段控件选中态。 */
const PRESSED = 'data-pressed:border-foreground data-pressed:bg-foreground data-pressed:text-background data-pressed:hover:bg-foreground/90'

const STATUS_KEY: Record<string, AlertRulesKey> = {
  pending: 'statusPending', active: 'statusActive', rejected: 'statusRejected', removed: 'statusRemoved',
}
const STATUS_TONE: Record<string, 'blue' | 'gray' | 'sev-medium' | 'sev-info'> = {
  pending: 'sev-medium', active: 'blue', rejected: 'gray', removed: 'gray',
}
const ACTION_KEY: Record<string, AlertRulesKey> = { approve: 'actApprove', remove: 'actRemove', rollback: 'actRollback' }

function fmt(s: string | null | undefined) {
  if (!s) return '—'
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString(uiLocale())
}

function errText(e: unknown) {
  return e instanceof Error ? e.message : String(e)
}

export function AlertRulesPage() {
  const t = useT(alertRulesCopy)
  const [tab, setTab] = useState('editor')
  const [rules, setRules] = useState<ManagedRule[] | null>(null)
  const [versions, setVersions] = useState<RuleVersion[]>([])
  const [dir, setDir] = useState<RulesDir | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const load = useCallback(() => {
    alertsApi.rules()
      .then((r) => { setRules(r.rules); setVersions(r.versions); setDir(r.dir); setErr(null) })
      .catch((e) => setErr(t('loadFailed', { err: errText(e) })))
  }, [t])
  useEffect(() => load(), [load])

  const pending = rules?.filter((r) => r.status === 'pending').length ?? 0

  return (
    <div className="flex w-full flex-col gap-5">
      <PageHeader title={t('title')} />
      {/* 目录说明在 /api/alert-rules 回来前先占住一行：否则它晚一拍插进来，把下面的页签
          整体往下推，刚打开页面就点页签会点空（按下时在页签上、松开时页签已经挪走）。 */}
      {dir ? <DirBanner dir={dir} /> : <p aria-hidden className="invisible text-12">&nbsp;</p>}
      {err && <BlockError message={err} />}
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <TabsList>
          <TabsTrigger value="editor">{t('tabEditor')}</TabsTrigger>
          <TabsTrigger value="rules">{t('tabRules')}{pending > 0 && <Pill tone="sev-medium">{pending}</Pill>}</TabsTrigger>
          <TabsTrigger value="versions">{t('tabVersions')}</TabsTrigger>
          <TabsTrigger value="pack">{t('tabPack')}</TabsTrigger>
        </TabsList>
        <TabsContent value="editor">
          <EditorTab onSubmitted={() => { load(); setTab('rules') }} />
        </TabsContent>
        <TabsContent value="rules">
          {rules === null ? <BlockLoading className="py-12" /> : <RulesTab rules={rules} onChanged={load} />}
        </TabsContent>
        <TabsContent value="versions">
          <VersionsTab versions={versions} rules={rules ?? []} onChanged={load} />
        </TabsContent>
        <TabsContent value="pack">
          <PackTab />
        </TabsContent>
      </Tabs>
    </div>
  )
}

function DirBanner({ dir }: { dir: RulesDir }) {
  const t = useT(alertRulesCopy)
  if (dir.dir && dir.writable) return <p className="text-12 text-muted-foreground">{t('dirOk', { dir: dir.dir })}</p>
  return (
    <Alert variant="warning">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>{dir.dir ? t('dirNotWritable', { dir: dir.dir }) : t('dirMissing')}</AlertDescription>
    </Alert>
  )
}

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="flex flex-col gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {children}
      {hint && <span className="text-11 text-muted-foreground">{hint}</span>}
    </label>
  )
}

/* ---------------- 生成 + 编辑 + 校验 + 提交 ---------------- */

function EditorTab({ onSubmitted }: { onSubmitted: () => void }) {
  const t = useT(alertRulesCopy)
  const thinking = useThinking()
  const [question, setQuestion] = useState('')
  const [hint, setHint] = useState('auto')
  const [busy, setBusy] = useState(false)
  const [genNote, setGenNote] = useState<string | null>(null)
  const [form, setForm] = useState<RuleForm>(EMPTY_FORM)
  const [source, setSource] = useState<'generated' | 'manual'>('manual')
  const [validation, setValidation] = useState<RuleValidation | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [advOpen, setAdvOpen] = useState(false)

  // 调查弹窗「转成告警规则」带过来的故障描述。
  useEffect(() => {
    const h = takeHandoff('detection-rule')
    if (h) setQuestion(h.question)
  }, [])

  const patch = (p: Partial<RuleForm>) => { setForm((f) => ({ ...f, ...p })); setValidation(null) }

  async function generate() {
    if (!question.trim()) return
    setBusy(true)
    setError(null)
    setGenNote(null)
    try {
      const r = await api.detectionRule({
        question: question.trim(),
        rule_type_hint: hint === 'auto' ? undefined : hint,
        reasoning: thinking,
      })
      if (!r.rule) {
        setGenNote(t('genRefused', { why: r.explanation || r.confidence_reason || '—' }))
        return
      }
      const next = ruleToForm(r.rule as unknown as PromRule)
      setForm(next)
      if (next.description.trim() || next.extraLabels.trim()) setAdvOpen(true)
      setSource('generated')
      setValidation(r.validation ?? null)
      setGenNote(`${r.explanation} · ${t('confidence', { level: r.confidence })}`)
    } catch (e) {
      setError(errText(e))
    } finally {
      setBusy(false)
    }
  }

  async function validate() {
    setError(null)
    try {
      setValidation(await alertsApi.validateRule(formToRule(form)))
    } catch (e) {
      setError(errText(e))
    }
  }

  async function submit() {
    setError(null)
    try {
      const r = await alertsApi.submitRule(formToRule(form), source === 'generated' ? question : undefined, source)
      setValidation(r.validation)
      toast.success(t('okSubmitted'))
      setForm(EMPTY_FORM)
      setSource('manual')
      onSubmitted()
    } catch (e) {
      setError(errText(e))
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <Frame dense spacing="sm">
        <FrameHeader><FrameTitle>{t('genTitle')}</FrameTitle></FrameHeader>
        <FramePanel className="flex flex-col gap-3 bg-card shadow-none!">
          <Field label={t('genQuestion')}>
            <Textarea value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t('genPlaceholder')} className="min-h-[72px]" />
          </Field>
          <div className="flex flex-wrap items-center gap-3">
            {/* 三档、互斥、一眼要看到全部选项 —— 分段控件，不用下拉多点一次。 */}
            <ToggleGroup
              multiple={false}
              value={[hint]}
              onValueChange={(v) => setHint((v[0] as string | undefined) ?? hint)}
              variant="outline"
              size="sm"
              aria-label={t('genType')}
            >
              <ToggleGroupItem value="auto" className={PRESSED}>{t('typeAuto')}</ToggleGroupItem>
              <ToggleGroupItem value="alerting" className={PRESSED}>{t('typeAlerting')}</ToggleGroupItem>
              <ToggleGroupItem value="recording" className={PRESSED}>{t('typeRecording')}</ToggleGroupItem>
            </ToggleGroup>
            {/* 草稿填进下面的编辑器之后，主操作是「提交审批」；再生成一次退成次要按钮。 */}
            <Button variant={form.expr.trim() ? 'outline' : 'default'} className="rounded-full" onClick={() => void generate()} disabled={busy || !question.trim()}>
              <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
              {busy ? t('generating') : t('generate')}
            </Button>
            <ThinkingToggle />
          </div>
          {genNote && <p className="text-13 text-muted-foreground">{genNote}</p>}
        </FramePanel>
      </Frame>

      <Frame dense spacing="sm">
        {/* 「生成结果填到这里、可手改」看布局就懂；校验怎么做是隐含行为，进问号。 */}
        <FrameHeader><FrameTitle className="flex items-center gap-1.5">{t('editorTitle')}<HintTip text={t('editorHint')} /></FrameTitle></FrameHeader>
        <FramePanel className="flex flex-col gap-3 bg-card shadow-none!">
          <div className="grid gap-3 md:grid-cols-[160px_1fr]">
            <Field label={t('kind')}>
              <Select value={form.kind} onValueChange={(v) => patch({ kind: (v ?? 'alerting') as RuleForm['kind'] })}>
                <SelectTrigger className="h-8!" aria-label={t('kind')}>
                  <SelectValue>{(v) => t(v === 'recording' ? 'typeRecording' : 'typeAlerting')}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="alerting">{t('typeAlerting')}</SelectItem>
                  <SelectItem value="recording">{t('typeRecording')}</SelectItem>
                </SelectContent>
              </Select>
            </Field>
            <Field label={form.kind === 'recording' ? t('fieldRecordName') : t('fieldName')}>
              <Input value={form.name} onChange={(e) => patch({ name: e.target.value })} className="h-8 font-mono text-12" />
            </Field>
          </div>
          <Field label={t('fieldExpr')}>
            <Textarea value={form.expr} onChange={(e) => patch({ expr: e.target.value })} spellCheck={false}
              className="min-h-[96px] font-mono text-12 leading-[1.55]" />
          </Field>
          {form.kind === 'alerting' && (
            <>
              <div className="grid gap-3 md:grid-cols-2">
                <Field label={t('fieldFor')}>
                  <Input value={form.for} onChange={(e) => patch({ for: e.target.value })} placeholder="5m" className="h-8 font-mono text-12" />
                </Field>
                <Field label={t('fieldSeverity')}>
                  <Select value={form.severity} onValueChange={(v) => patch({ severity: v === 'critical' ? 'critical' : 'warning' })}>
                    <SelectTrigger className="h-8!" aria-label={t('fieldSeverity')}>
                      <SelectValue>{(v) => severityLabel(String(v))}</SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="critical">{severityLabel('critical')}</SelectItem>
                      <SelectItem value="warning">{severityLabel('warning')}</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
              </div>
              <Field label={t('fieldSummary')}>
                <Input value={form.summary} onChange={(e) => patch({ summary: e.target.value })} className="h-8 text-13" />
              </Field>
            </>
          )}
          {/* 描述和其他标签多数规则用不上，收进「高级」。生成结果带了这两项时自动展开，免得填了看不见。 */}
          <Collapsible open={advOpen} onOpenChange={setAdvOpen}>
            <CollapsibleTrigger className="group inline-flex items-center gap-1 rounded-sm text-13 text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/50">
              <HugeiconsIcon icon={ChevronRightIcon} strokeWidth={2} aria-hidden="true"
                className="size-3.5 transition-transform group-data-[panel-open]:rotate-90" />
              {t('advanced')}
            </CollapsibleTrigger>
            <CollapsibleContent className="flex flex-col gap-3 pt-3">
              {form.kind === 'alerting' && (
                <Field label={t('fieldDescription')}>
                  <Textarea value={form.description} onChange={(e) => patch({ description: e.target.value })} className="min-h-[56px] text-13" />
                </Field>
              )}
              <Field label={t('fieldExtraLabels')} hint={t('extraLabelsHint')}>
                <Textarea value={form.extraLabels} onChange={(e) => patch({ extraLabels: e.target.value })} spellCheck={false}
                  className="min-h-[48px] font-mono text-12" />
              </Field>
            </CollapsibleContent>
          </Collapsible>
          {validation && <ValidationNote v={validation} />}
          {error && <p className="text-12 text-destructive">{error}</p>}
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" onClick={() => void validate()} disabled={!form.name.trim() || !form.expr.trim()}>{t('validate')}</Button>
            <GatedButton onClick={() => void submit()} disabled={!form.name.trim() || !form.expr.trim()}>{t('submit')}</GatedButton>
            <Button variant="ghost" onClick={() => { setForm(EMPTY_FORM); setValidation(null); setSource('manual') }}>{t('clear')}</Button>
          </div>
        </FramePanel>
      </Frame>
    </div>
  )
}

function ValidationNote({ v }: { v: RuleValidation }) {
  const t = useT(alertRulesCopy)
  if (!v.ok) {
    return (
      <div className="rounded-md bg-destructive/10 px-3 py-2 text-12 text-destructive">
        <div className="font-medium">{t('validFailed')}</div>
        <ul className="list-disc ps-4">{v.errors.map((e) => <li key={e}>{e}</li>)}</ul>
      </div>
    )
  }
  return (
    <p className={v.unverified ? 'text-12 text-warning' : 'flex items-center gap-1 text-12 text-success'}>
      {!v.unverified && <HugeiconsIcon icon={Tick02Icon} strokeWidth={2} className="size-3.5" />}
      {v.unverified ? t('validUnverified') : t('validOk')}
    </p>
  )
}

/* ---------------- 规则与审批 ---------------- */

function RulesTab({ rules, onChanged }: { rules: ManagedRule[]; onChanged: () => void }) {
  const t = useT(alertRulesCopy)
  const [showClosed, setShowClosed] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [confirm, confirmDialog] = useConfirm()
  const shown = rules.filter((r) => showClosed || r.status === 'pending' || r.status === 'active')

  async function act(r: ManagedRule, kind: 'approve' | 'reject' | 'remove') {
    if (kind === 'approve' && !(await confirm(t('confirmApprove', { name: r.name }), { action: t('actApprove') }))) return
    if (kind === 'remove' && !(await confirm(t('confirmRemove', { name: r.name }), { destructive: true, action: t('actRemove') }))) return
    // 驳回是终态：后端只允许 pending → rejected，之后不能再批准。
    if (kind === 'reject' && !(await confirm(t('confirmReject', { name: r.name }), { destructive: true, action: t('reject') }))) return
    setBusy(r.id)
    try {
      if (kind === 'approve') toast.success(t('okApproved', { v: (await alertsApi.approveRule(r.id)).version }))
      else if (kind === 'reject') { await alertsApi.rejectRule(r.id); toast.success(t('okRejected')) }
      else toast.success(t('okRemoved', { v: (await alertsApi.removeRule(r.id)).version }))
      onChanged()
    } catch (e) {
      toast.error(errText(e), { duration: Infinity })
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <Label className="cursor-pointer text-xs font-normal text-muted-foreground">
        <Checkbox checked={showClosed} onCheckedChange={(v) => setShowClosed(!!v)} />
        {t('showClosed')}
      </Label>
      <Frame dense spacing="sm">
        <FramePanel className="p-0! shadow-none!">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('colName')}</TableHead>
                <TableHead>{t('colExpr')}</TableHead>
                <TableHead>{t('colStatus')}</TableHead>
                <TableHead>{t('colBy')}</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.length === 0 ? (
                <TableRow><TableCell colSpan={5} className="py-10 text-center text-muted-foreground">{t('noRules')}</TableCell></TableRow>
              ) : shown.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>
                    <div className="flex flex-col gap-0.5">
                      <span className="font-medium">{r.name}</span>
                      <span className="text-11 text-muted-foreground">
                        {t(r.kind === 'recording' ? 'typeRecording' : 'typeAlerting')}
                        {r.rule.labels?.severity ? ` · ${severityLabel(r.rule.labels.severity)}` : ''}
                        {r.rule.for ? ` · for ${r.rule.for}` : ''}
                      </span>
                    </div>
                  </TableCell>
                  <TableCell className="max-w-[420px]"><code className="line-clamp-3 break-all font-mono text-11">{r.rule.expr}</code></TableCell>
                  <TableCell><Pill tone={STATUS_TONE[r.status] ?? 'gray'}>{t(STATUS_KEY[r.status] ?? 'statusPending')}</Pill></TableCell>
                  <TableCell className="text-11 text-muted-foreground">
                    <div>{t('submittedBy', { who: r.created_by ?? '—' })} · {fmt(r.created_at)}</div>
                    {r.reviewed_by && <div>{t('reviewedBy', { who: r.reviewed_by })} · {fmt(r.reviewed_at)}</div>}
                  </TableCell>
                  <TableCell className="whitespace-nowrap text-right">
                    {r.status === 'pending' && (
                      <span className="inline-flex gap-1.5">
                        <GatedButton size="sm" disabled={busy === r.id} onClick={() => void act(r, 'approve')}>{t('approve')}</GatedButton>
                        <GatedButton size="sm" variant="outline" disabled={busy === r.id} onClick={() => void act(r, 'reject')}>{t('reject')}</GatedButton>
                      </span>
                    )}
                    {r.status === 'active' && (
                      <GatedButton size="sm" variant="outline" disabled={busy === r.id} onClick={() => void act(r, 'remove')}>{t('remove')}</GatedButton>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </FramePanel>
      </Frame>
      {confirmDialog}
    </div>
  )
}

/* ---------------- 版本与回滚 ---------------- */

function VersionsTab({ versions, rules, onChanged }: { versions: RuleVersion[]; rules: ManagedRule[]; onChanged: () => void }) {
  const t = useT(alertRulesCopy)
  const names = useMemo(() => Object.fromEntries(rules.map((r) => [r.id, r.name])), [rules])
  const [confirm, confirmDialog] = useConfirm()

  async function rollback(v: RuleVersion) {
    if (!(await confirm(t('confirmRollback', { v: v.version }), { destructive: true, action: t('actRollback') }))) return
    try {
      toast.success(t('okRolledBack', { v: (await alertsApi.rollback(v.version)).version }))
      onChanged()
    } catch (e) {
      toast.error(errText(e), { duration: Infinity })
    }
  }

  return (
    <Frame dense spacing="sm">
      <FramePanel className="p-0! shadow-none!">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('colVersion')}</TableHead>
              <TableHead>{t('colAction')}</TableHead>
              <TableHead>{t('colRules')}</TableHead>
              <TableHead>{t('colNote')}</TableHead>
              <TableHead>{t('colWhen')}</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {versions.length === 0 ? (
              <TableRow><TableCell colSpan={6} className="py-10 text-center text-muted-foreground">{t('noVersions')}</TableCell></TableRow>
            ) : versions.map((v, i) => (
              <TableRow key={v.version}>
                <TableCell className="font-mono">v{v.version}{i === 0 && <Pill tone="blue" className="ms-2">{t('current')}</Pill>}</TableCell>
                <TableCell>{t(ACTION_KEY[v.action] ?? 'actApprove')}</TableCell>
                <TableCell className="max-w-[320px] text-12" title={v.rule_ids.map((id) => names[id] ?? id).join(', ')}>
                  {v.rule_ids.length} · <span className="text-muted-foreground">{v.rule_ids.slice(0, 3).map((id) => names[id] ?? id).join(', ')}</span>
                </TableCell>
                <TableCell className="text-12">{v.note ?? ''}</TableCell>
                <TableCell className="text-11 text-muted-foreground">{v.actor ?? '—'} · {fmt(v.created_at)}</TableCell>
                <TableCell className="text-right">
                  {i > 0 && <GatedButton size="sm" variant="outline" onClick={() => void rollback(v)}>{t('rollback')}</GatedButton>}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </FramePanel>
      {confirmDialog}
    </Frame>
  )
}

/* ---------------- 网络规则包 ---------------- */

function PackTab() {
  const t = useT(alertRulesCopy)
  const [st, setSt] = useState<RulePackStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [filter, setFilter] = useState('')
  const [confirm, confirmDialog] = useConfirm()

  const load = useCallback(() => {
    alertsApi.rulePack().then((s) => { setSt(s); setErr(null) }).catch((e) => setErr(t('loadFailed', { err: errText(e) })))
  }, [t])
  useEffect(() => load(), [load])

  async function run(fn: () => Promise<string>) {
    setBusy(true)
    try {
      toast.success(await fn())
      load()
    } catch (e) {
      toast.error(errText(e), { duration: Infinity })
    } finally {
      setBusy(false)
    }
  }

  if (err) return <BlockError message={err} />
  if (!st) return <BlockLoading className="py-12" />
  const q = filter.trim().toLowerCase()
  const rows = st.rules.filter((r) => !q || `${r.name} ${r.group} ${r.summary ?? ''}`.toLowerCase().includes(q))

  return (
    <div className="flex flex-col gap-4">
      <Frame dense spacing="sm">
        <FrameHeader className="flex-row items-center justify-between gap-3">
          {/* 规则包里有什么、装完怎么生效：第一次看要知道，天天看是噪音 —— 进问号。 */}
          <FrameTitle className="flex items-center gap-1.5">{t('packTitle')}<HintTip text={t('packDesc')} /></FrameTitle>
          <div className="flex items-center gap-2">
            <Pill tone={st.installed ? 'blue' : 'gray'}>{st.installed ? t('packInstalled') : t('packNotInstalled')}</Pill>
            {/* 已装且是最新时，重装只是兜底操作，不该是这张卡的主按钮。 */}
            <GatedButton size="sm" disabled={busy} variant={st.installed && !st.outdated ? 'outline' : 'default'}
              onClick={() => void run(async () => t('okInstalled', { n: (await alertsApi.installPack()).rule_count }))}>
              {st.installed ? t('reinstall') : t('install')}
            </GatedButton>
            {st.installed && (
              <GatedButton size="sm" variant="outline" disabled={busy}
                onClick={async () => { if (await confirm(t('confirmUninstall'), { destructive: true, action: t('uninstall') })) void run(async () => { await alertsApi.uninstallPack(); return t('okUninstalled') }) }}>
                {t('uninstall')}
              </GatedButton>
            )}
          </div>
        </FrameHeader>
        <FramePanel className="flex flex-col gap-1.5 bg-card text-12 text-muted-foreground shadow-none!">
          <p>{t('packSource', { v: st.source_version })}</p>
          {st.last_install && (
            <p>{t('packLastInstall', { when: fmt(st.last_install.installed_at), n: st.last_install.rule_count, who: st.last_install.actor ?? '—' })}</p>
          )}
          {st.outdated && <p className="text-warning">{t('packOutdated')}</p>}
        </FramePanel>
      </Frame>
      <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t('packFilter')} className="h-8 w-64 text-13" />
      <Frame dense spacing="sm">
        <FramePanel className="p-0! shadow-none!">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('colEnabled')}</TableHead>
                <TableHead>{t('colName')}</TableHead>
                <TableHead>{t('colGroup')}</TableHead>
                <TableHead>{t('colKind')}</TableHead>
                <TableHead>{t('colSeverity')}</TableHead>
                <TableHead>{t('colExpr')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.key} className={r.enabled ? undefined : 'opacity-60'}>
                  <TableCell>
                    <PackSwitch enabled={r.enabled} label={r.name}
                      onChange={async (v) => {
                        const deps = r.depended_by ?? []
                        if (!v && deps.length > 0 &&
                          !(await confirm(t('confirmDisableRecording', { name: r.name, n: deps.length, rules: deps.join('\n') }), { destructive: true, action: t('actDisable') }))) return
                        void run(async () => { await alertsApi.togglePackRule(r.key, v); return t('okToggled') })
                      }} />
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-col gap-0.5">
                      <span className="font-medium">{r.name}</span>
                      {r.summary && <span className="line-clamp-1 text-11 text-muted-foreground">{r.summary}</span>}
                      {(r.depended_by?.length ?? 0) > 0 && (
                        /* 每行都重复一遍「仅统计…」的括注是噪音；括注留在停用确认框里，
                           依赖的规则名放悬停。 */
                        <span className="line-clamp-1 text-11 text-muted-foreground" title={r.depended_by!.join(', ')}>
                          {t('usedBy', { n: r.depended_by!.length })}
                        </span>
                      )}
                    </div>
                  </TableCell>
                  <TableCell className="text-12">{r.group}</TableCell>
                  <TableCell className="text-12">{t(r.kind === 'recording' ? 'typeRecording' : 'typeAlerting')}</TableCell>
                  <TableCell className="text-12">{r.severity ? severityLabel(r.severity) : '—'}</TableCell>
                  <TableCell className="max-w-[380px]"><code className="line-clamp-2 break-all font-mono text-11">{r.expr}</code></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </FramePanel>
      </Frame>
      {confirmDialog}
    </div>
  )
}

/* 只读账号不能切换：和 GatedButton 同样给出原因。 */
function PackSwitch({ enabled, label, onChange }: { enabled: boolean; label: string; onChange: (v: boolean) => void }) {
  return (
    <GatedSwitchWrapper>
      {(allowed) => (
        <Switch checked={enabled} aria-label={label} disabled={!allowed} onCheckedChange={(v) => onChange(!!v)} />
      )}
    </GatedSwitchWrapper>
  )
}

function GatedSwitchWrapper({ children }: { children: (allowed: boolean) => ReactNode }) {
  const gate = useGate('write')
  return <span title={gate.allowed ? undefined : gate.reason}>{children(gate.allowed)}</span>
}
