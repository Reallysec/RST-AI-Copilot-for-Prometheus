// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * `src/lib/*` 里那些会直接显示给人看的字符串：Prometheus / 网关报错的人话解释、
 * 断流兜底、admin token 的输入提示。
 *
 * 它们不属于任何一个页面 —— 同一句报错解释可能在多个页面冒出来。
 */
export type LibKey =
  // errorHelp：Prometheus / 网关报错的人话解释
  | 'errParsing'
  | 'errBadData'
  | 'errMatching'
  | 'errTooManySamples'
  | 'errReadOnly'
  | 'errRateLimited'
  | 'errTimeout'
  | 'errLicense'
  | 'errUnreachable'
  // 杂项：剪贴板、通用失败/保存提示
  | 'clipboardUnavailable'
  | 'loadFailed'
  | 'settingsSavedReloaded'
  // analysisFollowUp
  | 'afSubjectQuestion'
  // streamingClient
  | 'scBrokenGenerate'
  | 'scBrokenInvestigate'
  // api：admin token 提示
  | 'adminTokenPrompt'
  // auditFilters
  | 'afNeedOneBound'
  | 'afStartAfterEnd'

export const libCopy = {
  zh: {
    clipboardUnavailable: '当前环境不支持剪贴板（需要 HTTPS 或 localhost）。请改用导出。',
    loadFailed: '读取失败',
    settingsSavedReloaded: '已保存 · 模块已自动重载',
    errParsing: 'PromQL 语法有误（常见：括号或引号不配对、函数名拼错、range 向量用错位置）。可点「让 AI 带着报错重修」。',
    errBadData: '参数不合法（常见：时间范围或步长不对、标签匹配器写法错误）。检查后重试，或让 AI 带着报错重修。',
    errMatching: '向量匹配失败（多对多匹配或标签集重复）。用 on()/ignoring() 限定匹配标签，或用 group_left/group_right。',
    errTooManySamples: '查询要加载的样本过多或分辨率超限（单次最多 11000 个点）。缩小时间窗、加大步长或先聚合。',
    errReadOnly: '只读校验未通过。本产品只执行 PromQL 查询，不调用 Prometheus 的写入或管理接口。',
    errRateLimited: '触发模型服务的限流或配额上限。稍后重试，或在「AI 设置」检查模型服务。',
    errTimeout: '请求超时。可能是 Prometheus 负载高或查询太重，缩小时间窗或步长后重试。',
    errLicense: 'license / 授权问题。去「产品激活」页检查授权状态。',
    errUnreachable: '网关或后端不可达。确认服务在运行、网络可达后重试。',


    afSubjectQuestion: '最近 24 小时与 {value} 有关的告警和指标',

    scBrokenGenerate: '连接中断，未收到生成结果。请重试。',
    scBrokenInvestigate: '连接中断，未收到调查结果。请重试。',

    adminTokenPrompt:
      '管理操作需要 RST_ADMIN_TOKEN。\n\n请粘贴 token（部署机器的 .env 文件里 RST_ADMIN_TOKEN= 那一行）。\nToken 只留在这个标签页的内存里，本次会话内的 admin 操作会自动复用；刷新页面要重输一次。',

    afNeedOneBound: '自定义时间范围：请至少填写开始或结束时间。',
    afStartAfterEnd: '自定义时间范围：开始时间不能晚于结束时间。',
  },
  en: {
    clipboardUnavailable: 'The clipboard is unavailable here (needs HTTPS or localhost). Use export instead.',
    loadFailed: 'Could not load',
    settingsSavedReloaded: 'Saved · the module reloaded itself',
    errParsing:
      'The PromQL is malformed (usually unbalanced brackets or quotes, a misspelled function, or a range vector in the wrong place). Try "Let the AI fix it with the error".',
    errBadData:
      'Invalid parameter (usually a wrong time range or step, or a malformed label matcher). Check it and retry, or let the AI fix it with the error.',
    errMatching:
      'Vector matching failed (many-to-many or duplicate label sets). Restrict matching with on()/ignoring(), or use group_left/group_right.',
    errTooManySamples:
      'The query would load too many samples or exceeds the resolution limit (11,000 points). Narrow the window, raise the step, or aggregate first.',
    errReadOnly:
      'The read-only check failed. This product only runs PromQL queries and never calls Prometheus write or admin APIs.',
    errRateLimited: 'The model service hit a rate limit or quota. Retry shortly, or check the model service under AI settings.',
    errTimeout:
      'The request timed out. Prometheus may be loaded, or the query is heavy — narrow the window or step and retry.',
    errLicense: 'A license problem. Check the activation status on the License page.',
    errUnreachable: 'The gateway or backend is unreachable. Make sure it is running and retry.',


    afSubjectQuestion: 'Alerts and metrics involving {value} in the last 24 hours',

    scBrokenGenerate: 'The connection dropped before a result arrived. Try again.',
    scBrokenInvestigate: 'The connection dropped before the investigation finished. Try again.',

    adminTokenPrompt:
      'Administrative actions need RST_ADMIN_TOKEN.\n\nPaste the token (the RST_ADMIN_TOKEN= line in the .env on the deployment host).\nIt is held in this tab’s memory only and reused for the rest of the session; a page reload asks again.',

    afNeedOneBound: 'Custom range: fill in at least a start or an end.',
    afStartAfterEnd: 'Custom range: the start cannot be later than the end.',
  },
} satisfies Bundle<LibKey>
