// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * 智能查询 —— natural language → PromQL, as a conversation.
 *
 * One composer, an append-only stream of answers. Each answer:
 *   • streams the generation (/api/generate/stream), which the backend already
 *     validated against the real Prometheus and repaired if needed;
 *   • runs automatically (/api/execute) and shows a time-series chart (range)
 *     or a ranked bar chart (instant) plus a table of every series;
 *   • keeps its PromQL one click away — editable, re-runnable, openable in Grafana;
 *   • takes 👍 / 👎 feedback (/api/feedback — the generation-quality store).
 * Submitting continues the conversation (follow-ups reuse the previous query);
 * 新话题 starts over.
 */

import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AlertCircleIcon, BookOpen01Icon, ChevronDownIcon, ChevronRightIcon, CopyIcon, ExternalLinkIcon,
  PencilIcon, PlayIcon, RefreshCwIcon, SendIcon, SparklesIcon, ThumbsDownIcon, ThumbsUpIcon,
} from '@hugeicons/core-free-icons'
import { Bar, BarChart, CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts'
import { toast } from 'sonner'
import { ThinkingToggle } from '@/components/ThinkingToggle'
import { useThinking } from '@/hooks/useThinking'
import { useGate } from '@/hooks/useGate'
import { api, type ApiError } from '@/lib/api'
import { ChatPanel } from '@/components/chat/panel/chat-panel'
import type { StarterGroup, ThreadSummary } from '@/components/chat/panel/types'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Textarea } from '@/components/ui/textarea'
import { Pill } from '@/components/ui/Pill'
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { OperatingOverview } from '@/components/home/OperatingOverview'
import { ExplainLogDialog, type ExplainResultPayload } from '@/components/ExplainLogDialog'
import { GenerationProgress } from '@/components/chat/generation-progress'
import { copyText } from '@/lib/clipboard'
import { NEW_QUERY_EVENT, pushHistory, relativeTime, takePending } from '@/lib/history'
import {
  formatValue, matrixToChart, MAX_CHART_SERIES, promApi, vectorRows,
  type PromExecuteResponse, type PromQuery, type PromSeries,
} from '@/lib/promql'
import { streamGenerate, streamSuggestAngles, type StreamDoneEvent } from '@/lib/streamingClient'
import { getLang, useT, translate, type Translate, uiLocale } from '@/lib/i18n'
import { chatCopy, type ChatKey } from '@/locales/chat'
import { commonCopy } from '@/locales/common'
import { apiErrorMessage } from '@/locales/errors'
import { emptyResultNamesMetrics, sameQuery, showGenerationNarrative } from '@/lib/turnNarrative'
import { cn } from '@/lib/utils'
import { HintTip } from '@/components/hint-tip'

type Phase = 'generating' | 'executing' | 'done' | 'error'
const SCOPE = 'Prometheus'

interface Turn {
  id: string
  question: string
  phase: Phase
  streamText: string | null
  startedAt: number
  writingAt: number | null
  runningAt: number | null
  thinking: string
  gen: StreamDoneEvent | null
  /** Server id of this turn, so an edited re-run can replace the stored PromQL. */
  turnId: string | null
  promptVersion: string | null
  /** The query currently shown / last run (the generated one, or the operator's edit). */
  query: PromQuery | null
  result: PromExecuteResponse | null
  error: string | null
  cached: boolean
  edited: boolean
  feedbackSent: 'up' | 'down' | null
  showNegFeedback: boolean
  feedbackError: string | null
}

function newTurn(id: string, question: string, phase: Phase): Turn {
  return {
    id, question, phase,
    streamText: phase === 'generating' ? '' : null,
    startedAt: Date.now(), writingAt: null, runningAt: null, thinking: '',
    gen: null, turnId: null, promptVersion: null, query: null, result: null, error: null,
    cached: false, edited: false, feedbackSent: null, showNegFeedback: false, feedbackError: null,
  }
}

const newId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`

/* Openers for the empty state: the vague question a newcomer would ask, each
 * expanding into concrete questions one PromQL query answers. */
const OPENER_KEYS: Array<{ q: ChatKey; options: ChatKey[] }> = [
  { q: 'opener1', options: ['opener1Opt1', 'opener1Opt2', 'opener1Opt3', 'opener1Opt4'] },
  { q: 'opener2', options: ['opener2Opt1', 'opener2Opt2', 'opener2Opt3', 'opener2Opt4'] },
  { q: 'opener3', options: ['opener3Opt1', 'opener3Opt2', 'opener3Opt3', 'opener3Opt4'] },
  { q: 'opener4', options: ['opener4Opt1', 'opener4Opt2', 'opener4Opt3', 'opener4Opt4'] },
]

function asQuery(v: unknown): PromQuery | null {
  if (!v || typeof v !== 'object') return null
  const q = v as Partial<PromQuery>
  return typeof q.expr === 'string' && q.expr ? (q as PromQuery) : null
}

export function ChatPage() {
  const t = useT(chatCopy)
  const thinking = useThinking()
  const [turns, setTurns] = useState<Turn[]>([])
  const [threadsKey, setThreadsKey] = useState(0)
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [explainSeries, setExplainSeries] = useState<PromSeries | null>(null)
  const [explainTurnId, setExplainTurnId] = useState<string | null>(null)

  const ctrlRef = useRef<AbortController | null>(null)
  const requestedThreadRef = useRef<string | null>(null)
  const execCtrls = useRef(new Map<string, AbortController>())
  const convRef = useRef<string | null>(conversationId)
  const turnIds = useRef(new Map<string, string>())
  useEffect(() => {
    convRef.current = conversationId
  }, [conversationId])

  const busy = turns.some((x) => x.phase === 'generating' || x.phase === 'executing')

  useEffect(() => {
    const ctrls = execCtrls.current
    return () => {
      ctrlRef.current?.abort()
      for (const c of ctrls.values()) c.abort()
    }
  }, [])

  const patch = useCallback((id: string, p: Partial<Turn>) => {
    setTurns((ts) => ts.map((x) => (x.id === id ? { ...x, ...p } : x)))
  }, [])

  const runExecute = useCallback(
    async (id: string, query: PromQuery, question?: string) => {
      execCtrls.current.get(id)?.abort()
      const ctrl = new AbortController()
      execCtrls.current.set(id, ctrl)
      patch(id, { phase: 'executing', runningAt: Date.now(), error: null, query })
      try {
        const r = await promApi.execute(query, question, ctrl.signal, {
          conversationId: convRef.current,
          turnId: turnIds.current.get(id) ?? null,
        })
        if (execCtrls.current.get(id) !== ctrl) return
        patch(id, { result: r, query: r.query, phase: 'done' })
      } catch (e) {
        if (ctrl.signal.aborted) return
        patch(id, { phase: 'error', error: (e as ApiError).message })
      } finally {
        if (execCtrls.current.get(id) === ctrl) execCtrls.current.delete(id)
      }
    },
    [patch],
  )

  const failRunningTurns = useCallback((phases: Phase[], message: string) => {
    setTurns((ts) =>
      ts.map((x) => (phases.includes(x.phase) ? { ...x, phase: 'error' as const, streamText: null, error: message } : x)),
    )
  }, [])

  const send = useCallback(
    (raw: string) => {
      const question = raw.trim()
      if (!question) return
      failRunningTurns(['generating'], t('interrupted'))
      const id = newId()
      setTurns((ts) => [...ts, newTurn(id, question, 'generating')])
      ctrlRef.current?.abort()
      ctrlRef.current = streamGenerate(
        { question, conversation_id: conversationId, reasoning: thinking },
        {
          onMeta: (e) => {
            if (e.conversation_id) {
              convRef.current = e.conversation_id
              setConversationId(e.conversation_id)
              setThreadsKey((k) => k + 1)
            }
            if (e.turn_id) turnIds.current.set(id, e.turn_id)
            patch(id, { promptVersion: e.prompt_version ?? null, turnId: e.turn_id ?? null })
          },
          onChunk: (e) =>
            setTurns((ts) =>
              ts.map((x) =>
                x.id === id ? { ...x, streamText: (x.streamText ?? '') + e.text, writingAt: x.writingAt ?? Date.now() } : x,
              ),
            ),
          onThinking: (e) => setTurns((ts) => ts.map((x) => (x.id === id ? { ...x, thinking: x.thinking + e.text } : x))),
          onDone: (e) => {
            patch(id, { gen: e, streamText: null, query: e.query })
            if (!e.query) {
              patch(id, { phase: 'error', error: e.explanation || e.validation_error || t('errNoQuery') })
              return
            }
            if (e.validation_error) {
              // Prometheus rejected it even after repair: show it, let the operator edit.
              patch(id, { phase: 'error', error: e.validation_error })
              return
            }
            pushHistory({ question, promql: e.query, confidence: e.confidence })
            setThreadsKey((k) => k + 1)
            void runExecute(id, e.query, question)
          },
          onError: (m) => patch(id, { phase: 'error', streamText: null, error: m || t('errGenerate') }),
        },
      )
    },
    [conversationId, failRunningTurns, patch, runExecute, t, thinking],
  )

  const sendRef = useRef(send)
  useEffect(() => {
    sendRef.current = send
  }, [send])

  /* Replay from 历史: a cached query skips the model and starts at execution. */
  useEffect(() => {
    function hydrate() {
      const p = takePending()
      if (!p?.question) return
      const q = asQuery(p.promql)
      if (!q) {
        sendRef.current(p.question)
        return
      }
      const id = newId()
      setTurns((ts) => [...ts, { ...newTurn(id, p.question, 'executing'), cached: true, query: q }])
      void runExecute(id, q)
    }
    hydrate()
    window.addEventListener('rst-pending-changed', hydrate)
    return () => window.removeEventListener('rst-pending-changed', hydrate)
  }, [runExecute])

  const stopRun = useCallback(() => {
    ctrlRef.current?.abort()
    for (const c of execCtrls.current.values()) c.abort()
    execCtrls.current.clear()
    failRunningTurns(['generating', 'executing'], t('stopped'))
  }, [failRunningTurns, t])

  const onNewTopic = useCallback(() => {
    stopRun()
    convRef.current = null
    setConversationId(null)
    setTurns([])
  }, [stopRun])

  useEffect(() => {
    window.addEventListener(NEW_QUERY_EVENT, onNewTopic)
    return () => window.removeEventListener(NEW_QUERY_EVENT, onNewTopic)
  }, [onNewTopic])

  const sendFeedback = useCallback(
    async (x: Turn, correct: boolean, comment?: string, suggested?: string) => {
      try {
        await api.feedback({
          question: x.question,
          promql: (x.query as unknown as Record<string, unknown>) ?? null,
          correct,
          comment: comment || null,
          suggested_promql: suggested ? { expr: suggested, type: x.query?.type ?? 'instant' } : null,
          prompt_version: x.promptVersion,
          promql_was_edited: x.edited,
        })
        patch(x.id, { feedbackSent: correct ? 'up' : 'down', showNegFeedback: false, feedbackError: null })
      } catch (e) {
        patch(x.id, { feedbackError: e instanceof Error ? `${t('errFeedback')}: ${e.message}` : t('errFeedback') })
      }
    },
    [patch, t],
  )

  /* Opening a past conversation replays its queries without running them. */
  const openThread = useCallback(
    async (id: string) => {
      if (id === conversationId) return
      stopRun()
      requestedThreadRef.current = id
      try {
        const c = await api.conversation(id)
        if (requestedThreadRef.current !== id) return
        convRef.current = id
        setConversationId(id)
        setTurns(
          c.turns.map((tu, i) => {
            const localId = `${id}_${i}`
            if (tu.turn_id) turnIds.current.set(localId, tu.turn_id)
            const status = tu.status ?? 'done'
            const q = asQuery(tu.promql)
            const ok = status === 'done' && !!q
            const err = ok
              ? null
              : status === 'failed'
                ? t('turnFailedReplay', { msg: apiErrorMessage({ detail: tu.error?.message ?? '', code: tu.error?.code }, tu.error?.message ?? '') })
                : status === 'aborted'
                  ? t('turnAbortedReplay')
                  : status === 'pending'
                    ? t('turnPendingReplay')
                    : t('errNoReplayableQuery')
            return {
              ...newTurn(localId, tu.question, ok ? 'done' : 'error'),
              turnId: tu.turn_id ?? null,
              cached: true,
              query: q,
              gen: ok ? { type: 'done' as const, query: q, explanation: tu.explanation ?? '', confidence: 'medium' as const } : null,
              error: err,
            }
          }),
        )
      } catch (e) {
        if (requestedThreadRef.current !== id) return
        toast.error(e instanceof Error ? `${t('errOpenThread')}: ${e.message}` : t('errOpenThread'))
      }
    },
    [conversationId, stopRun, t],
  )

  const explainTurn = turns.find((x) => x.id === explainTurnId) ?? null
  const explainPayload: ExplainResultPayload | null = useMemo(() => {
    if (!explainTurn?.result || !explainTurn.query) return null
    return {
      question: explainTurn.question,
      query: explainTurn.query,
      result: explainTurn.result.result.slice(0, 30),
      total: explainTurn.result.series_count,
    }
  }, [explainTurn])

  const threads = useThreads(threadsKey)
  const starters = useStarters()
  const title = turns[0]?.question.slice(0, 60) ?? (conversationId ? t('currentThread') : t('newThread'))

  const live = turns[turns.length - 1]
  const activityLabel =
    live && (live.phase === 'generating' || live.phase === 'executing')
      ? live.phase === 'generating'
        ? t('activityGenerating')
        : t('activityExecuting', { scope: SCOPE })
      : t('activityIdle')

  const answers = turns.map((x) => (
    <TurnView
      key={x.id}
      turn={x}
      onRetry={() => send(x.question)}
      onRun={(q, fromEditor) => {
        if (fromEditor) {
          const changed = !sameQuery(x.gen?.query, q)
          patch(x.id, { edited: changed, cached: changed ? false : x.cached })
        }
        void runExecute(x.id, q)
      }}
      onExplainResult={() => setExplainTurnId(x.id)}
      onExplainSeries={setExplainSeries}
      onFeedbackUp={() => void sendFeedback(x, true)}
      onFeedbackDownToggle={() => patch(x.id, { showNegFeedback: !x.showNegFeedback })}
      onFeedbackDown={(comment, q) => void sendFeedback(x, false, comment, q)}
      onDismissFeedbackError={() => patch(x.id, { feedbackError: null })}
    />
  ))

  return (
    <div className="flex min-h-[calc(100svh-var(--header-height)-2rem)] flex-col">
      <h1 className="sr-only">{t('srTitle')}</h1>
      <ChatPanel
        turns={turns}
        answers={answers}
        busy={busy}
        activity={activityLabel}
        title={title}
        threads={threads}
        activeThreadId={conversationId}
        starters={starters}
        heading={t('heading')}
        overview={<OperatingOverview />}
        tools={<ThinkingToggle />}
        placeholder={t('composerPlaceholder')}
        viewerName={t('viewerName')}
        onOpenThread={(id) => void openThread(id)}
        onDeleteThread={(id) => {
          void api
            .conversationDelete(id)
            .then(() => setThreadsKey((k) => k + 1))
            .catch((e: ApiError) => toast.error(e.message))
        }}
        onNew={onNewTopic}
        onAsk={send}
        onStop={stopRun}
      />

      <ExplainLogDialog
        open={!!explainSeries}
        onOpenChange={(v) => !v && setExplainSeries(null)}
        doc={explainSeries as unknown as Record<string, unknown> | null}
      />
      <ExplainLogDialog
        open={!!explainTurnId}
        onOpenChange={(v) => !v && setExplainTurnId(null)}
        doc={null}
        resultPayload={explainPayload}
        onUseSuggestion={(s) => {
          setExplainTurnId(null)
          send(s)
        }}
      />
    </div>
  )
}

function useStarters(): StarterGroup[] {
  const t = useT(chatCopy)
  return useMemo<StarterGroup[]>(
    () => [
      {
        id: 'samples',
        label: t('starterSamples'),
        icon: <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} aria-hidden="true" />,
        questions: OPENER_KEYS.map(({ q, options }) => ({
          label: t(q),
          hint: t(options[0]),
          text: t(q),
          angles: options.map((k) => t(k)),
          suggest: (existing, onAngle) =>
            streamSuggestAngles({ question: t(q), indices: [], existing, lang: getLang() }, onAngle),
        })),
      },
    ],
    [t],
  )
}

function useThreads(reloadKey: number): ThreadSummary[] {
  const [threads, setThreads] = useState<ThreadSummary[]>([])
  useEffect(() => {
    let live = true
    void api
      .conversationsList({ limit: 30 })
      .then(({ conversations }) => {
        if (!live) return
        const dayAgo = Date.now() - 24 * 3600 * 1000
        setThreads(
          conversations.map((c) => ({
            id: c.id,
            title: c.first_question?.slice(0, 60) || translate(chatCopy, 'emptyThreadTitle'),
            updatedLabel: relativeTime(c.last_at * 1000),
            recency: c.last_at * 1000 >= dayAgo ? ('today' as const) : ('earlier' as const),
            note:
              c.last_status === 'failed'
                ? translate(chatCopy, 'threadLastFailed')
                : c.last_status === 'aborted'
                  ? translate(chatCopy, 'threadLastAborted')
                  : c.last_status === 'pending'
                    ? translate(chatCopy, 'threadLastPending')
                    : c.turn_count > 1
                      ? translate(chatCopy, 'turnCount', { n: c.turn_count })
                      : undefined,
          })),
        )
      })
      .catch(() => {})
    return () => {
      live = false
    }
  }, [reloadKey])
  return threads
}

// ───────────────────────────── one answer ─────────────────────────────

interface TurnViewProps {
  turn: Turn
  onRetry: () => void
  onRun: (q: PromQuery, edited: boolean) => void
  onExplainResult: () => void
  onExplainSeries: (s: PromSeries) => void
  onFeedbackUp: () => void
  onFeedbackDownToggle: () => void
  onFeedbackDown: (comment: string, correctedExpr?: string) => void
  onDismissFeedbackError: () => void
}

function TurnView({
  turn, onRetry, onRun, onExplainResult, onExplainSeries,
  onFeedbackUp, onFeedbackDownToggle, onFeedbackDown, onDismissFeedbackError,
}: TurnViewProps) {
  const t = useT(chatCopy)
  const [queryOpen, setQueryOpen] = useState(false)
  const openedForEmpty = useRef(false)
  const gen = turn.gen
  const res = turn.result
  const empty = !!res && res.result.length === 0
  const grafana = res?.grafana_url ?? gen?.grafana_url ?? null
  const narrate = !!gen && showGenerationNarrative(turn.edited)
  // An empty run is the moment the operator needs the editor. Open it once;
  // closing it afterwards stays closed.
  useEffect(() => {
    if (empty && turn.phase === 'done' && !openedForEmpty.current) {
      openedForEmpty.current = true
      setQueryOpen(true)
    }
  }, [empty, turn.phase])

  return (
    <Frame
      dense
      spacing="sm"
      stacked
      className="flex w-full min-w-0 flex-col dark:border-white/15 [&_[data-slot=frame-panel-header]+[data-slot=frame-panel]]:rounded-t-none"
      aria-busy={turn.phase === 'generating' || turn.phase === 'executing' || undefined}
    >
      <FrameHeader className="flex-row flex-wrap items-center gap-2 py-2">
        {/* 每一轮卡头原来还挂着「· Prometheus」：这个产品只查 Prometheus，每轮重复一遍没有信息量。 */}
        <FrameTitle className="shrink-0 text-sm">{turn.cached ? t('replay') : phaseLabel(t, turn.phase)}</FrameTitle>
        <div className="ms-auto flex flex-wrap items-center gap-2">
          {res && (
            <span className="hidden items-center gap-1.5 text-xs text-muted-foreground tabular-nums sm:flex">
              <span>{t('seriesCount', { n: res.series_count.toLocaleString(uiLocale()) })}</span>
              <ChromeDot />
              <span>{res.took_ms} ms</span>
            </span>
          )}
          {narrate && gen?.provider === 'heuristic' && (
            <span className="inline-flex items-center gap-1">
              <Pill tone="gray">{t('heuristicBadge')}</Pill>
              {/* 怎么修（去配模型）原来只在 title 里，键盘和读屏拿不到。 */}
              <HintTip text={t('heuristicTitle')} />
            </span>
          )}
          {narrate && gen?.unverified && <Pill tone="sev-medium">{t('unverifiedBadge')}</Pill>}
          {narrate && !!gen?.repaired && <Pill tone="gray">{t('repairedBadge')}</Pill>}
          {gen && narrate && !turn.cached && (
            <span className="inline-flex items-center gap-1">
              <Pill tone={confidenceTone(gen.confidence)}>
                {t('confidence', { level: confidenceLabel(t, gen.confidence) })}
              </Pill>
              {/* 原因（confidence_reason）在下面正文里已经写着，问号只讲等级怎么来的。 */}
              <HintTip text={t('confidenceTitle')} />
            </span>
          )}
          {turn.query && (
            <FeedbackButtons sent={turn.feedbackSent} onUp={onFeedbackUp} onDownClick={onFeedbackDownToggle} />
          )}
        </div>
      </FrameHeader>

      <FramePanel className="space-y-4 py-4 bg-card shadow-none!">
        {(turn.phase === 'generating' || turn.phase === 'executing') && (
          <GenerationProgress
            startedAt={turn.startedAt}
            writingAt={turn.writingAt}
            runningAt={turn.runningAt}
            thinking={turn.thinking}
            scope={SCOPE}
          />
        )}

        {narrate && gen?.explanation && <p className="text-15 leading-relaxed text-foreground">{gen.explanation}</p>}
        {narrate && gen?.confidence_reason && gen.confidence !== 'high' && (
          <p className="text-12 text-muted-foreground">{gen.confidence_reason}</p>
        )}

        {turn.cached && !res && turn.query && !turn.error && (
          <Button variant="outline" size="sm" onClick={() => onRun(turn.query!, false)}>
            <HugeiconsIcon icon={PlayIcon} strokeWidth={2} className="size-3.5" />
            {t('runQuery')}
          </Button>
        )}

        {turn.error && <TurnError message={turn.error} onRetry={onRetry} />}

        {turn.feedbackError && (
          <p className="inline-flex items-center gap-1.5 text-12 text-destructive">
            <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-3.5 shrink-0" />
            {turn.feedbackError}
            <button type="button" onClick={onDismissFeedbackError} className="ml-1 underline underline-offset-2 hover:opacity-80">
              {t('gotIt')}
            </button>
          </p>
        )}

        {turn.showNegFeedback && (
          <NegFeedbackForm initialExpr={turn.query?.expr ?? ''} onCancel={onFeedbackDownToggle} onSubmit={onFeedbackDown} />
        )}

        {empty && (
          <p className="text-13 text-muted-foreground">
            {emptyResultNamesMetrics(turn.edited, gen?.missing_metrics)
              ? t('emptyResultMissing', { names: gen?.missing_metrics?.join(', ') ?? '' })
              : t('emptyResult')}
          </p>
        )}

        {res && !empty && <ResultView res={res} onExplainSeries={onExplainSeries} />}

        {res && !empty && (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button variant="outline" className="rounded-full" size="sm" onClick={onExplainResult}>
              <HugeiconsIcon icon={SparklesIcon} strokeWidth={2} className="size-3.5" />
              {t('explainResults')}
            </Button>
          </div>
        )}

        {narrate && !!gen?.kb_sources?.length && (
          <p className="flex flex-wrap items-center gap-1.5 text-12 text-muted-foreground">
            <HugeiconsIcon icon={BookOpen01Icon} strokeWidth={2} className="size-3.5" />
            {t('kbCited')}
            {gen.kb_sources.map((s) => (
              <span key={s.doc_id} className="rounded bg-muted px-1.5 py-0.5">{s.title}</span>
            ))}
          </p>
        )}
      </FramePanel>

      {(turn.query || turn.streamText) && (
        <FramePanel className="bg-muted/40 py-3 shadow-none!">
          <button
            type="button"
            onClick={() => setQueryOpen((v) => !v)}
            className="inline-flex items-center gap-1 text-12 text-muted-foreground transition-colors hover:text-foreground"
            aria-expanded={queryOpen}
          >
            <HugeiconsIcon icon={queryOpen ? ChevronDownIcon : ChevronRightIcon} strokeWidth={2} className="size-3.5" />
            {t('showGeneratedQuery')}
            {turn.edited && (
              <span className="ml-1 inline-flex items-center gap-1 text-info">
                <HugeiconsIcon icon={PencilIcon} strokeWidth={2} className="size-3" /> {t('handEdited')}
              </span>
            )}
          </button>
          {!queryOpen && turn.query && (
            <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-all font-mono text-12 text-foreground">{turn.query.expr}</pre>
          )}
          {queryOpen && turn.streamText && !turn.query && (
            <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap font-mono text-12 text-muted-foreground">{turn.streamText}</pre>
          )}
          {queryOpen && turn.query && (
            <QueryEditor
              key={JSON.stringify(turn.query)}
              query={turn.query}
              grafanaUrl={grafana}
              busy={turn.phase === 'executing'}
              onRun={(q) => onRun(q, true)}
            />
          )}
        </FramePanel>
      )}
    </Frame>
  )
}

// ───────────────────────────── results ─────────────────────────────

function ResultView({ res, onExplainSeries }: { res: PromExecuteResponse; onExplainSeries: (s: PromSeries) => void }) {
  const t = useT(chatCopy)
  const isMatrix = res.resultType === 'matrix'
  const [view, setView] = useState<'chart' | 'table'>('chart')
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-1" role="tablist">
        {(['chart', 'table'] as const).map((v) => (
          <button
            key={v}
            type="button"
            role="tab"
            aria-selected={view === v}
            onClick={() => setView(v)}
            className={cn(
              'rounded-md px-2.5 py-1 text-12 transition-colors',
              view === v ? 'bg-accent text-foreground' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {v === 'chart' ? t('viewChart') : t('viewTable')}
          </button>
        ))}
        {res.truncated && <span className="ms-2 text-12 text-muted-foreground">{t('truncatedNote', { n: res.result.length })}</span>}
      </div>
      {view === 'chart' ? (
        isMatrix ? <SeriesChart series={res.result} /> : <VectorChart series={res.result} />
      ) : (
        <SeriesTable series={res.result} matrix={isMatrix} onExplain={onExplainSeries} />
      )}
      {view === 'chart' && res.result.length > MAX_CHART_SERIES && (
        <p className="text-12 text-muted-foreground">{t('chartTopNote', { n: MAX_CHART_SERIES })}</p>
      )}
    </div>
  )
}

const CHART_COLORS = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)', 'var(--chart-5)']

function SeriesChart({ series }: { series: PromSeries[] }) {
  const { rows, keys } = useMemo(() => matrixToChart(series), [series])
  const config = useMemo<ChartConfig>(
    () => Object.fromEntries(keys.map((k, i) => [k.key, { label: k.label, color: CHART_COLORS[i % CHART_COLORS.length] }])),
    [keys],
  )
  return (
    <ChartContainer config={config} className="h-[260px] w-full">
      <LineChart data={rows} margin={{ left: 4, right: 12, top: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis
          dataKey="ts"
          type="number"
          domain={['dataMin', 'dataMax']}
          tickFormatter={(v: number) => new Date(v * 1000).toLocaleTimeString(uiLocale(), { hour: '2-digit', minute: '2-digit' })}
          tick={{ fontSize: 11 }}
        />
        <YAxis width={56} tickFormatter={(v: number) => formatValue(v)} tick={{ fontSize: 11 }} />
        <ChartTooltip
          content={
            <ChartTooltipContent
              labelFormatter={(_, p) => {
                const ts = (p?.[0]?.payload as { ts?: number } | undefined)?.ts
                return ts ? new Date(ts * 1000).toLocaleString(uiLocale()) : ''
              }}
              formatter={(value, name) => (
                <span className="flex w-full justify-between gap-3">
                  <span className="text-muted-foreground">{config[String(name)]?.label}</span>
                  <span className="font-mono tabular-nums">{formatValue(Number(value))}</span>
                </span>
              )}
            />
          }
        />
        {keys.map((k) => (
          <Line key={k.key} dataKey={k.key} type="monotone" dot={false} strokeWidth={1.5}
            stroke={`var(--color-${k.key})`} isAnimationActive={false} connectNulls />
        ))}
      </LineChart>
    </ChartContainer>
  )
}

function VectorChart({ series }: { series: PromSeries[] }) {
  const rows = useMemo(() => vectorRows(series).slice(0, MAX_CHART_SERIES), [series])
  const config: ChartConfig = { value: { label: 'value', color: 'var(--chart-1)' } }
  return (
    <ChartContainer config={config} className="w-full" style={{ height: Math.max(80, rows.length * 28 + 24) }}>
      <BarChart data={rows} layout="vertical" margin={{ left: 4, right: 24, top: 4, bottom: 4 }}>
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="label" width={180} tick={{ fontSize: 11 }}
          tickFormatter={(v: string) => (v.length > 28 ? `${v.slice(0, 27)}…` : v)} />
        <ChartTooltip content={<ChartTooltipContent formatter={(v) => formatValue(Number(v))} hideIndicator />} />
        <Bar dataKey="value" fill="var(--color-value)" radius={3} isAnimationActive={false}
          label={{ position: 'right', fontSize: 11, formatter: (v: unknown) => formatValue(Number(v)) }} />
      </BarChart>
    </ChartContainer>
  )
}

function SeriesTable({ series, matrix, onExplain }: { series: PromSeries[]; matrix: boolean; onExplain: (s: PromSeries) => void }) {
  const t = useT(chatCopy)
  const rows = useMemo(() => {
    const vr = vectorRows(series)
    return vr.map((r) => {
      const s = series.find((x) => x.metric === r.metric)!
      const nums = (s.values ?? []).map((v) => Number(v[1])).filter(Number.isFinite)
      return { ...r, series: s, min: nums.length ? Math.min(...nums) : null, max: nums.length ? Math.max(...nums) : null }
    })
  }, [series])
  return (
    <div className="max-h-[420px] overflow-auto rounded-lg [box-shadow:var(--shadow-ring-light)]">
      <table className="w-full text-12">
        <thead className="sticky top-0 bg-muted text-left text-muted-foreground">
          <tr>
            <th className="px-3 py-2 font-medium">{t('colSeries')}</th>
            <th className="px-3 py-2 text-right font-medium">{matrix ? t('colLatest') : t('colValue')}</th>
            {matrix && <th className="px-3 py-2 text-right font-medium">{t('colMin')}</th>}
            {matrix && <th className="px-3 py-2 text-right font-medium">{t('colMax')}</th>}
            <th className="w-0 px-2" />
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-border/60 align-top">
              <td className="px-3 py-1.5 font-mono">
                {Object.entries(r.metric).map(([k, v]) => (
                  <span key={k} className="mr-2 inline-block">
                    <span className="text-muted-foreground">{k}=</span>
                    {v}
                  </span>
                ))}
              </td>
              <td className="px-3 py-1.5 text-right font-mono tabular-nums" title={r.raw}>{formatValue(r.value)}</td>
              {matrix && <td className="px-3 py-1.5 text-right font-mono tabular-nums">{formatValue(r.min)}</td>}
              {matrix && <td className="px-3 py-1.5 text-right font-mono tabular-nums">{formatValue(r.max)}</td>}
              <td className="px-2 py-1">
                <button type="button" onClick={() => onExplain(r.series)}
                  className="whitespace-nowrap text-11 text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
                  {t('explainSeries')}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ───────────────────────────── PromQL editor ─────────────────────────────

function QueryEditor({ query, grafanaUrl, busy, onRun }: {
  query: PromQuery
  grafanaUrl: string | null
  busy: boolean
  onRun: (q: PromQuery) => void
}) {
  const t = useT(chatCopy)
  const [expr, setExpr] = useState(query.expr)
  const [type, setType] = useState<PromQuery['type']>(query.type)
  const [start, setStart] = useState(query.start ?? 'now-1h')
  const [end, setEnd] = useState(query.end ?? 'now')
  const [step, setStep] = useState(query.step ?? '1m')
  const [copied, setCopied] = useState(false)
  const ids = useId()
  const run = () => {
    if (!expr.trim() || busy) return
    onRun(type === 'range' ? { expr, type, start, end, step } : { expr, type })
  }
  const input = 'h-8 rounded-md bg-card px-2 font-mono text-12 outline-none [box-shadow:var(--shadow-ring-light)] focus:[box-shadow:var(--shadow-ring)]'
  return (
    <div className="mt-2 space-y-2.5">
      <Textarea
        value={expr}
        onChange={(e) => setExpr(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) run()
        }}
        spellCheck={false}
        aria-label="PromQL"
        className="min-h-[72px] font-mono text-12"
      />
      <div className="flex flex-wrap items-center gap-2 text-12">
        {/* 二选一用分段控件：两档都摆在眼前，少点开一次下拉。组名就是原来的标签。 */}
        <ToggleGroup
          multiple={false}
          variant="outline"
          size="sm"
          aria-label={t('queryType')}
          value={[type]}
          onValueChange={(v) => { if (v[0]) setType(v[0] as PromQuery['type']) }}
        >
          <ToggleGroupItem value="instant">{t('typeInstant')}</ToggleGroupItem>
          <ToggleGroupItem value="range">{t('typeRange')}</ToggleGroupItem>
        </ToggleGroup>
        {type === 'range' && (
          <>
            <label htmlFor={`${ids}-start`} className="text-muted-foreground">{t('rangeStart')}</label>
            <input id={`${ids}-start`} value={start} onChange={(e) => setStart(e.target.value)} className={cn(input, 'w-24')} />
            <label htmlFor={`${ids}-end`} className="text-muted-foreground">{t('rangeEnd')}</label>
            <input id={`${ids}-end`} value={end} onChange={(e) => setEnd(e.target.value)} className={cn(input, 'w-20')} />
            <label htmlFor={`${ids}-step`} className="text-muted-foreground">{t('rangeStep')}</label>
            <input id={`${ids}-step`} value={step} onChange={(e) => setStep(e.target.value)} className={cn(input, 'w-16')} />
          </>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" className="rounded-full" onClick={run} disabled={!expr.trim() || busy} aria-busy={busy || undefined}>
          <HugeiconsIcon icon={PlayIcon} strokeWidth={2} className="size-3.5" />
          {t('runEdited')}
        </Button>
        {grafanaUrl ? (
          <Button variant="outline" size="sm" className="rounded-full" render={<a href={grafanaUrl} target="_blank" rel="noopener noreferrer" />}>
            <HugeiconsIcon icon={ExternalLinkIcon} strokeWidth={2} className="size-3.5" />
            {t('openInGrafana')}
          </Button>
        ) : (
          <span className="text-12 text-muted-foreground">{t('grafanaNotConfigured')}</span>
        )}
        <Button
          variant="ghost"
          size="sm"
          className="rounded-full"
          onClick={() => {
            void copyText(expr).then(() => {
              setCopied(true)
              setTimeout(() => setCopied(false), 1500)
            })
          }}
        >
          <HugeiconsIcon icon={CopyIcon} strokeWidth={2} className="size-3.5" />
          {copied ? t('copied') : t('copyQuery')}
        </Button>
      </div>
    </div>
  )
}

// ───────────────────────────── small pieces ─────────────────────────────

function ChromeDot() {
  return <span aria-hidden="true" className="size-1 shrink-0 rounded-full bg-muted-foreground/40" />
}

function TurnError({ message, onRetry }: { message: string; onRetry: () => void }) {
  const t = useT(chatCopy)
  return (
    <Alert variant="destructive">
      <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
      <AlertDescription>
        <div className="flex flex-col items-start gap-2">
          <span className="whitespace-pre-wrap">{message}</span>
          <Button variant="outline" size="sm" onClick={onRetry}>
            <HugeiconsIcon icon={RefreshCwIcon} strokeWidth={2} className="size-3.5" />
            {t('retry')}
          </Button>
        </div>
      </AlertDescription>
    </Alert>
  )
}

function FeedbackButtons({ sent, onUp, onDownClick }: { sent: 'up' | 'down' | null; onUp: () => void; onDownClick: () => void }) {
  const t = useT(chatCopy)
  const gate = useGate('write')
  const hintId = useId()
  if (sent) {
    const up = sent === 'up'
    return (
      <span className={cn('inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-11 font-medium',
        up ? 'bg-success-subtle text-success-foreground' : 'bg-destructive-subtle text-destructive-foreground')}>
        <HugeiconsIcon icon={up ? ThumbsUpIcon : ThumbsDownIcon} strokeWidth={2} className="size-3" />
        {up ? t('feedbackUpDone') : t('feedbackDownDone')}
      </span>
    )
  }
  const btn = 'inline-flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors'
  return (
    <div className="flex items-center gap-1">
      <button type="button" aria-disabled={!gate.allowed || undefined} aria-describedby={gate.allowed ? undefined : hintId}
        onClick={gate.allowed ? onUp : undefined} aria-label={t('feedbackUpTitle')}
        className={cn(btn, 'hover:bg-success-subtle hover:text-success-foreground')}
        title={gate.allowed ? t('feedbackUpTitle') : gate.reason}>
        <HugeiconsIcon icon={ThumbsUpIcon} strokeWidth={2} className="size-3.5" />
      </button>
      <button type="button" aria-disabled={!gate.allowed || undefined} aria-describedby={gate.allowed ? undefined : hintId}
        onClick={gate.allowed ? onDownClick : undefined} aria-label={t('feedbackDownTitle')}
        className={cn(btn, 'hover:bg-destructive-subtle hover:text-destructive-foreground')}
        title={gate.allowed ? t('feedbackDownTitle') : gate.reason}>
        <HugeiconsIcon icon={ThumbsDownIcon} strokeWidth={2} className="size-3.5" />
      </button>
      {!gate.allowed && <span id={hintId} className="sr-only">{gate.reason}</span>}
    </div>
  )
}

function NegFeedbackForm({ initialExpr, onCancel, onSubmit }: {
  initialExpr: string
  onCancel: () => void
  onSubmit: (comment: string, correctedExpr?: string) => void
}) {
  const t = useT(chatCopy)
  const c = useT(commonCopy)
  const [comment, setComment] = useState('')
  const [expr, setExpr] = useState('')
  return (
    <div className="space-y-3 rounded-xl bg-destructive-subtle px-4 py-3">
      <div className="flex items-center gap-2">
        <HugeiconsIcon icon={ThumbsDownIcon} strokeWidth={2} className="size-3.5 text-destructive" />
        <span className="text-13 font-medium text-destructive-foreground">{t('negHeading')}</span>
      </div>
      <Textarea value={comment} onChange={(e) => setComment(e.target.value)} placeholder={t('negCommentPlaceholder')}
        aria-label={t('negHeading')} className="min-h-[60px] text-13" />
      <Textarea value={expr} onChange={(e) => setExpr(e.target.value)} placeholder={initialExpr || t('negQueryPlaceholder')}
        aria-label={t('negQueryPlaceholder')} className="min-h-[60px] font-mono text-12" />
      <div className="flex items-center gap-2">
        <Button size="sm" onClick={() => onSubmit(comment.trim(), expr.trim() || undefined)}>
          <HugeiconsIcon icon={SendIcon} strokeWidth={2} className="size-3" />
          {t('submitFeedback')}
        </Button>
        <Button variant="ghost" size="sm" onClick={onCancel}>{c('cancel')}</Button>
      </div>
    </div>
  )
}

function phaseLabel(t: Translate<ChatKey>, p: Phase): string {
  return { generating: t('phaseGenerating'), executing: t('phaseExecuting'), done: t('phaseDone'), error: t('phaseError') }[p]
}

function confidenceLabel(t: Translate<ChatKey>, c: 'low' | 'medium' | 'high'): string {
  return { low: t('confLow'), medium: t('confMedium'), high: t('confHigh') }[c]
}

function confidenceTone(c: 'low' | 'medium' | 'high') {
  if (c === 'high') return 'sev-info' as const
  if (c === 'medium') return 'gray' as const
  return 'sev-medium' as const
}

export default ChatPage
