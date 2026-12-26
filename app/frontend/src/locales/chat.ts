// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 智能查询页（NL→PromQL）。样板见 `shell.ts` 开头。 */
export type ChatKey =
  | 'srTitle'
  | 'viewerName'
  | 'opener1'
  | 'opener1Opt1'
  | 'opener1Opt2'
  | 'opener1Opt3'
  | 'opener1Opt4'
  | 'opener2'
  | 'opener2Opt1'
  | 'opener2Opt2'
  | 'opener2Opt3'
  | 'opener2Opt4'
  | 'opener3'
  | 'opener3Opt1'
  | 'opener3Opt2'
  | 'opener3Opt3'
  | 'opener3Opt4'
  | 'opener4'
  | 'opener4Opt1'
  | 'opener4Opt2'
  | 'opener4Opt3'
  | 'opener4Opt4'
  | 'heading'
  | 'composerPlaceholder'
  | 'starterSamples'
  | 'emptyThreadTitle'
  | 'currentThread'
  | 'newThread'
  | 'turnCount'
  | 'interrupted'
  | 'stopped'
  | 'errNoQuery'
  | 'errGenerate'
  | 'errFeedback'
  | 'errNoReplayableQuery'
  | 'turnFailedReplay'
  | 'turnAbortedReplay'
  | 'turnPendingReplay'
  | 'threadLastFailed'
  | 'threadLastAborted'
  | 'threadLastPending'
  | 'errOpenThread'
  | 'activityGenerating'
  | 'activityExecuting'
  | 'stageUnderstand'
  | 'stageWrite'
  | 'stageRun'
  | 'stageRunPlain'
  | 'stageThinkingLabel'
  | 'stageThinkingShow'
  | 'stageThinkingHide'
  | 'stageProgressAria'
  | 'activityIdle'
  | 'phaseGenerating'
  | 'phaseExecuting'
  | 'phaseDone'
  | 'phaseError'
  | 'replay'
  | 'genCostTitle'
  | 'confidenceTitle'
  | 'confidence'
  | 'confLow'
  | 'confMedium'
  | 'confHigh'
  | 'heuristicBadge'
  | 'heuristicTitle'
  | 'unverifiedBadge'
  | 'repairedBadge'
  | 'runQuery'
  | 'gotIt'
  | 'seriesCount'
  | 'truncatedNote'
  | 'emptyResult'
  | 'emptyResultMissing'
  | 'viewChart'
  | 'viewTable'
  | 'chartTopNote'
  | 'colSeries'
  | 'colValue'
  | 'colLatest'
  | 'colMin'
  | 'colMax'
  | 'explainResults'
  | 'explainSeries'
  | 'kbCited'
  | 'showGeneratedQuery'
  | 'handEdited'
  | 'queryType'
  | 'typeInstant'
  | 'typeRange'
  | 'rangeStart'
  | 'rangeEnd'
  | 'rangeStep'
  | 'runEdited'
  | 'openInGrafana'
  | 'grafanaNotConfigured'
  | 'copyQuery'
  | 'copied'
  | 'retry'
  | 'feedbackUpDone'
  | 'feedbackDownDone'
  | 'feedbackUpTitle'
  | 'feedbackDownTitle'
  | 'negHeading'
  | 'negCommentPlaceholder'
  | 'negQueryPlaceholder'
  | 'submitFeedback'

export const chatCopy = {
  zh: {
    srTitle: '智能查询',
    viewerName: '我',
    opener1: '网络现在有没有异常？',
    opener1Opt1: '当前不可达的设备有哪些',
    opener1Opt2: '现在 down 掉的接口有哪些（管理 up 但运行 down）',
    opener1Opt3: 'SNMP 采集失败的设备有哪些',
    opener1Opt4: '过去 1 小时错包最多的 10 个接口',
    opener2: '链路是不是快跑满了？',
    opener2Opt1: '入向带宽利用率最高的 10 个接口',
    opener2Opt2: '核心交换机上行口最近 1 小时的入向带宽趋势',
    opener2Opt3: '出口路由器到运营商链路的出向流量',
    opener2Opt4: '利用率超过 80% 的接口有哪些',
    opener3: '设备撑得住吗？',
    opener3Opt1: '所有设备的 CPU 利用率，从高到低',
    opener3Opt2: '内存利用率最高的 5 台设备',
    opener3Opt3: '温度最高的 5 个传感器',
    opener3Opt4: '风扇或电源状态异常的设备',
    opener4: '防火墙还好吗？',
    opener4Opt1: '各防火墙当前会话数',
    opener4Opt2: '防火墙会话数最近 1 小时的趋势',
    opener4Opt3: '防火墙的 CPU 利用率',
    opener4Opt4: '防火墙 HA 状态',
    heading: '想看网络的什么，直接问',
    composerPlaceholder: '用一句话问，比如：core-01 最近 1 小时上行口入向带宽',

    starterSamples: '示例问题',
    emptyThreadTitle: '(空会话)',
    currentThread: '当前会话',
    newThread: '新会话',
    turnCount: '{n} 轮',

    interrupted: '已被新的提问打断',
    stopped: '已停止',
    errNoQuery: '没有生成可执行的查询，换个说法再试试。',
    errGenerate: '生成失败',
    errFeedback: '反馈提交失败',
    errNoReplayableQuery: '这一轮没有留下可重跑的查询。',
    turnFailedReplay: '这一轮生成失败：{msg}',
    turnAbortedReplay: '这一轮被中断了，没有生成查询。',
    turnPendingReplay: '这一轮没有完成（网关可能在生成时重启了）。',
    threadLastFailed: '上次失败',
    threadLastAborted: '已中断',
    threadLastPending: '生成中',
    errOpenThread: '打开会话失败',

    activityGenerating: '正在把这句话翻译成 PromQL…',
    activityExecuting: '正在 {scope} 上执行…',
    stageUnderstand: '理解问题',
    stageWrite: '生成 PromQL',
    stageRun: '在 {scope} 上执行',
    stageRunPlain: '执行查询',
    stageThinkingLabel: 'AI 在想',
    stageThinkingShow: '展开',
    stageThinkingHide: '收起',
    stageProgressAria: '生成进度',
    activityIdle: '等待提问',

    phaseGenerating: '生成中',
    phaseExecuting: '执行中',
    phaseDone: '回答',
    phaseError: '失败',
    replay: '历史回放',
    genCostTitle: '本次生成成本：耗时 / token',
    confidenceTitle: '可信度按执行前校验结果给出：没通过 Prometheus 校验或用到不存在的指标一律为低；高 可直接用，中 建议核对查询，低 多半要换个说法',
    confidence: '可信度 {level}',
    confLow: '低',
    confMedium: '中',
    confHigh: '高',
    heuristicBadge: '关键词生成',
    heuristicTitle: '没有配置模型，这条查询是按关键词从指标字典里挑的。在 AI 设置里配置模型可获得更准确的结果。',
    unverifiedBadge: '未校验',
    repairedBadge: '已自动修正',
    runQuery: '运行这条查询',
    gotIt: '知道了',

    seriesCount: '{n} 条序列',
    truncatedNote: '结果太多，只显示前 {n} 条序列',
    emptyResult: '查询执行成功，但没有匹配的数据。',
    emptyResultMissing: '查询执行成功，但没有匹配的数据。用到的指标当前在 Prometheus 里没有数据：{names}',
    viewChart: '图表',
    viewTable: '表格',
    chartTopNote: '图中只画了最新值最大的 {n} 条，全部见表格',
    colSeries: '序列',
    colValue: '值',
    colLatest: '最新',
    colMin: '最小',
    colMax: '最大',
    explainResults: '解读结果',
    explainSeries: '解读这条',
    kbCited: '参考了知识库：',

    showGeneratedQuery: '查看 / 修改 PromQL',
    handEdited: '已手改',
    queryType: '类型',
    typeInstant: '瞬时',
    typeRange: '区间',
    rangeStart: '开始',
    rangeEnd: '结束',
    rangeStep: '步长',
    runEdited: '执行 PromQL',
    openInGrafana: '在 Grafana 打开',
    grafanaNotConfigured: '未配置 Grafana 地址（设置页）',
    copyQuery: '复制',
    copied: '已复制',
    retry: '重试',

    feedbackUpDone: '已标记有用',
    feedbackDownDone: '已记录，会用来改进生成',
    feedbackUpTitle: '这条查询答对了',
    feedbackDownTitle: '这条查询不对',
    negHeading: '哪里不对？',
    negCommentPlaceholder: '写成事实最有用，比如：上行口的 ifAlias 都以 UP- 开头',
    negQueryPlaceholder: '（可选）正确的 PromQL',
    submitFeedback: '提交',
  },
  en: {
    srTitle: 'Ask',
    viewerName: 'Me',
    opener1: 'Is anything wrong with the network?',
    opener1Opt1: 'Which devices are unreachable right now',
    opener1Opt2: 'Which interfaces are down (admin up, oper down)',
    opener1Opt3: 'Which devices fail SNMP collection',
    opener1Opt4: 'Top 10 interfaces by input errors in the last hour',
    opener2: 'Are links filling up?',
    opener2Opt1: 'Top 10 interfaces by inbound utilization',
    opener2Opt2: 'Inbound bandwidth trend on core switch uplinks over the last hour',
    opener2Opt3: 'Outbound traffic on the border router ISP links',
    opener2Opt4: 'Which interfaces are above 80% utilization',
    opener3: 'Are devices coping?',
    opener3Opt1: 'CPU usage of all devices, highest first',
    opener3Opt2: 'Top 5 devices by memory usage',
    opener3Opt3: 'Top 5 hottest temperature sensors',
    opener3Opt4: 'Devices with a fan or power supply fault',
    opener4: 'How are the firewalls?',
    opener4Opt1: 'Current session count per firewall',
    opener4Opt2: 'Firewall session trend over the last hour',
    opener4Opt3: 'Firewall CPU usage',
    opener4Opt4: 'Firewall HA state',
    heading: 'Ask about your network',
    composerPlaceholder: 'Ask in one sentence, e.g. inbound bandwidth on core-01 uplinks over the last hour',

    starterSamples: 'Sample questions',
    emptyThreadTitle: '(empty conversation)',
    currentThread: 'Current conversation',
    newThread: 'New conversation',
    turnCount: '{n} turns',

    interrupted: 'Interrupted by a new question',
    stopped: 'Stopped',
    errNoQuery: 'No runnable query was produced. Try rephrasing.',
    errGenerate: 'Generation failed',
    errFeedback: 'Feedback failed to submit',
    errNoReplayableQuery: 'This turn left no query to re-run.',
    turnFailedReplay: 'This turn failed: {msg}',
    turnAbortedReplay: 'This turn was interrupted before a query was generated.',
    turnPendingReplay: 'This turn did not finish (the gateway may have restarted mid-generation).',
    threadLastFailed: 'Last failed',
    threadLastAborted: 'Interrupted',
    threadLastPending: 'Generating',
    errOpenThread: 'Could not open the conversation',

    activityGenerating: 'Translating the question into PromQL…',
    activityExecuting: 'Running on {scope}…',
    stageUnderstand: 'Understand the question',
    stageWrite: 'Write PromQL',
    stageRun: 'Run on {scope}',
    stageRunPlain: 'Run the query',
    stageThinkingLabel: 'AI is thinking',
    stageThinkingShow: 'Show',
    stageThinkingHide: 'Hide',
    stageProgressAria: 'Generation progress',
    activityIdle: 'Waiting for a question',

    phaseGenerating: 'Generating',
    phaseExecuting: 'Running',
    phaseDone: 'Answer',
    phaseError: 'Failed',
    replay: 'Replay',
    genCostTitle: 'Generation cost: time / tokens',
    confidenceTitle: 'Confidence follows pre-execution validation: anything Prometheus rejected or that uses a metric with no data is low. High: use it; medium: check the query; low: probably rephrase',
    confidence: 'Confidence {level}',
    confLow: 'low',
    confMedium: 'medium',
    confHigh: 'high',
    heuristicBadge: 'Keyword match',
    heuristicTitle: 'No model is configured, so this query was picked from the metric dictionary by keywords. Configure a model in AI settings for better results.',
    unverifiedBadge: 'Not validated',
    repairedBadge: 'Auto-repaired',
    runQuery: 'Run this query',
    gotIt: 'Got it',

    seriesCount: '{n} series',
    truncatedNote: 'Too many results; showing the first {n} series',
    emptyResult: 'The query ran but matched no data.',
    emptyResultMissing: 'The query ran but matched no data. These metrics have no data in Prometheus: {names}',
    viewChart: 'Chart',
    viewTable: 'Table',
    chartTopNote: 'The chart shows the {n} series with the largest latest value; the table has all of them',
    colSeries: 'Series',
    colValue: 'Value',
    colLatest: 'Latest',
    colMin: 'Min',
    colMax: 'Max',
    explainResults: 'Explain result',
    explainSeries: 'Explain',
    kbCited: 'Knowledge base used:',

    showGeneratedQuery: 'View / edit PromQL',
    handEdited: 'Edited',
    queryType: 'Type',
    typeInstant: 'Instant',
    typeRange: 'Range',
    rangeStart: 'Start',
    rangeEnd: 'End',
    rangeStep: 'Step',
    runEdited: 'Run PromQL',
    openInGrafana: 'Open in Grafana',
    grafanaNotConfigured: 'Grafana URL not configured (Settings)',
    copyQuery: 'Copy',
    copied: 'Copied',
    retry: 'Retry',

    feedbackUpDone: 'Marked helpful',
    feedbackDownDone: 'Recorded; it will be used to improve generation',
    feedbackUpTitle: 'This query is right',
    feedbackDownTitle: 'This query is wrong',
    negHeading: 'What is wrong?',
    negCommentPlaceholder: 'State it as a fact, e.g. our uplink ifAlias values start with UP-',
    negQueryPlaceholder: '(optional) the correct PromQL',
    submitFeedback: 'Submit',
  },
} satisfies Bundle<ChatKey>
