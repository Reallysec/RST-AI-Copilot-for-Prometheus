// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * 两个 AI 弹窗：事件解读（解释日志 / 解读结果）和深入调查。
 *
 * 合成一份是因为它们的下半截是同一套：导出 / 分享那一组按钮、飞书发送、降级
 * 提示、重试。上半截各说各的，键前缀分开（`ex` / `inv`）。
 */
export type DialogsKey =
  // 共用
  | 'confidence'
  | 'exportShare'
  | 'copyMarkdown'
  | 'copied'
  | 'copyFailed'
  | 'clipboardUnsupported'
  | 'exportMarkdownFile'
  | 'sendToFeishu'
  | 'sentToFeishu'
  | 'sendFailedRetry'
  | 'feishuHint'
  | 'degradedTitle'
  | 'retry'
  // 事件解读
  | 'exErrExplain'
  | 'exHeadingResult'
  | 'exHeadingLog'
  | 'exTitleResult'
  | 'exTitleLog'
  | 'exWhatResult'
  | 'exWhatLog'
  | 'exReanalyseTitle'
  | 'exReanalyse'
  | 'exOpenInInvestigation'
  | 'exMdSeverity'
  | 'exMdConfidence'
  | 'exMdKeyFields'
  | 'exMdIndicators'
  | 'exMdInvestigation'
  | 'exRagUsed'
  | 'exSecKeyFields'
  | 'exSecIndicators'
  | 'exSecInvestigation'
  | 'exSecInvestigationClickable'
  | 'exUseSuggestionTitle'
  | 'exDegradedBody'
  | 'exAnalysing'
  // 深入调查
  | 'invTitle'
  | 'invErrInvestigate'
  | 'invSubjectHint'
  | 'invDetectionQuestion'
  | 'invNotifyPushed'
  | 'invNotifyNoChannel'
  | 'invNotifyFailed'
  | 'invConfirmEscalate'
  | 'invReportTitle'
  | 'invFeishuDoc'
  | 'invFeishuAnnounced'
  | 'invFeishuSubmitted'
  | 'invFeishuFailed'
  | 'invErrExport'
  | 'invLikelyFp'
  | 'invAgenticRounds'
  | 'invRounds'
  | 'invContextCount'
  | 'invRagCount'
  | 'invBasicOnly'
  | 'invGeneratingReport'
  | 'invDownloaded'
  | 'invExportReport'
  | 'invDisposition'
  | 'invToDetectionRuleTitle'
  | 'invToDetectionRule'
  | 'invNotifyTitle'
  | 'invNotified'
  | 'invNotify'
  | 'invSecFp'
  | 'invSecTimeline'
  | 'invSecCauses'
  | 'invColCause'
  | 'invSecSignals'
  | 'invSecEvidence'
  | 'invEvidenceSeries'
  | 'invSecKb'
  | 'sevWarning'
  | 'invColEvidence'
  | 'invSecAssets'
  | 'invSecRecommendation'
  | 'invSecDetails'
  | 'invSecAgentic'
  | 'invStepFailed'
  | 'invStepHits'
  | 'invTraceOk'
  | 'invTraceFailed'
  | 'invStepArgs'
  | 'invDegradedBody'
  | 'invDegradedNoLlm'
  | 'invAnalysing'

export const dialogsCopy = {
  zh: {
    confidence: '置信度',
    exportShare: '导出 / 分享',
    copyMarkdown: '复制 Markdown',
    copied: '已复制',
    copyFailed: '复制失败',
    clipboardUnsupported: '当前环境不支持剪贴板，请改用「导出」',
    exportMarkdownFile: '导出 Markdown 文件',
    sendToFeishu: '发送到飞书',
    sentToFeishu: '已发送到飞书',
    sendFailedRetry: '发送失败，重试',
    feishuHint: '生成飞书云文档并通告到群。发过即锁，避免刷屏。',
    degradedTitle: 'AI 结果降级',
    retry: '重试',

    exErrExplain: '解释失败',
    exHeadingResult: '解读结果',
    exHeadingLog: '解读序列',
    exTitleResult: '查询结果解读',
    exTitleLog: '序列解读',
    exWhatResult: '这批查询结果',
    exWhatLog: '这条序列',
    exReanalyseTitle: '忽略缓存，重新让 AI 分析一次',
    exReanalyse: '重新分析',
    exOpenInInvestigation: '在告警调查中打开',
    exMdSeverity: '- 严重度：{v}',
    exMdConfidence: '- 置信度：{v}',
    exMdKeyFields: '## 关键字段',
    exMdIndicators: '## 关注点',
    exMdInvestigation: '## 排查建议',
    exRagUsed: '参考了 {n} 篇知识库文档',
    exSecKeyFields: '关键字段',
    exSecIndicators: '关注点',
    exSecInvestigation: '排查建议',
    exSecInvestigationClickable: '排查建议 · 点击任意一条按它重新查询',
    exUseSuggestionTitle: '按这条建议重新生成查询',
    exDegradedBody: '模型本次返回无法解析，下方为安全占位结果。请稍后重试，或换一条数据再试。',
    exAnalysing: 'AI 正在分析{what}…',

    invTitle: '告警调查',
    invErrInvestigate: '调查失败',
    invSubjectHint: '（重点主体 {type}:{id}）',
    invDetectionQuestion: '为这类故障生成告警规则：{alertType}{subjectHint}。{summary}',
    invNotifyPushed: '已推送到 {n} 个目标',
    invNotifyNoChannel: '无匹配目标：没有投递目标订阅调查结论，或严重度未达其最低严重度（在「通知」页配置）',
    invNotifyFailed: '推送失败',
    invConfirmEscalate: '已标记为升级。是否推送给值班 / 飞书群？',
    invReportTitle: '告警调查报告 · {alertType}',
    invFeishuDoc: '云文档：{url}',
    invFeishuAnnounced: '已通告 {n} 个飞书群',
    invFeishuSubmitted: '已提交',
    invFeishuFailed: '发送失败',
    invErrExport: '导出失败',
    invLikelyFp: '疑似误报',
    invAgenticRounds: '自主调查',
    invRounds: '{n} 轮',
    invContextCount: '上下文 {n} 条',
    invRagCount: '知识库 {n} 篇',
    invBasicOnly: '这是基础调查，只查询一轮上下文。企业版由 AI 自主多轮取证。',
    invGeneratingReport: '正在生成报告…',
    invDownloaded: '已下载 {size}',
    invExportReport: '导出事件报告 (Markdown)',
    invDisposition: '处置',
    invToDetectionRuleTitle: '把确认的故障转成 Prometheus 告警规则，下次提前发现',
    invToDetectionRule: '转成告警规则',
    invNotifyTitle: '把这条调查结论推送到所有订阅了调查结论的投递目标',
    invNotified: '已推送',
    invNotify: '推送结论',
    invSecFp: '误报判定',
    invSecTimeline: '时间线',
    invSecCauses: '可能原因',
    invColCause: '原因',
    invSecSignals: '相关信号',
    invSecEvidence: '实时指标证据（已执行的 PromQL）',
    invEvidenceSeries: '{n} 条序列',
    invSecKb: '引用的运维手册 / 知识库',
    sevWarning: '警告',
    invColEvidence: '证据',
    invSecAssets: '受影响对象',
    invSecRecommendation: '处置建议',
    invSecDetails: '依据与过程',
    invSecAgentic: '查询过程 (agentic)',
    invStepFailed: '失败',
    invStepHits: '{n} 条序列',
    invTraceOk: '{n} 步，全部成功',
    invTraceFailed: '{n} 步，{f} 步失败',
    invStepArgs: '调用参数',
    invDegradedBody: '模型本次返回无法解析，下方为安全占位结果。请稍后重试，或换一条告警再试。',
    invDegradedNoLlm: '还没有配置大模型，没有做根因推断：下方是按实时指标和运维手册整理的证据。在「AI 设置」配置模型后可得到 AI 分析。',
    invAnalysing: 'AI 正在分析告警 + 拉取上下文（可能要 30-60 秒）…',
  },
  en: {
    confidence: 'Confidence',
    exportShare: 'Export / share',
    copyMarkdown: 'Copy Markdown',
    copied: 'Copied',
    copyFailed: 'Could not copy',
    clipboardUnsupported: 'The clipboard is unavailable here — use Export instead',
    exportMarkdownFile: 'Export a Markdown file',
    sendToFeishu: 'Send to Feishu',
    sentToFeishu: 'Sent to Feishu',
    sendFailedRetry: 'Send failed — retry',
    feishuHint: 'Creates a Feishu doc and announces it to the group. Locked after one send so it cannot spam.',
    degradedTitle: 'Degraded AI result',
    retry: 'Retry',

    exErrExplain: 'Could not explain',
    exHeadingResult: 'Result readout',
    exHeadingLog: 'Series explanation',
    exTitleResult: 'Query result readout',
    exTitleLog: 'Series explanation',
    exWhatResult: 'these results',
    exWhatLog: 'this series',
    exReanalyseTitle: 'Ignore the cache and have the AI analyse it again',
    exReanalyse: 'Analyse again',
    exOpenInInvestigation: 'Open as an investigation',
    exMdSeverity: '- Severity: {v}',
    exMdConfidence: '- Confidence: {v}',
    exMdKeyFields: '## Key fields',
    exMdIndicators: '## What to watch',
    exMdInvestigation: '## Next steps',
    exRagUsed: 'Used {n} runbook documents',
    exSecKeyFields: 'Key fields',
    exSecIndicators: 'What to watch',
    exSecInvestigation: 'Next steps',
    exSecInvestigationClickable: 'Next steps · click one to re-query with it',
    exUseSuggestionTitle: 'Regenerate the query from this suggestion',
    exDegradedBody:
      'The model returned something unparseable, so a safe placeholder is shown below. Try again shortly, or with different data.',
    exAnalysing: 'Analysing {what}…',

    invTitle: 'Alert investigation',
    invErrInvestigate: 'Investigation failed',
    invSubjectHint: ' (focus subject {type}:{id})',
    invDetectionQuestion: 'Write an alert rule for this fault: {alertType}{subjectHint}. {summary}',
    invNotifyPushed: 'Pushed to {n} destinations',
    invNotifyNoChannel:
      'No matching destination: none subscribes to investigation findings, or the severity is below its minimum (set it up under Notifications)',
    invNotifyFailed: 'Push failed',
    invConfirmEscalate: 'Marked as escalated. Push it to the on-call channel?',
    invReportTitle: 'Alert investigation report · {alertType}',
    invFeishuDoc: 'Doc: {url}',
    invFeishuAnnounced: 'Announced to {n} Feishu groups',
    invFeishuSubmitted: 'Submitted',
    invFeishuFailed: 'Send failed',
    invErrExport: 'Export failed',
    invLikelyFp: 'Likely false positive',
    invAgenticRounds: 'Agentic',
    invRounds: '{n} rounds',
    invContextCount: '{n} context docs',
    invRagCount: '{n} runbook passages',
    invBasicOnly: 'This is a basic investigation with one round of context. In Enterprise the AI gathers evidence over several rounds.',
    invGeneratingReport: 'Generating the report…',
    invDownloaded: 'Downloaded {size}',
    invExportReport: 'Export the incident report (Markdown)',
    invDisposition: 'Disposition',
    invToDetectionRuleTitle: 'Turn the confirmed fault into a Prometheus alert rule so it is caught early next time',
    invToDetectionRule: 'Make an alert rule',
    invNotifyTitle: 'Push this conclusion to every destination subscribed to investigation findings',
    invNotified: 'Pushed',
    invNotify: 'Push the conclusion',
    invSecFp: 'False-positive assessment',
    invSecTimeline: 'Timeline',
    invSecCauses: 'Probable causes',
    invColCause: 'Cause',
    invSecSignals: 'Correlated signals',
    invSecEvidence: 'Live metric evidence (PromQL run)',
    invEvidenceSeries: '{n} series',
    invSecKb: 'Runbooks / knowledge base cited',
    sevWarning: 'Warning',
    invColEvidence: 'Evidence',
    invSecAssets: 'Affected targets',
    invSecRecommendation: 'Recommended action',
    invSecDetails: 'Evidence and process',
    invSecAgentic: 'Query trace (agentic)',
    invStepFailed: 'failed',
    invStepHits: '{n} series',
    invTraceOk: '{n} steps, all succeeded',
    invTraceFailed: '{n} steps, {f} failed',
    invStepArgs: 'Call arguments',
    invDegradedBody:
      'The model returned something unparseable, so a safe placeholder is shown below. Try again shortly, or with a different alert.',
    invDegradedNoLlm:
      'No model is configured, so there is no root-cause inference: below is the evidence from live metrics and runbooks. Configure a model under AI settings to get an AI analysis.',
    invAnalysing: 'Analysing the alert and pulling context (this can take 30–60 seconds)…',
  },
} satisfies Bundle<DialogsKey>
