// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { libCopy } from '@/locales/lib'
import { apiErrorMessage } from '@/locales/errors'
import type { ArchivedReport, NetworkReport, ReportPeriod } from '@/lib/reportTypes'

/*
 * Typed API client for the RST AI Copilot for Prometheus gateway.
 * Paths are absolute — Vite dev server proxies /api/* to :8000;
 * in prod the gateway serves both /api and /v2 from the same origin.
 */

export interface PlatformCheck {
  id: string
  title: string
  verdict: 'ok' | 'warn' | 'fail' | 'unknown'
  summary: string
  detail: Record<string, unknown>
  advice: string
}

export interface PlatformReport {
  generated_at: string
  verdict: 'ok' | 'warn' | 'fail' | 'unknown'
  counts: Record<string, number>
  checks: PlatformCheck[]
}

export interface PlatformAction {
  title: string
  why: string
  how: string
}

export interface PlatformInterpretation {
  conclusion: string
  actions: PlatformAction[]
  degraded: boolean
  rag_chunks_used: number
}

export interface PlatformInterpretResponse {
  report: PlatformReport
  interpretation: PlatformInterpretation
}

export interface InvestigateRequest {
  /** Ignored by the Prometheus backend (kept optional for older callers). */
  index?: string
  /** Alertmanager alert ({labels, annotations, startsAt, generatorURL}) or flat labels. */
  alert: Record<string, unknown>
  window_minutes?: number
  reasoning?: 'on' | 'off'
}

export interface InvestigateResponse {
  /** Why `degraded`: no model configured, the model call/output failed, or the agentic run timed out. */
  degraded_reason?: 'no_llm' | 'llm_failed' | 'timeout'
  summary: string
  alert_type: string
  severity: 'critical' | 'warning'
  is_likely_false_positive: boolean
  false_positive_reason: string
  timeline: { time: string; event: string }[]
  correlated_signals: { signal: string; evidence: string }[]
  probable_causes: { id: string; name: string; evidence: string }[]
  affected_targets: { type: string; id: string }[]
  recommended_actions: string[]
  confidence: 'low' | 'medium' | 'high'
  /** Evidence queries that returned data. */
  context_count: number
  /** The PromQL the verdict rests on. */
  evidence?: { query: string; series_count: number }[]
  /** Knowledge-base documents (runbooks) cited. */
  kb_sources?: { doc_id: string; title: string | null; score: number; match?: string | null; runbook_id?: string | null }[]
  rag_chunks_used?: number
  /** True when the LLM output couldn't be parsed (or no model is configured). */
  degraded?: boolean
  /** True when the agentic prom_query loop produced this result. */
  agentic?: boolean
  agentic_steps?: number
  /** Per-call agentic tool trace (PromQL / series count / error). */
  tool_trace?: { tool: string; args: string; hit_count: number; error?: string | null; duration_ms?: number }[]
}

export interface AnalysisSubject {
  type: string
  value: string
}

export interface TriageDevice {
  instance: string
  vendor?: string
  role?: string
  site?: string
  model?: string
  owner?: string
  /** 这台设备在本聚类里最早一条告警的开始时间（旧的分诊记录没有）。 */
  first_seen?: string
  [k: string]: unknown
}

export interface TriageCluster {
  cluster_id: string
  alertname: string
  rule_id: string
  subject_field: string
  subject_value: string
  subjects: TriageDevice[]
  subject_count: number
  count: number
  fingerprints: string[]
  alert_ids: string[]
  first_seen: string | null
  last_seen: string | null
  severity: string
  priority_rank: number
  silenced: number
  summary: string
  runbook_url: string
  scored: boolean
  recommendation: string
  is_likely_fp: boolean
  fp_reason: string
  fault_type: string
  should_escalate: boolean
}

export interface TriageResult {
  source: 'alertmanager' | 'request'
  total_alerts: number
  sampled_alerts: number
  alerts_truncated: boolean
  total_clusters: number
  scored_clusters: number
  truncated: boolean
  degraded: boolean
  degraded_reason?: string
  rag_chunks_used?: number
  clusters: TriageCluster[]
  skipped_clusters?: Array<{ cluster_id: string; alertname: string; count: number }>
}

export type UserRole = 'admin' | 'operator' | 'viewer'

export interface UserAccount {
  username: string
  role: UserRole
  disabled: boolean
}

/** 四个用户接口返回的都是这同一份全量快照 —— 改完不用再拉一次。 */
export interface UsersPayload {
  users: UserAccount[]
  roles: UserRole[]
  /** 独立用户表没配（没有 Postgres）时为 false：这时只有 .env 里那个 admin。 */
  multi_user: boolean
}

export interface FailedCase {
  id: number
  timestamp?: string
  signal?: string
  question?: string
  promql?: Record<string, unknown> | null
  correct?: boolean
  comment?: string | null
  suggested_promql?: Record<string, unknown> | null
  prompt_version?: string | null
  promql_was_edited?: boolean | null
}

export interface CorrectionItem {
  id: number
  ts: string
  owner?: string | null
  outcome: 'captured' | 'rejected' | 'duplicate' | 'failed'
  correction: string
  question?: string | null
  title?: string | null
  content?: string | null
  kb_doc_id?: string | null
}

export interface LlmUsageRow {
  calls: number
  prompt_tokens: number
  completion_tokens: number
}

export interface LlmUsageSummary {
  days: number
  by_model: Array<LlmUsageRow & { provider: string; model: string }>
  by_day: Array<LlmUsageRow & { day: string }>
}

/** community 在界面上叫「开源版 / Open Source」，id 不改。 */
export type Edition = 'community' | 'trial' | 'enterprise'

/** 企业版功能 id —— 定义在 lib/features.ts（镜像后端 editions.py）。 */
import { ENTERPRISE_FEATURES, type PaidFeature } from './features'
export type { PaidFeature }

export interface LicenseStatus {
  status: string
  license_id?: string | null
  license_type?: string | null
  email?: string | null
  expiry_date?: string | null
  features?: string[]
  loaded_at?: string | null
  last_heartbeat_ok_at?: string | null
  /** 老网关没有这两个字段 —— useEntitlements 按「全放行」处理，交给后端 403 兜底。 */
  edition?: Edition
  entitled?: Partial<Record<PaidFeature, boolean>>
  /** false = 这份构建不含企业版模块，没有可激活的东西。老网关没有这个字段，按能激活算。 */
  can_activate?: boolean
}

export interface AnalysisSummary {
  id: string
  kind: 'investigation' | 'triage' | 'result_explain'
  created_at: number
  title: string
  summary: string
  severity: 'info' | 'low' | 'medium' | 'high' | 'critical'
  subject: AnalysisSubject
}

export interface AnalysisRecord extends AnalysisSummary {
  owner: string | null
  masking_mode: string
  degraded: boolean
  payload: Record<string, unknown>
}

export interface ApiError extends Error {
  status: number
  body?: unknown
}

// ── Admin token (X-RST-Admin-Token) ─────────────────────────────────────
/*
 * Admin operations (LLM provider save / settings save / LLM reload) require the
 * admin token unless SSO+RBAC grants the user admin server-side. It is sent only
 * on admin-flagged calls; the first one with no token (or a rejected one) opens a
 * prompt, and the answer is reused for the rest of the tab's life.
 *
 * 只驻内存，不进 localStorage。会话 cookie 是 HttpOnly，页面上的脚本读不到它；
 * 而 SSO 关闭时 `RST_ADMIN_TOKEN` 等价于 admin，把它放进 localStorage 等于给
 * 这个源上任何一段 JS（依赖、扩展、一次 XSS）留了一份可长期读取的管理员凭据，
 * 而 cookie 那一半明明已经防住了。
 *
 * 代价是刷新页面要重输一次。管理操作是「装完配一次、之后偶尔改一次」的频率，
 * 这个代价换掉的是一份能被读走的常驻凭据。
 */
const ADMIN_TOKEN_HEADER = 'X-RST-Admin-Token'

let adminTokenInMemory = ''

function getAdminToken(): string {
  return adminTokenInMemory
}
function setAdminToken(t: string): void {
  adminTokenInMemory = t
}
function clearAdminToken(): void {
  adminTokenInMemory = ''
}
type RequestOptions = RequestInit & { admin?: boolean }

/*
 * 企业版功能被许可挡下（403 + 下面两个 code）。广播出去，由 AppShell 弹一个升级框
 * —— 页面自己在点之前就会按 useEntitlements 拦，这里是兜底：老页面、漏拦的按钮、
 * 许可在会话中途过期。
 */
export const UPGRADE_NEEDED_EVENT = 'rst:upgrade-needed'

export interface UpgradeNeededDetail {
  /** 哪个企业版功能，弹框据此取标题和说明。 */
  feature: PaidFeature
}

/** Returns true when this response is an Enterprise-feature 403 (and broadcasts it). */
export function emitUpgradeNeeded(status: number, body: unknown): boolean {
  if (status !== 403 || typeof body !== 'object' || !body) return false
  const { code, params } = body as { code?: unknown; params?: { feature?: unknown } }
  const id =
    code === 'incident_report_needs_enterprise' ? 'incident_report'
    : code === 'feature_needs_enterprise' ? params?.feature
    : undefined
  const feature = ENTERPRISE_FEATURES.find((f) => f === id)
  if (!feature) return false
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent<UpgradeNeededDetail>(UPGRADE_NEEDED_EVENT, { detail: { feature } }))
  }
  return true
}

export async function request<T>(path: string, init?: RequestOptions): Promise<T> {
  const wantAdmin = init?.admin === true

  const doFetch = (token: string) =>
    fetch(path, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { [ADMIN_TOKEN_HEADER]: token } : {}),
        ...(init?.headers || {}),
      },
    })

  let r = await doFetch(wantAdmin ? getAdminToken() : '')

  // Admin retry: if server says we need an admin token, prompt + retry once.
  if (wantAdmin && r.status === 403) {
    const peek = await r
      .clone()
      .json()
      .catch(() => null as unknown as { detail?: string; code?: string } | null)
    // 认码不认字：以前匹配的是 detail 里有没有 "RST_ADMIN_TOKEN" 这几个字，
    // 后端换一版文案这条重试就悄悄失效了。code 是契约的一部分。
    const detail = typeof peek?.detail === 'string' ? peek.detail : ''
    if (peek?.code === 'admin_session_or_token_required' || detail.includes('RST_ADMIN_TOKEN')) {
      clearAdminToken() // any stored token was rejected
      const fresh =
        typeof window !== 'undefined'
          ? window.prompt(
              translate(libCopy, 'adminTokenPrompt'),
            )
          : null
      if (fresh && fresh.trim()) {
        setAdminToken(fresh.trim())
        r = await doFetch(fresh.trim())
      }
    }
  }

  if (!r.ok) {
    let body: unknown = undefined
    try {
      body = await r.json()
    } catch {
      try {
        body = await r.text()
      } catch {
        // ignore
      }
    }
    // Session expired mid-session. The middleware answers 401 {code:"login_required"}
    // (backend/auth.py). RequireAuth only re-probes /api/me on route change, so an
    // analyst sitting on one page would otherwise see every button fail with no way
    // back to the login form. Bounce to it, carrying nothing — a fresh login lands
    // on `/`. Skip when already on the login page (a failed login isn't this case).
    if (
      r.status === 401 &&
      typeof body === 'object' && body && 'code' in body &&
      (body as { code?: unknown }).code === 'login_required' &&
      typeof window !== 'undefined' &&
      !window.location.pathname.endsWith('/login')
    ) {
      window.location.assign('/v2/login')
    }
    // 英文界面下按 code 取英文文案；中文（和没带码的老错误）用后端的 detail 原文。
    const detail = apiErrorMessage(
      body,
      typeof body === 'string' && body ? body : `HTTP ${r.status}`,
    )
    const err = new Error(detail) as ApiError
    err.status = r.status
    err.body = body
    emitUpgradeNeeded(r.status, body)
    throw err
  }
  return (await r.json()) as T
}

// ---- Notify / real-time alert types ----
export type NotifyChannel = 'feishu' | 'dingtalk' | 'wecom' | 'email' | 'webhook'

export interface NotifyTarget {
  id: string
  /** 老目标没有这个字段，后端读的时候按 feishu 兜底。 */
  channel: NotifyChannel
  name: string
  /* webhook URL 不出接口：企业微信 / Slack / Teams 的鉴权就是 URL 里那个 key，
     它和签名密钥是同一档东西。界面要的只是「这条发去哪个平台」和「设没设」。 */
  /** channel≠email 才有：webhook 的主机名，仅供辨认。 */
  webhook_host?: string
  /** channel≠email 才有：这条目标存没存过 webhook URL。 */
  webhook_set?: boolean
  /** channel=email 才有 */
  recipients?: string[]
  periods: string[]
  /** 订阅 AI 调查结论；finding_severity 是最低严重度。 */
  findings: boolean
  finding_severity: 'warning' | 'critical'
  /** 接收告警升级推送（分诊升级）；老目标没有这个字段 = 开。 */
  escalations?: boolean
  enabled: boolean
  secret_set: boolean
  /** 密文在、这台网关解不开（重装 / 换了 state 卷）：要重填。 */
  secret_stale?: boolean
  created_at?: string
  updated_at?: string
}

export interface NotifyTargetInput {
  id?: string
  channel: NotifyChannel
  name: string
  webhook_url?: string
  recipients?: string[]
  secret?: string
  clear_secret?: boolean
  periods: string[]
  findings: boolean
  finding_severity: 'warning' | 'critical'
  escalations: boolean
  enabled: boolean
}

export interface NotifySmtp {
  host?: string
  port?: number
  security?: 'none' | 'starttls' | 'ssl'
  username?: string
  from_addr?: string
  from_name?: string
  /** 密码从不回传，只回传「设没设过」。 */
  password_set?: boolean
  password_stale?: boolean
}

export interface NotifySmtpInput {
  host: string
  port: number
  security: 'none' | 'starttls' | 'ssl'
  username?: string
  password?: string
  clear_password?: boolean
  from_addr: string
  from_name?: string
}

export interface NotifyConfig {
  schedule: { periods: string[]; hour: number; tz: string }
  targets: NotifyTarget[]
  /** SMTP 是全局一份，不跟着目标走 —— 改邮箱密码不该改 N 个目标。 */
  smtp?: NotifySmtp
}

export interface NotifyDelivery {
  /** 投递 id —— 重投按它定位。 */
  id: string
  /** 生产者，不是渠道：报表，或 AI 调查结论。 */
  kind: 'report' | 'finding'
  channel?: NotifyChannel
  ref: string
  target_id: string
  target_name?: string
  status: 'queued' | 'sending' | 'sent' | 'failed' | 'dead'
  attempts: number
  last_error?: string
  updated_at?: string
  sent_at?: string
}

/** One alert as the gateway normalizes Alertmanager's (backend alerts/store.py). */
export interface RealtimeAlert {
  /** = fingerprint */
  alert_id: string
  fingerprint: string
  alertname: string
  rule_id: string
  rule_name: string
  severity: string
  '@timestamp': string
  starts_at: string
  ends_at?: string | null
  /** active | suppressed (silenced / inhibited) | resolved */
  state: string
  silenced_by?: string[]
  inhibited_by?: string[]
  subject_field?: string | null
  subject_value?: string | null
  summary?: string
  labels: Record<string, string>
  annotations: Record<string, string>
  generator_url?: string
  expr?: string | null
  grafana_url?: string | null
  first_seen?: string
  last_seen?: string
  resolved_at?: string | null
  acked_at?: string | null
  acked_by?: string | null
  origin: string
}

export type AlertDetail = RealtimeAlert

export interface AlertSyncStatus {
  last_ok: number | null
  last_error: string | null
  active: number
  interval_s: number
  running: boolean
  configured: boolean
  history: boolean
}

/** 一个版本的更新说明（Markdown），和 GitHub Release 是同一份。 */
export interface ReleaseNote {
  version: string
  published_at: string
  notes_zh: string
  notes_en: string
}

/** 一次更新操作，跨多个版本也算一次。 */
export interface ReleaseRecord {
  id: string
  action: 'install' | 'rollback'
  state: 'succeeded' | 'failed' | 'rolled_back'
  version_from: string
  version_to: string
  /** 这次操作结束时运行的版本。 */
  version_now: string
  started_at: string
  finished_at: string
  operator: string
  method: 'online' | 'offline' | 'cli'
  message: string
  rolled_back_by?: string
  rolled_back_at?: string
  notes: ReleaseNote[]
}

export interface ReleaseNotice {
  version_from: string
  version_to: string
  notes: ReleaseNote[]
}

export interface ReleaseOverview {
  running_version: string
  /** 待安装的新版本，以及从当前版本到它之间每个版本的说明。 */
  pending: ReleaseNotice | null
  history: ReleaseRecord[]
  /** 没有更新记录时才有：当前和之前两个版本的说明。 */
  recent: ReleaseNote[]
}

export const api = {
  health: () => request<{ status: string }>('/healthz'),

  /* 数据源就绪与否（数据库 + Prometheus）。`/readyz` 免鉴权，所以
     新装一台还没配连接的机器也答得出来 —— 那正是要用它的时候。不就绪时后端返回
     503，这里收成 `ready: false` 而不是抛，调用方要的是一个状态不是一次失败。 */
  ready: async (): Promise<{ ready: boolean; configured: boolean }> => {
    try {
      const r = await request<{ status: string; prometheus_configured?: boolean }>('/readyz')
      return { ready: true, configured: r.prometheus_configured !== false }
    } catch (e) {
      /* 只认网关自己答的 503：detail 里带着 prometheus 状态和 prometheus_configured ——
         「从没配过」和「配过但现在不通」对界面是两回事：前者弹配置框，后者只挂一条横幅。
         代理 502/504、HTML 404、网络错误都不是「Prometheus 没连上」，原样抛给调用方
         （横幅那边吞掉、什么都不显示）。以前这里一律当成未就绪，dev 代理没指对后端时
         首页就挂着「尚未连接 Prometheus」。
         另外 503 也可能只是数据库不通：Prometheus 本身是 ok 时不算未就绪，横幅只讲 Prometheus。 */
      const detail = ((e as ApiError | null)?.body as
        | { detail?: { prometheus?: string; prometheus_configured?: boolean } }
        | undefined)?.detail
      if ((e as ApiError | null)?.status !== 503 || !detail || typeof detail !== 'object') throw e
      return { ready: detail.prometheus === 'ok', configured: detail.prometheus_configured !== false }
    }
  },

  /* 改自己的密码。后端要验当前密码，新密码至少 8 位，改完会踢掉这个账号的
     其他会话（改密码就是因为怀疑别人拿到了它），当前这一个换发新 cookie。 */
  changePassword: (body: { current_password: string; new_password: string }) =>
    request<{ ok: boolean }>('/api/auth/password', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // SSO identity — who is logged in (from the forward-auth proxy) and whether
  // SSO is enabled for this deployment.
  me: () =>
    request<{
      authenticated: boolean
      user: { username?: string; roles?: string[]; source?: string } | null
      sso_enabled: boolean
      is_admin: boolean
      logout_url: string
    }>('/api/me'),

  licenseStatus: () => request<LicenseStatus>('/api/license/status'),

  platformCheckup: () => request<PlatformReport>('/api/platform/checkup'),

  platformInterpret: () =>
    request<PlatformInterpretResponse>('/api/platform/interpret', { method: 'POST' }),

  investigate: (req: InvestigateRequest, signal?: AbortSignal) =>
    request<InvestigateResponse>('/api/investigate-alert', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),

  // Push an investigation conclusion to configured Feishu targets. `dispatched`
  // = targets reached (0 = none configured / none meet the severity threshold).
  investigateNotify: (investigation: Record<string, unknown>) =>
    request<{ dispatched: number }>('/api/investigate-alert/notify', {
      method: 'POST',
      body: JSON.stringify({ investigation }),
    }),

  // Record a triage cluster as escalated (升级): status + audit, and the gateway
  // pushes the triage finding to configured channels (`dispatched` = reached).
  triageEscalate: (cluster: Record<string, unknown>, note = '') =>
    request<{ ok: boolean; status: string; dispatched: number }>('/api/triage/escalate', {
      method: 'POST',
      body: JSON.stringify({ cluster, note }),
    }),

  // v1.0.3 — incident report
  reportIncident: (req: {
    index: string
    alert?: Record<string, unknown>
    alert_id?: string
    investigation?: Record<string, unknown>
    window_minutes?: number
    include_evidence?: boolean
    evidence_limit?: number
  }) =>
    request<{
      title: string
      generated_at: string
      markdown: string
      exec_summary: string
      investigation: Record<string, unknown>
      evidence_count: number
      metadata: Record<string, unknown>
      rag_chunks_used?: number
    }>('/api/report/incident', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Forward an investigation report to Feishu (cloud doc + group card).
  reportToFeishu: (req: { title: string; markdown: string; severity?: string; to_doc?: boolean; to_group?: boolean }) =>
    request<{ doc_url: string | null; dispatched: number; errors: string[] }>('/api/report/to-feishu', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Alerting-rule copilot: natural language → one Prometheus rule (not deployed).
  detectionRule: (req: {
    index?: string
    question: string
    rule_type_hint?: string
    reasoning?: 'on' | 'off'
  }) =>
    request<{
      rule: Record<string, unknown> | null
      explanation: string
      confidence: string
      confidence_reason?: string
      rule_type: string | null
      rag_chunks_used?: number
      validation?: { ok: boolean; errors: string[]; unverified: boolean } | null
    }>('/api/detection-rule/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Feedback (👍 / 👎 / corrected PromQL)
  feedback: (req: {
    question: string
    promql?: Record<string, unknown> | null
    correct: boolean
    comment?: string | null
    suggested_promql?: Record<string, unknown> | null
    prompt_version?: string | null
    promql_was_edited?: boolean | null
  }) =>
    request<{ status: string }>('/api/feedback', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Conversation history (multi-turn)
  conversation: (id: string) =>
    request<{
      id: string
      created_at: string
      updated_at: string
      turns: Array<{
        turn_id?: string
        question: string
        promql?: Record<string, unknown> | null
        explanation?: string
        /** pending | done | failed | aborted；老记录没有，按 done。 */
        status?: 'pending' | 'done' | 'failed' | 'aborted'
        error?: { code?: string; message?: string } | null
      }>
    }>(`/api/conversations/${encodeURIComponent(id)}`),

  conversationDelete: (id: string) =>
    request<{ ok: boolean }>(`/api/conversations/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  // Field masking mode info
  maskingInfo: () =>
    request<{
      current_mode: string
      available_modes: string[]
    }>('/api/masking/info'),

  // LLM router status / reload / save
  llmProviders: () =>
    request<{
      strategy?: string
      providers: Array<{
        id: string
        model: string
        kind?: string
        api_version?: string
        base_url: string
        enabled: boolean
        tags: string[]
        api_key_last4?: string
        timeout_s?: number
        /** auto | off | low | high — 推理强度覆盖（backend/llm_reasoning.py）。 */
        reasoning?: string
        consec_failures?: number
        /** epoch 秒（后端 time.time()），不是 ISO 串；用 toMs() 归一。 */
        last_ok_at?: number | string | null
        last_fail_at?: number | string | null
        last_error?: string | null
      }>
    }>('/api/llm/providers'),

  llmReload: () =>
    request<{
      providers: Array<{ id: string; model: string; base_url: string; enabled: boolean }>
    }>('/api/llm/reload', { method: 'POST', admin: true }),

  llmProvidersSave: (req: {
    providers: Array<{
      id: string
      kind?: string
      api_version?: string
      base_url: string
      api_key: string  // empty = keep existing
      model: string
      enabled: boolean
      tags: string[]
      timeout_s: number
      reasoning?: string
    }>
  }) =>
    request<{
      providers: Array<{
        id: string
        model: string
        base_url: string
        enabled: boolean
        api_key_last4?: string
      }>
    }>('/api/llm/providers/save', {
      method: 'POST',
      body: JSON.stringify(req),
      admin: true,
    }),

  // Embedding (RAG vector model) GUI config
  embeddingConfig: () =>
    request<{
      model: string
      base_url: string
      api_key_set: boolean
      api_key_last4: string
      dims: number
      enabled: boolean
      status: 'enabled' | 'disabled' | 'misconfigured'
      kb_index_dims: number | null
    }>('/api/embedding/config'),

  embeddingTest: (body: { model: string; base_url: string; api_key: string; dims?: number }) =>
    request<{ ok: boolean; dims?: number; error?: string }>('/api/embedding/test', {
      method: 'POST',
      body: JSON.stringify(body),
      admin: true,
    }),

  embeddingSave: (body: {
    model: string
    base_url: string
    api_key: string
    dims: number
    enabled: boolean
  }) =>
    request<{ ok: boolean; dims: number; status: string }>('/api/embedding/save', {
      method: 'POST',
      body: JSON.stringify(body),
      admin: true,
    }),

  // Audit log viewer (Round 6)
  auditEvents: (params?: {
    from_ts?: string
    to_ts?: string
    action?: string
    user?: string
    target_index?: string
    outcome?: string
    size?: number
    offset?: number
  }) => {
    const qs = new URLSearchParams()
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
      }
    }
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      audit_index: string
      audit_enabled?: boolean
      /** Aggregations over the whole filtered window, not the page of events. */
      summary?: {
        over_time: Array<{ ts: string; count: number; failed: number }>
        by_action: Array<{ key: string; count: number }>
        by_outcome: Array<{ key: string; count: number }>
        by_user: Array<{ key: string; count: number }>
        /** Null when nothing in the window carried a duration. */
        duration_p50_ms: number | null
        duration_p95_ms: number | null
      }
      events: Array<{
        '@timestamp'?: string
        action?: string
        user?: { username?: string; roles?: string[] } | null
        index?: string
        license_status?: string
        prompt_version?: string | null
        duration_ms?: number
        outcome?: string
        error?: string
        extra?: Record<string, unknown>
      }>
    }>(`/api/audit/events${suffix}`, { admin: true })
  },

  // Server-side conversations list (Round 6)
  conversationsList: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      conversations: Array<{
        id: string
        created_at: number
        last_at: number
        turn_count: number
        first_question: string | null
        /** 最后一轮的状态；列表上据此给个「上次失败 / 已中断」的角标。 */
        last_status?: 'pending' | 'done' | 'failed' | 'aborted' | null
      }>
    }>(`/api/conversations${suffix}`)
  },

  // Analysis archive (investigation + triage results)
  analysisList: (params?: {
    kind?: string
    limit?: number
    before?: number
    q?: string
    since?: number
  }) => {
    const qs = new URLSearchParams()
    if (params?.kind) qs.set('kind', params.kind)
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.before) qs.set('before', String(params.before))
    if (params?.q) qs.set('q', params.q)
    if (params?.since) qs.set('since', String(params.since))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ total: number; records: AnalysisSummary[] }>(
      `/api/analysis${suffix}`,
    )
  },

  analysisDetail: (id: string) =>
    request<AnalysisRecord>(`/api/analysis/${encodeURIComponent(id)}`),

  // 用户与角色（后端 Phase 03 就有了，界面一直没接）
  usersList: () => request<UsersPayload>('/api/users'),

  userCreate: (body: { username: string; password: string; role: UserRole }) =>
    request<UsersPayload>('/api/users', { method: 'POST', body: JSON.stringify(body) }),

  /** 只发要改的字段：后端按「给了才改」处理。 */
  userUpdate: (
    username: string,
    body: { password?: string; role?: UserRole; disabled?: boolean },
  ) =>
    request<UsersPayload>(`/api/users/${encodeURIComponent(username)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  userDelete: (username: string) =>
    request<UsersPayload>(`/api/users/${encodeURIComponent(username)}`, {
      method: 'DELETE',
    }),

  // Failed cases / negative feedback (Round 6)
  failedCases: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ total: number; cases: FailedCase[] }>(`/api/feedback/failed-cases${suffix}`, { admin: true })
  },

  failedCaseDelete: (id: number) =>
    request<{ ok: boolean }>(`/api/feedback/failed-cases/${id}`, {
      method: 'DELETE',
      admin: true,
    }),

  /** 纠错样例：模型看过的每条纠正，留下（captured）或丢弃的都记着。仅管理员。 */
  corrections: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ total: number; items: CorrectionItem[] }>(`/api/feedback/corrections${suffix}`, { admin: true })
  },

  /** 近 N 天的模型调用与 token 用量（AI 设置的成本统计）。仅管理员。 */
  llmUsage: (days = 30) => request<LlmUsageSummary>(`/api/llm/usage?days=${days}`, { admin: true }),

  // Fetch ALL failed cases by paging through the offset endpoint (the per-call
  // limit only returns one page). Bounded by `max` so a huge eval set can't
  // OOM the browser; the caller surfaces the cap to the user.
  failedCasesAll: async (opts?: { pageSize?: number; max?: number }) => {
    const pageSize = opts?.pageSize ?? 200
    const max = opts?.max ?? 5000
    const first = await api.failedCases({ limit: pageSize, offset: 0 })
    const total = first.total
    const cases = [...first.cases]
    let offset = pageSize
    while (cases.length < total && cases.length < max && offset < total) {
      const r = await api.failedCases({ limit: pageSize, offset })
      cases.push(...r.cases)
      if (r.cases.length < pageSize) break
      offset += pageSize
    }
    // Compute `capped` against what we actually return (post-slice): the paging
    // loop can overshoot `max` by up to a page, so comparing `total` to the
    // un-sliced length could report capped:false while silently dropping rows.
    const returned = cases.slice(0, max)
    return { total, cases: returned, capped: total > returned.length }
  },

  // Reports (Round 6)
  /* `range` 给了就按自定义区间取窗口，period 退化成只决定分桶粒度。 */
  reportGenerate: (
    period: ReportPeriod,
    range?: { since?: string; until?: string },
  ) =>
    request<NetworkReport>('/api/reports/generate', {
      method: 'POST',
      body: JSON.stringify({
        period,
        ...(range?.since ? { start: range.since, end: range.until } : {}),
      }),
    }),

  // Report archive (on demand + scheduled), newest first, without bodies.
  reportsHistory: (params?: { period?: string; source?: string; limit?: number }) => {
    const qs = new URLSearchParams()
    if (params?.period) qs.set('period', params.period)
    if (params?.source) qs.set('source', params.source)
    if (params?.limit) qs.set('limit', String(params.limit))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ reports: ArchivedReport[] }>(`/api/reports/history${suffix}`)
  },

  reportGet: (id: number) => request<ArchivedReport>(`/api/reports/${id}`),

  /** 导出链接（同源下载，cookie 会话自带）。 */
  reportExportUrl: (id: number, format: 'md' | 'json') => `/api/reports/${id}/export?format=${format}`,

  // ---- Notify: Feishu report/alert forwarding config + delivery status ----
  notifyConfig: () =>
    request<NotifyConfig>('/api/notify/config'),

  notifySaveSchedule: (schedule: {
    periods: string[]
    hour: number
    tz?: string
  }) =>
    request<NotifyConfig>('/api/notify/schedule', {
      method: 'PUT',
      body: JSON.stringify(schedule),
      admin: true,
    }),

  notifyUpsertTarget: (target: NotifyTargetInput) =>
    request<NotifyConfig>('/api/notify/targets', {
      method: 'POST',
      body: JSON.stringify(target),
      admin: true,
    }),

  notifyDeleteTarget: (id: string) =>
    request<NotifyConfig>(`/api/notify/targets/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      admin: true,
    }),

  notifyTestTarget: (id: string) =>
    request<{ ok: boolean; error?: string }>(
      `/api/notify/targets/${encodeURIComponent(id)}/test`,
      { method: 'POST', admin: true },
    ),

  notifySaveSmtp: (smtp: NotifySmtpInput) =>
    request<NotifyConfig>('/api/notify/smtp', {
      method: 'PUT',
      body: JSON.stringify(smtp),
      admin: true,
    }),

  /* 重投一条投递。死信是它存在的理由 —— webhook 被撤销、SMTP 密码改了，修好
     之后那几条报告不该只能靠客户自己补。 */
  notifyRetryDelivery: (id: string) =>
    request<{ ok: boolean }>(
      `/api/notify/deliveries/${encodeURIComponent(id)}/retry`,
      { method: 'POST', admin: true },
    ),

  notifyDeliveries: (params?: { kind?: string; status?: string; limit?: number }) => {
    const qs = new URLSearchParams()
    if (params?.kind) qs.set('kind', params.kind)
    if (params?.status) qs.set('status', params.status)
    if (params?.limit) qs.set('limit', String(params.limit))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ deliveries: NotifyDelivery[] }>(`/api/notify/deliveries${suffix}`)
  },

  // ---- Real-time alerts ----
  // `before` = strict upper-bound @timestamp cursor for infinite scroll; `rule`
  // = phrase-prefix on rule_name/rule_id; `since`/`until` = @timestamp range.
  alertsList: (params?: {
    limit?: number
    severity?: string
    /** active | suppressed | resolved | open (= not resolved) */
    state?: string
    before?: string
    rule?: string
    /** substring of alertname / device / summary / labels */
    q?: string
    since?: string
    until?: string
  }) => {
    const qs = new URLSearchParams()
    for (const [k, v] of Object.entries(params ?? {})) if (v) qs.set(k, String(v))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ alerts: RealtimeAlert[]; history?: boolean }>(`/api/alerts${suffix}`)
  },

  alertDetail: (id: string) =>
    request<AlertDetail>(`/api/alerts/${encodeURIComponent(id)}`),

  /** Overview counts for the alert feed. Severity is deliberately not a
      parameter — the severity mix is what this draws. */
  alertsStats: (params?: { rule?: string; since?: string; until?: string }) => {
    const qs = new URLSearchParams()
    for (const [k, v] of Object.entries(params ?? {})) if (v) qs.set(k, v)
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      by_severity: Array<{ key: string; count: number }>
      by_rule: Array<{ key: string; count: number }>
      by_state?: Array<{ key: string; count: number }>
      over_time: Array<{ ts: string; count: number }>
    }>(`/api/alerts/stats${suffix}`)
  },

  alertSyncStatus: () => request<AlertSyncStatus>('/api/alerts/sync/status'),


  // Online image update — container downloads + verifies + stages a newer
  // release; the actual docker load / retag / health-gate / rollback is the
  // host-side rst-update.sh (containers can't run docker). Both admin-gated.
  releaseStatus: () =>
    request<{
      /** 产品标识（backend/product.py；许可、更新清单、内容包都按它校验）。 */
      product_id?: string
      app_name?: string
      /** 在线更新源（GitHub Releases 或 RST_UPDATE_URL 指定的镜像）。 */
      update_url?: string
      running_version: string
      updater_version: number
      staged_version: string | null
      artifacts: Array<{ kind?: string; sha256?: string; size?: number }>
      staged_at: string | null
      min_updater_version?: number
      // What the license server last offered via heartbeat (null = no update).
      available: { version: string; manifest_url?: string; artifacts?: unknown[] } | null
      /** false = 一次心跳都没成功，还没问过更新源，「已是最新」无从谈起。 */
      checked?: boolean
      /** RST_UPDATE_CHECK=0：从不联系更新源。 */
      check_disabled?: boolean
    }>('/api/admin/release/status', { admin: true }),

  releaseNotes: () => request<ReleaseOverview>('/api/admin/release/notes', { admin: true }),
  releaseNotice: () =>
    request<{ notice: ReleaseNotice | null }>('/api/admin/release/notice', { admin: true }),
  releaseNoticeDismiss: () =>
    request<{ ok: boolean }>('/api/admin/release/notice/dismiss', { method: 'POST', admin: true }),

  releaseDownload: () =>
    request<{
      running_version: string
      updater_version: number
      staged_version: string | null
      artifacts: Array<{ kind?: string; sha256?: string; size?: number }>
      staged_at: string | null
    }>('/api/admin/release/download', { method: 'POST', admin: true }),

  // Ask the update source now (never downloads). Same shape as releaseStatus;
  // check_ok = false when the source didn't answer this time.
  releaseCheck: () =>
    request<Awaited<ReturnType<typeof api.releaseStatus>> & { check_ok: boolean }>(
      '/api/admin/release/check', { method: 'POST', admin: true }),

  // Gateway settings — flat keys + sensitive sentinel pattern (Round 5)
  getSettings: () =>
    request<{ settings: Record<string, string> }>('/api/settings'),

  saveSettings: (req: Record<string, string | boolean>) =>
    request<{ settings: Record<string, string> }>('/api/settings', {
      method: 'POST',
      body: JSON.stringify(req),
      admin: true,
    }),

  /* Dial a candidate Prometheus / Alertmanager / Grafana without saving it.
     `{ source }` alone re-tests whatever is configured now. Never throws on a
     bad host — it comes back as `ok: false` + a message to render. Blank
     fields = the configured value; the masked `<set · N chars>` keeps a stored secret. */
  testDatasource: (req: {
    source: 'prometheus' | 'alertmanager' | 'grafana'
    url?: string
    user?: string
    password?: string
    bearer_token?: string
    verify_tls?: boolean
  }) =>
    request<{
      source: string
      url: string
      ok: boolean
      version?: string
      error?: string
      status?: number | null
    }>('/api/settings/datasources/test', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // RAG knowledge base (v1.0.2)
  kbUpload: (req: { title: string; content: string; metadata?: Record<string, unknown> }) =>
    request<{ doc_id: string; chunk_count: number; total_chars: number }>(
      '/api/kb/upload',
      { method: 'POST', body: JSON.stringify(req) },
    ),

  kbDocuments: () =>
    request<
      Array<{
        doc_id: string | null
        title: string | null
        chunk_count: number
        first_indexed_at: string | null
        metadata: Record<string, unknown>
      }>
    >('/api/kb/documents'),

  kbSearch: (req: { query: string; top_k?: number; doc_ids?: string[] }) =>
    request<
      Array<{
        doc_id: string | null
        chunk_id: string | null
        title: string | null
        content: string | null
        score: number | null
      }>
    >('/api/kb/search', { method: 'POST', body: JSON.stringify(req) }),

  kbDelete: (docId: string) =>
    request<{ deleted: number }>(`/api/kb/${encodeURIComponent(docId)}`, {
      method: 'DELETE',
    }),

  // Per-owner server state (Wave 2) — durable cross-device / team-shared store.
  // Falls back to localStorage in callers when these fail (no ES write / no SSO).
  stateList: <T = unknown>(kind: string) =>
    request<{
      items: Array<{ key: string; value: T; updated_at: string | null; updated_by: string | null }>
    }>(`/api/state/${encodeURIComponent(kind)}`),

  stateGet: <T = unknown>(kind: string, key: string) =>
    request<{ key: string; value: T | null }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
    ),

  statePut: (kind: string, key: string, value: unknown) =>
    request<{ ok: boolean }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
      { method: 'PUT', body: JSON.stringify(value) },
    ),

  stateDelete: (kind: string, key: string) =>
    request<{ ok: boolean }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
      { method: 'DELETE' },
    ),

  // Batch triage of the alerts active in Alertmanager (or the ones passed in).
  triageBatch: (req: {
    alerts?: Record<string, unknown>[]
    include_silenced?: boolean
    max_alerts?: number
    max_clusters_to_llm?: number
    reasoning?: 'on' | 'off'
  }) =>
    request<TriageResult>('/api/triage/batch', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
}
