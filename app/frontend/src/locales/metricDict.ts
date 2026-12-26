// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 指标字典页。样板见 `shell.ts` 开头。 */
export type MetricDictKey =
  | 'title'
  | 'liveHint'
  | 'searchPlaceholder'
  | 'allVendors'
  | 'allSources'
  | 'filterSource'
  | 'onlyWithData'
  | 'refreshLive'
  | 'count'
  | 'liveUnreachable'
  | 'colMetric'
  | 'colType'
  | 'colVendors'
  | 'colLive'
  | 'liveSeries'
  | 'liveNone'
  | 'liveUnknown'
  | 'placeholder'
  | 'placeholderTitle'
  | 'labels'
  | 'enumValues'
  | 'examples'
  | 'notes'
  | 'askThis'
  | 'recordingRules'
  | 'errLoad'
  | 'empty'
  | 'tier'

export const metricDictCopy = {
  zh: {
    title: '指标字典',
    liveHint: '直接查 Prometheus 得到的实测结果。',
    searchPlaceholder: '搜指标名、说明、标签…',
    allVendors: '全部厂商',
    allSources: '全部 MIB / 来源',
    filterSource: 'MIB / 来源',
    onlyWithData: '只看有数据的',
    refreshLive: '重新检测数据',
    count: '{n} 个指标',
    liveUnreachable: '连不上 Prometheus，无法检测当前是否有数据。',
    colMetric: '指标',
    colType: '类型 / 单位',
    colVendors: '厂商',
    colLive: '当前数据',
    liveSeries: '{n} 条序列',
    liveNone: '无数据',
    liveUnknown: '未知',
    placeholder: '占位',
    placeholderTitle: '对象名是占位，拿到厂商 MIB 或真机 snmpwalk 后会替换',
    labels: '关键标签',
    enumValues: '取值含义',
    examples: '常用写法',
    notes: '注意',
    askThis: '去问',
    recordingRules: '记录规则',
    errLoad: '指标字典加载失败',
    empty: '没有匹配的指标',
    tier: '档位 {n}',
  },
  en: {
    title: 'Metric dictionary',
    liveHint: 'Measured directly against Prometheus.',
    searchPlaceholder: 'Search metric names, descriptions, labels…',
    allVendors: 'All vendors',
    allSources: 'All MIBs / sources',
    filterSource: 'MIB / source',
    onlyWithData: 'With data only',
    refreshLive: 'Re-check data',
    count: '{n} metrics',
    liveUnreachable: 'Prometheus is unreachable, so live data cannot be checked.',
    colMetric: 'Metric',
    colType: 'Type / unit',
    colVendors: 'Vendors',
    colLive: 'Live data',
    liveSeries: '{n} series',
    liveNone: 'No data',
    liveUnknown: 'Unknown',
    placeholder: 'Placeholder',
    placeholderTitle: 'The object name is a placeholder until the vendor MIB or a real snmpwalk is available',
    labels: 'Key labels',
    enumValues: 'Values',
    examples: 'Common queries',
    notes: 'Notes',
    askThis: 'Ask',
    recordingRules: 'Recording rules',
    errLoad: 'Could not load the metric dictionary',
    empty: 'No matching metrics',
    tier: 'Tier {n}',
  },
} satisfies Bundle<MetricDictKey>
