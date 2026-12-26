// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 网络专项四页：设备台账、运行态势、监控覆盖、容量预测（含抖动降噪）。 */
export type NetworkKey =
  // 通用
  | 'refresh'
  | 'loading'
  | 'loadFailed'
  | 'save'
  | 'cancel'
  | 'delete'
  | 'none'
  | 'colInstance'
  | 'colInterface'
  | 'colAlias'
  | 'colValue'
  | 'durOver'
  | 'durMin'
  | 'durHour'
  | 'durDay'
  | 'roleCore'
  | 'roleAggregation'
  | 'roleAccess'
  | 'roleBorder'
  | 'roleFirewall'
  | 'roleUnknown'
  // 台账
  | 'invDiscover'
  | 'invDiscovering'
  | 'invImport'
  | 'invExport'
  | 'invAdd'
  | 'invMoreActions'
  | 'invTabDevices'
  | 'invTabCapacity'
  | 'invSearch'
  | 'invCount'
  | 'invEmptyTitle'
  | 'invEmptyBody'
  | 'invColVendor'
  | 'invColModel'
  | 'invColRole'
  | 'invColSite'
  | 'invColOwner'
  | 'invColHa'
  | 'invColIfaces'
  | 'invColSource'
  | 'invColLastSeen'
  | 'invSourceDiscovered'
  | 'invSourceCsv'
  | 'invSourceManual'
  | 'invNotCollected'
  | 'invDiscoverDone'
  | 'invDiscoverByVendor'
  | 'invDiscoverMismatch'
  | 'invDiscoverNoOid'
  | 'invSchedEvery'
  | 'invSchedOff'
  | 'invSchedLast'
  | 'invSchedNever'
  | 'invSchedRunning'
  | 'invSchedOk'
  | 'invSchedFailed'
  | 'invSchedNext'
  | 'invTriggerScheduled'
  | 'invTriggerManual'
  | 'invImportDone'
  | 'invImportErrors'
  | 'invFieldInstance'
  | 'invFieldHostname'
  | 'invFieldMgmtIp'
  | 'invFieldVendor'
  | 'invFieldModel'
  | 'invFieldRole'
  | 'invFieldSite'
  | 'invFieldRack'
  | 'invFieldOwner'
  | 'invFieldHa'
  | 'invFieldHaHint'
  | 'invFieldMonitored'
  | 'invFieldSysOid'
  | 'invFieldSysDescr'
  | 'invPinnedHint'
  | 'invIfaces'
  | 'invIfPolicy'
  | 'invIfSpeed'
  | 'invIfStatus'
  | 'invPolicyDefault'
  | 'invPolicyCritical'
  | 'invPolicyIgnore'
  | 'invPolicyHint'
  | 'invStatusUp'
  | 'invStatusDown'
  | 'invStatusAdminDown'
  | 'invDeleteConfirm'
  | 'invAddTitle'
  | 'invCapModel'
  | 'invCapMax'
  | 'invCapPreset'
  | 'invCapCustom'
  | 'invCapHint'
  | 'invCapAdd'
  // 态势
  | 'posTitle'
  | 'posReach'
  | 'posReachDetail'
  | 'posSnmp'
  | 'posSnmpDetail'
  | 'posLinks'
  | 'posLinksDetail'
  | 'posAlerts'
  | 'posAlertsDetail'
  | 'posMtta'
  | 'posMttr'
  | 'posMttWindow'
  | 'posMttCounts'
  | 'posMttAll'
  | 'posMttSeverity'
  | 'posMttNone'
  | 'posUtilTop'
  | 'posErrorsTop'
  | 'posDiscardsTop'
  | 'posLinksDown'
  | 'posDevicesDown'
  | 'posAllUp'
  | 'posNoData'
  | 'posTopAlerts'
  // 覆盖
  | 'covTitle'
  | 'covRun'
  | 'covCheck_not_collected'
  | 'covCheck_not_in_inventory'
  | 'covCheck_snmp_failures'
  | 'covCheck_missing_description'
  | 'covCheck_key_interface_rules'
  | 'covCheck_rule_quality'
  | 'covHint_not_collected'
  | 'covHint_not_in_inventory'
  | 'covHint_snmp_failures'
  | 'covHint_missing_description'
  | 'covHint_key_interface_rules'
  | 'covHint_rule_quality'
  | 'covMonitoredYes'
  | 'covMonitoredNo'
  | 'covKind_down'
  | 'covKind_flaky'
  | 'covKind_slow'
  | 'covCategory_down'
  | 'covCategory_utilization'
  | 'covCategory_errors'
  | 'covRulesFound'
  | 'covNoRules'
  | 'covUncoveredN'
  | 'covProblem_no_for'
  | 'covProblem_no_runbook'
  | 'covProblem_bad_severity'
  | 'covProblem_high_cardinality_label'
  | 'covProblem_eval_error'
  | 'covMore'
  | 'covAllGood'
  | 'covVerdictOk'
  | 'covVerdictWarn'
  | 'covVerdictFail'
  | 'covVerdictUnknown'
  // 容量
  | 'capTitle'
  | 'capWindow'
  | 'capHorizon'
  | 'capHorizonDays'
  | 'capKind_link'
  | 'capKind_cpu'
  | 'capKind_memory'
  | 'capKind_temperature'
  | 'capKind_sessions'
  | 'capColTarget'
  | 'capColCurrent'
  | 'capColThreshold'
  | 'capColSlope'
  | 'capColEta'
  | 'capEmpty'
  | 'capNoCapacity'
  | 'capChartTitle'
  | 'capChartHint'
  | 'capSeriesActual'
  | 'capSeriesProjected'
  | 'capPerHour'
  // 降噪
  | 'noiseTitle'
  | 'noiseFlapping'
  | 'noiseFlapEmpty'
  | 'noiseChanges'
  | 'noisePeer'
  | 'noiseDuplicates'
  | 'noiseDupEmpty'
  | 'noiseDupSameDevice'
  | 'noiseDupManyDevices'
  | 'noiseInhibit'
  | 'noiseInhibitConfigured'
  | 'noiseInhibitSuppress'
  | 'noiseInhibit_unreachable_mutes_device'
  | 'noiseInhibit_snmp_failed_mutes_snmp_symptoms'
  | 'noiseInhibit_down_mutes_interface_symptoms'

export const networkCopy = {
  zh: {
    refresh: '刷新',
    loading: '加载中…',
    loadFailed: '加载失败',
    save: '保存',
    cancel: '取消',
    delete: '删除',
    none: '—',
    colInstance: '设备',
    colInterface: '接口',
    colAlias: '描述',
    colValue: '数值',
    durOver: '已超过',
    durMin: '{n} 分钟',
    durHour: '{n} 小时',
    durDay: '{n} 天',
    roleCore: '核心',
    roleAggregation: '汇聚',
    roleAccess: '接入',
    roleBorder: '边界',
    roleFirewall: '防火墙',
    roleUnknown: '未分类',

    invDiscover: '自动发现',
    invDiscovering: '发现中…',
    invImport: '导入 CSV',
    invExport: '导出 CSV',
    invAdd: '添加设备',
    invMoreActions: '更多操作',
    invTabDevices: '设备',
    invTabCapacity: '会话上限对照表',
    invSearch: '按设备名、型号、站点、负责人筛选',
    invCount: '{n} 台设备',
    invEmptyTitle: '台账是空的',
    invEmptyBody: '点「自动发现」从 Prometheus 的 SNMP 采集目标生成台账，或导入已有的 CSV。',
    invColVendor: '厂商',
    invColModel: '型号',
    invColRole: '角色',
    invColSite: '站点',
    invColOwner: '负责人',
    invColHa: 'HA',
    invColIfaces: '接口',
    invColSource: '来源',
    invColLastSeen: '最近采集',
    invSourceDiscovered: '自动发现',
    invSourceCsv: 'CSV',
    invSourceManual: '手工',
    invNotCollected: '未采集',
    invDiscoverDone: '发现 {n} 台设备（新增 {created}），{ifaces} 个接口。',
    invDiscoverByVendor: '按厂商：{list}',
    invDiscoverMismatch: '识别结果与采集标签不一致：{list}',
    invDiscoverNoOid: '未取到 sysObjectID，厂商未识别：{list}',
    invSchedEvery: '定时发现：每 {n} 分钟',
    invSchedOff: '定时发现已关闭（RST_DISCOVERY_INTERVAL_SECONDS=0）',
    invSchedLast: '上次运行 {at}（{trigger}）',
    invSchedNever: '尚未运行',
    invSchedRunning: '运行中',
    invSchedOk: '成功：{n} 台设备，新增 {created}',
    invSchedFailed: '失败：{error}',
    invSchedNext: '下次 {at}',
    invTriggerScheduled: '定时',
    invTriggerManual: '手动',
    invImportDone: '导入完成：新增 {created}，更新 {updated}。',
    invImportErrors: '跳过的行：{list}',
    invFieldInstance: '设备名（instance）',
    invFieldHostname: '系统名（sysName）',
    invFieldMgmtIp: '管理 IP',
    invFieldVendor: '厂商',
    invFieldModel: '型号',
    invFieldRole: '角色',
    invFieldSite: '站点 / 机房',
    invFieldRack: '机柜',
    invFieldOwner: '负责人',
    invFieldHa: '已配置 HA',
    invFieldHaHint: '只有配置了 HA 的设备才报 HA 单元异常。',
    invFieldMonitored: '台账标记为已纳管',
    invFieldSysOid: 'sysObjectID',
    invFieldSysDescr: 'sysDescr',
    invPinnedHint: '手工改过的字段，自动发现不会再覆盖。',
    invIfaces: '接口',
    invIfPolicy: '告警策略',
    invIfSpeed: '速率',
    invIfStatus: '状态',
    invPolicyDefault: '默认',
    invPolicyCritical: '关键',
    invPolicyIgnore: '忽略',
    invPolicyHint: '默认：只有写了描述的接口 down 才告警。关键：没有描述也告警。忽略：该接口的 down、抖动、带宽、错包、丢包告警都不报。',
    invStatusUp: 'up',
    invStatusDown: 'down',
    invStatusAdminDown: '管理 down',
    invDeleteConfirm: '从台账删除 {instance}？接口策略会一起删除。',
    invAddTitle: '添加设备',
    invCapModel: '型号',
    invCapMax: '会话上限',
    invCapPreset: '预置，请核对',
    invCapCustom: '已修改',
    invCapHint: '防火墙型号对应的会话上限，写入 rst_firewall_session_capacity。预置值来自厂商规格书，部署前请按实际授权核对；没有上限的设备不报「会话接近上限」。',
    invCapAdd: '保存型号上限',

    posTitle: '运行态势',
    posReach: '设备可达率',
    posReachDetail: 'ICMP · {up}/{total} 可达',
    posSnmp: 'SNMP 采集',
    posSnmpDetail: '{up}/{total} 正常',
    posLinks: '链路状态',
    posLinksDetail: '有描述且管理 up 的接口 · {down} 条 down',
    posAlerts: '当前告警',
    posAlertsDetail: '严重 {critical} · 警告 {warning}',
    posMtta: 'MTTA',
    posMttr: 'MTTR',
    posMttWindow: '近 {h} 小时',
    posMttCounts: '告警 {total} · 已确认 {acked} · 已恢复 {resolved}',
    posMttAll: '全部',
    posMttSeverity: '严重度',
    posMttNone: '窗口内没有告警记录',
    posUtilTop: '带宽利用率 TOP 10',
    posErrorsTop: '错包率 TOP 10',
    posDiscardsTop: '丢包率 TOP 10',
    posLinksDown: '中断的链路',
    posDevicesDown: '不可达 / 采集失败的设备',
    posAllUp: '全部正常',
    posNoData: '没有数据',
    posTopAlerts: '告警最多的规则',

    covTitle: '监控覆盖',
    covRun: '重新检查',
    covCheck_not_collected: '台账里有但没被采集',
    covCheck_not_in_inventory: '在采集但不在台账',
    covCheck_snmp_failures: 'SNMP 超时 / 失败',
    covCheck_missing_description: '接口缺描述',
    covCheck_key_interface_rules: '关键接口缺告警规则',
    covCheck_rule_quality: '告警规则质量',
    covHint_not_collected: '把设备加进 snmp_exporter 的抓取配置；台账标记为已纳管却没采集的最严重。',
    covHint_not_in_inventory: '到设备台账点「自动发现」补录。',
    covHint_snmp_failures: '先看 ICMP 是否通，再查 community / v3 凭据、ACL 和 snmp_exporter 超时。',
    covHint_missing_description: '没有描述的接口 down 时默认不告警。补上 ifAlias，或在台账里把它设为「关键」/「忽略」。',
    covHint_key_interface_rules: '对照 Prometheus 已加载的告警规则：有描述且管理 up 的接口和「关键」接口，都应有 down、利用率、错包三类规则。',
    covHint_rule_quality: '没有 for 的规则一抖就报；没有 runbook 值班不知道怎么处理；严重度只用 critical / warning；label 里放 $value 会每个值生成一条新告警。',
    covMonitoredYes: '台账：已纳管',
    covMonitoredNo: '台账：未纳管',
    covKind_down: '不通',
    covKind_flaky: '时通时断 {ratio}',
    covKind_slow: '采集 {seconds} 秒',
    covCategory_down: 'down',
    covCategory_utilization: '利用率',
    covCategory_errors: '错包',
    covRulesFound: '已有规则：{list}',
    covNoRules: '没有任何规则',
    covUncoveredN: '{n} 个关键接口未覆盖',
    covProblem_no_for: '无 for',
    covProblem_no_runbook: '无 runbook',
    covProblem_bad_severity: '严重度不是 critical/warning',
    covProblem_high_cardinality_label: 'label 含 $value（高基数）',
    covProblem_eval_error: '评估出错',
    covMore: '只显示前 {shown} 条，共 {n} 条',
    covAllGood: '没有问题',
    covVerdictOk: '正常',
    covVerdictWarn: '注意',
    covVerdictFail: '缺口',
    covVerdictUnknown: '查不了',

    capTitle: '容量预测',
    capWindow: '拟合窗口',
    capHorizon: '预测范围',
    capHorizonDays: '{n} 天内',
    capKind_link: '链路带宽',
    capKind_cpu: 'CPU',
    capKind_memory: '内存',
    capKind_temperature: '温度',
    capKind_sessions: '防火墙会话',
    capColTarget: '对象',
    capColCurrent: '当前',
    capColThreshold: '阈值',
    capColSlope: '增长',
    capColEta: '到阈值',
    capEmpty: '按当前趋势，预测范围内没有对象会到阈值。',
    capNoCapacity: '这些防火墙没有会话上限，不做会话预测：{list}。到设备台账的「会话上限对照表」补上型号上限。',
    capChartTitle: '趋势与预测',
    capChartHint: '点列表里的一行查看它的走势。',
    capSeriesActual: '实际',
    capSeriesProjected: '预测',
    capPerHour: '{v}/小时',

    noiseTitle: '抖动与降噪',
    noiseFlapping: '接口抖动',
    noiseFlapEmpty: '窗口内没有接口抖动。',
    noiseChanges: '{n} 次变化',
    noisePeer: '对端 {peer}',
    noiseDuplicates: '重复告警合并建议',
    noiseDupEmpty: '当前没有可合并的重复告警。',
    noiseDupSameDevice: '{alertname} 在 {instance} 上有 {n} 条，建议 group_by: [{by}]',
    noiseDupManyDevices: '{alertname} 同时出现在 {n} 台设备上，可能是同一个上游原因，建议 group_by: [{by}]',
    noiseInhibit: '抑制规则建议',
    noiseInhibitConfigured: '已配置',
    noiseInhibitSuppress: '当前可抑制 {n} 条',
    noiseInhibit_unreachable_mutes_device: '设备不可达时，抑制该设备上的其它告警',
    noiseInhibit_snmp_failed_mutes_snmp_symptoms: 'SNMP 采集失败时，抑制采集变慢',
    noiseInhibit_down_mutes_interface_symptoms: '接口 down 时，抑制同一接口的抖动、错包、丢包',
  },
  en: {
    refresh: 'Refresh',
    loading: 'Loading…',
    loadFailed: 'Failed to load',
    save: 'Save',
    cancel: 'Cancel',
    delete: 'Delete',
    none: '—',
    colInstance: 'Device',
    colInterface: 'Interface',
    colAlias: 'Description',
    colValue: 'Value',
    durOver: 'already over',
    durMin: '{n} min',
    durHour: '{n} h',
    durDay: '{n} d',
    roleCore: 'Core',
    roleAggregation: 'Aggregation',
    roleAccess: 'Access',
    roleBorder: 'Border',
    roleFirewall: 'Firewall',
    roleUnknown: 'Unclassified',

    invDiscover: 'Discover',
    invDiscovering: 'Discovering…',
    invImport: 'Import CSV',
    invExport: 'Export CSV',
    invAdd: 'Add device',
    invMoreActions: 'More actions',
    invTabDevices: 'Devices',
    invTabCapacity: 'Session capacity by model',
    invSearch: 'Filter by name, model, site, owner',
    invCount: '{n} devices',
    invEmptyTitle: 'The inventory is empty',
    invEmptyBody: 'Click Discover to build it from the SNMP targets in Prometheus, or import an existing CSV.',
    invColVendor: 'Vendor',
    invColModel: 'Model',
    invColRole: 'Role',
    invColSite: 'Site',
    invColOwner: 'Owner',
    invColHa: 'HA',
    invColIfaces: 'Interfaces',
    invColSource: 'Source',
    invColLastSeen: 'Last collected',
    invSourceDiscovered: 'Discovered',
    invSourceCsv: 'CSV',
    invSourceManual: 'Manual',
    invNotCollected: 'Not collected',
    invDiscoverDone: 'Found {n} devices ({created} new), {ifaces} interfaces.',
    invDiscoverByVendor: 'By vendor: {list}',
    invDiscoverMismatch: 'Recognised vendor differs from the scrape label: {list}',
    invDiscoverNoOid: 'No sysObjectID, vendor not recognised: {list}',
    invSchedEvery: 'Scheduled discovery: every {n} min',
    invSchedOff: 'Scheduled discovery is off (RST_DISCOVERY_INTERVAL_SECONDS=0)',
    invSchedLast: 'last run {at} ({trigger})',
    invSchedNever: 'not run yet',
    invSchedRunning: 'running',
    invSchedOk: 'succeeded: {n} devices, {created} new',
    invSchedFailed: 'failed: {error}',
    invSchedNext: 'next {at}',
    invTriggerScheduled: 'scheduled',
    invTriggerManual: 'manual',
    invImportDone: 'Imported: {created} new, {updated} updated.',
    invImportErrors: 'Skipped rows: {list}',
    invFieldInstance: 'Device name (instance)',
    invFieldHostname: 'System name (sysName)',
    invFieldMgmtIp: 'Management IP',
    invFieldVendor: 'Vendor',
    invFieldModel: 'Model',
    invFieldRole: 'Role',
    invFieldSite: 'Site / data centre',
    invFieldRack: 'Rack',
    invFieldOwner: 'Owner',
    invFieldHa: 'HA configured',
    invFieldHaHint: 'HA unit alerts are raised only for devices configured for HA.',
    invFieldMonitored: 'Marked as monitored in the inventory',
    invFieldSysOid: 'sysObjectID',
    invFieldSysDescr: 'sysDescr',
    invPinnedHint: 'Fields edited by hand are no longer overwritten by discovery.',
    invIfaces: 'Interfaces',
    invIfPolicy: 'Alert policy',
    invIfSpeed: 'Speed',
    invIfStatus: 'Status',
    invPolicyDefault: 'Default',
    invPolicyCritical: 'Critical',
    invPolicyIgnore: 'Ignore',
    invPolicyHint: 'Default: alert on down only when the interface has a description. Critical: alert even without one. Ignore: no down, flapping, bandwidth, error or discard alerts for this interface.',
    invStatusUp: 'up',
    invStatusDown: 'down',
    invStatusAdminDown: 'admin down',
    invDeleteConfirm: 'Remove {instance} from the inventory? Its interface policies go with it.',
    invAddTitle: 'Add device',
    invCapModel: 'Model',
    invCapMax: 'Max sessions',
    invCapPreset: 'Preset, please verify',
    invCapCustom: 'Edited',
    invCapHint: 'Session capacity per firewall model, exported as rst_firewall_session_capacity. Presets come from vendor datasheets — check them against your licence before relying on them. Devices without a capacity get no "sessions near limit" alert.',
    invCapAdd: 'Save model capacity',

    posTitle: 'Network posture',
    posReach: 'Reachability',
    posReachDetail: 'ICMP · {up}/{total} reachable',
    posSnmp: 'SNMP collection',
    posSnmpDetail: '{up}/{total} healthy',
    posLinks: 'Links',
    posLinksDetail: 'Described, admin-up interfaces · {down} down',
    posAlerts: 'Active alerts',
    posAlertsDetail: 'Critical {critical} · Warning {warning}',
    posMtta: 'MTTA',
    posMttr: 'MTTR',
    posMttWindow: 'Last {h} h',
    posMttCounts: '{total} alerts · {acked} acked · {resolved} resolved',
    posMttAll: 'All',
    posMttSeverity: 'Severity',
    posMttNone: 'No alerts in this window',
    posUtilTop: 'Top 10 bandwidth utilisation',
    posErrorsTop: 'Top 10 error rate',
    posDiscardsTop: 'Top 10 discard rate',
    posLinksDown: 'Links down',
    posDevicesDown: 'Unreachable / failing collection',
    posAllUp: 'All healthy',
    posNoData: 'No data',
    posTopAlerts: 'Busiest alert rules',

    covTitle: 'Monitoring coverage',
    covRun: 'Check again',
    covCheck_not_collected: 'In the inventory but not collected',
    covCheck_not_in_inventory: 'Collected but not in the inventory',
    covCheck_snmp_failures: 'SNMP timeouts / failures',
    covCheck_missing_description: 'Interfaces without a description',
    covCheck_key_interface_rules: 'Key interfaces without alert rules',
    covCheck_rule_quality: 'Alert rule quality',
    covHint_not_collected: 'Add the device to the snmp_exporter scrape config. Devices the inventory marks as monitored are the most serious.',
    covHint_not_in_inventory: 'Run Discover on the inventory page to add them.',
    covHint_snmp_failures: 'Check ICMP first, then community / v3 credentials, ACLs and the snmp_exporter timeout.',
    covHint_missing_description: 'Undescribed interfaces are not alerted on when down. Set ifAlias, or mark the interface Critical / Ignore in the inventory.',
    covHint_key_interface_rules: 'Against the alert rules Prometheus has loaded: described admin-up interfaces and Critical ones should be covered for down, utilisation and errors.',
    covHint_rule_quality: 'Rules without `for` fire on every blip; without a runbook on-call does not know what to do; severity is critical / warning only; $value in a label creates a new alert per value.',
    covMonitoredYes: 'Inventory: monitored',
    covMonitoredNo: 'Inventory: not monitored',
    covKind_down: 'down',
    covKind_flaky: 'intermittent {ratio}',
    covKind_slow: 'scrape {seconds} s',
    covCategory_down: 'down',
    covCategory_utilization: 'utilisation',
    covCategory_errors: 'errors',
    covRulesFound: 'Existing rules: {list}',
    covNoRules: 'No rules at all',
    covUncoveredN: '{n} key interfaces uncovered',
    covProblem_no_for: 'no for',
    covProblem_no_runbook: 'no runbook',
    covProblem_bad_severity: 'severity not critical/warning',
    covProblem_high_cardinality_label: '$value in a label (cardinality)',
    covProblem_eval_error: 'evaluation error',
    covMore: 'Showing the first {shown} of {n}',
    covAllGood: 'No problems',
    covVerdictOk: 'OK',
    covVerdictWarn: 'Watch',
    covVerdictFail: 'Gap',
    covVerdictUnknown: 'Unavailable',

    capTitle: 'Capacity forecast',
    capWindow: 'Fit window',
    capHorizon: 'Horizon',
    capHorizonDays: 'within {n} days',
    capKind_link: 'Link bandwidth',
    capKind_cpu: 'CPU',
    capKind_memory: 'Memory',
    capKind_temperature: 'Temperature',
    capKind_sessions: 'Firewall sessions',
    capColTarget: 'Target',
    capColCurrent: 'Now',
    capColThreshold: 'Threshold',
    capColSlope: 'Growth',
    capColEta: 'Time to threshold',
    capEmpty: 'On the current trend nothing reaches its threshold within the horizon.',
    capNoCapacity: 'No session capacity for these firewalls, so no session forecast: {list}. Add the model capacity on the inventory page.',
    capChartTitle: 'Trend and projection',
    capChartHint: 'Pick a row to see its trend.',
    capSeriesActual: 'Actual',
    capSeriesProjected: 'Projected',
    capPerHour: '{v}/hour',

    noiseTitle: 'Flapping and noise',
    noiseFlapping: 'Flapping interfaces',
    noiseFlapEmpty: 'No interface flapped in the window.',
    noiseChanges: '{n} changes',
    noisePeer: 'peer {peer}',
    noiseDuplicates: 'Duplicate alerts to merge',
    noiseDupEmpty: 'No duplicate alerts to merge right now.',
    noiseDupSameDevice: '{alertname} fires {n} times on {instance}; suggest group_by: [{by}]',
    noiseDupManyDevices: '{alertname} fires on {n} devices at once, likely one upstream cause; suggest group_by: [{by}]',
    noiseInhibit: 'Inhibition rules to add',
    noiseInhibitConfigured: 'Configured',
    noiseInhibitSuppress: 'Would suppress {n} now',
    noiseInhibit_unreachable_mutes_device: 'While a device is unreachable, mute its other alerts',
    noiseInhibit_snmp_failed_mutes_snmp_symptoms: 'While SNMP collection fails, mute "collection slow"',
    noiseInhibit_down_mutes_interface_symptoms: 'While an interface is down, mute its flapping, error and discard alerts',
  },
} satisfies Bundle<NetworkKey>
