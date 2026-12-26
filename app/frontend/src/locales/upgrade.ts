// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/*
 * 企业版功能的升级弹窗与预览横幅。
 *
 * 不标价 —— 价格随地区、渠道变，界面上写死一个数迟早和官网对不上。这里只说清
 * 「这是企业版的功能、能做什么、怎么解锁」，价格去官网看。
 *
 * 功能名按 feature id 取（fName_<id>），弹窗、横幅和版本对比共用；一句话说明
 * （fDesc_<id>）只有企业版功能有，弹窗用。
 */

export type UpgradeKey =
  | 'needEnt'
  | 'noteImport'
  | 'noteImportDesc'
  | 'noteTrial'
  | 'noteTrialDesc'
  | 'cancel'
  | 'importLicense'
  | 'compare'
  | 'aboutEnterprise'
  | 'previewTitle'
  | 'previewDesc'
  | 'fName_alert_triage'
  | 'fName_alert_investigation'
  | 'fName_alert_rule_copilot'
  | 'fName_platform_selfcheck'
  | 'fName_agentic_investigation'
  | 'fDesc_agentic_investigation'
  | 'fName_incident_report'
  | 'fDesc_incident_report'
  | 'fName_scheduled_reports'
  | 'fDesc_scheduled_reports'
  | 'fName_capacity_forecast'
  | 'fDesc_capacity_forecast'
  | 'fName_alert_noise_reduction'
  | 'fName_reports'
  | 'fName_sso_oidc'
  | 'fDesc_sso_oidc'
  | 'fName_audit_forwarding'
  | 'fDesc_audit_forwarding'
  | 'fName_llm_failover'
  | 'fDesc_llm_failover'
  | 'fName_offline_issuance'
  | 'fDesc_offline_issuance'

export const upgradeCopy: Bundle<UpgradeKey> = {
  zh: {
    needEnt: '{feature}需要企业版',
    noteImport: '导入许可即解锁',
    noteImportDesc: '在当前安装上原地生效，不用重装，数据保留。',
    noteTrial: '到官网申请试用',
    noteTrialDesc: '14 天企业版全功能，一台主机。',
    cancel: '取消',
    importLicense: '导入许可',
    compare: '查看版本对比',
    aboutEnterprise: '了解企业版',
    previewTitle: '{feature}属于企业版，当前为预览',
    previewDesc: '页面可以浏览，运行需要企业版许可。导入许可后在当前安装上原地生效，数据保留。',
    fName_alert_triage: '批量分诊',
    fName_alert_investigation: '基础告警调查',
    fName_alert_rule_copilot: 'AI 生成告警规则',
    fName_platform_selfcheck: '监控平台自检',
    fName_alert_noise_reduction: '告警降噪',
    fName_agentic_investigation: '自主调查',
    fDesc_agentic_investigation: 'AI 自己决定查哪些指标，多轮查询取证，直到得出结论。',
    fName_incident_report: '事件报告',
    fDesc_incident_report: '把调查结论和证据整理成一份可交付的事件报告，可下载或发到飞书。',
    fName_scheduled_reports: '定时报表',
    fDesc_scheduled_reports: '按日、周、月自动生成运营报表，归档并推送到邮件和群聊。',
    fName_capacity_forecast: '容量预测',
    fDesc_capacity_forecast: '按历史趋势预测链路带宽、防火墙会话数和设备资源什么时候到阈值。',
    fName_reports: '运营报表',
    fName_sso_oidc: '单点登录',
    fDesc_sso_oidc: '接入企业 OIDC 身份源，账号与角色跟随目录统一管理。',
    fName_audit_forwarding: '审计转发',
    fDesc_audit_forwarding: '把登录、查询、模型调用等审计事件实时转发到外部日志平台（syslog / webhook）。',
    fName_llm_failover: '多模型故障切换',
    fDesc_llm_failover: '主模型服务出错或超时时自动切到备用模型，按顺序逐个尝试。',
    fName_offline_issuance: '离线激活',
    fDesc_offline_issuance: '完全不出网的环境里用离线许可文件激活。',
  },
  en: {
    needEnt: '{feature} requires Enterprise',
    noteImport: 'Unlock by importing a license',
    noteImportDesc: 'Takes effect on this install. No reinstall; your data stays.',
    noteTrial: 'Apply for a trial on reallysec.com',
    noteTrialDesc: '14 days of every Enterprise feature on one host.',
    cancel: 'Cancel',
    importLicense: 'Import license',
    compare: 'Compare editions',
    aboutEnterprise: 'About Enterprise',
    previewTitle: '{feature} is part of Enterprise. You are viewing a preview',
    previewDesc: 'You can look around this page; running it needs an Enterprise license. A license takes effect on this installation in place, and your data stays.',
    fName_alert_triage: 'Batch triage',
    fName_alert_investigation: 'Basic alert investigation',
    fName_alert_rule_copilot: 'AI alert rule generation',
    fName_platform_selfcheck: 'Monitoring self-check',
    fName_alert_noise_reduction: 'Alert noise reduction',
    fName_agentic_investigation: 'Autonomous investigation',
    fDesc_agentic_investigation: 'The AI decides which metrics to query and gathers evidence over several rounds until it reaches a conclusion.',
    fName_incident_report: 'Incident report',
    fDesc_incident_report: 'Turn the conclusion and its evidence into a report you can hand over, as a download or in Feishu.',
    fName_scheduled_reports: 'Scheduled reports',
    fDesc_scheduled_reports: 'Generate daily, weekly and monthly operations reports automatically, archive them and send them to email and chat.',
    fName_capacity_forecast: 'Capacity forecast',
    fDesc_capacity_forecast: 'Projects from the trend when link bandwidth, firewall sessions and device resources will reach their thresholds.',
    fName_reports: 'Operations reports',
    fName_sso_oidc: 'Single sign-on',
    fDesc_sso_oidc: 'Sign in through your OIDC identity provider, with accounts and roles managed in the directory.',
    fName_audit_forwarding: 'Audit forwarding',
    fDesc_audit_forwarding: 'Stream login, query and model-call audit events to an external log platform (syslog / webhook).',
    fName_llm_failover: 'Model failover',
    fDesc_llm_failover: 'When the primary model service errors or times out, fall back to the next one in order.',
    fName_offline_issuance: 'Offline activation',
    fDesc_offline_issuance: 'Activate with an offline license file on hosts with no internet access.',
  },
}
