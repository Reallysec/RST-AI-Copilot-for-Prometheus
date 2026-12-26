// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 系统设置页。样板见 `shell.ts` 开头。 */
export type SettingsKey =
  | 'title'
  | 'secDatasources'
  | 'secDataAccess'
  | 'secVersion'
  | 'cardPromTitle'
  | 'cardAmTitle'
  | 'cardGrafanaTitle'
  | 'cardDataTitle'
  | 'fieldMasking'
  | 'maskCloud'
  | 'maskPrivate'
  | 'maskAirgapped'
  | 'mustTestFirst'
  | 'maskingBlocked'
  // 数据源连接表单
  | 'fieldUrl'
  | 'grafanaUrlDesc'
  | 'errConnect'
  | 'connOk'
  | 'connFail'
  | 'connTesting'
  | 'connUnverified'
  | 'noUrlYet'
  | 'testing'
  | 'testConnection'
  | 'fieldUser'
  | 'fieldPassword'
  | 'fieldAuth'
  | 'authNone'
  | 'authBasic'
  | 'authBearer'
  | 'fieldToken'
  | 'tokenDesc'
  | 'fieldVerifyTls'
  | 'verifyTlsDesc'
  | 'fieldDatasourceUid'
  | 'datasourceUidDesc'
  // 首次安装弹窗
  | 'setupOk'
  | 'setupTitle'
  | 'setupDesc'
  | 'setupLater'
  | 'setupSaving'
  | 'setupSave'
  // 审计卡
  | 'auditCardTitle'
  | 'auditEnable'
  | 'syslogDesc'
  | 'webhookDesc'
  | 'keepCurrent'
  | 'tlsVerify'
  | 'tlsVerifyDesc'
  | 'tlsDefault'
  | 'tlsOn'
  | 'tlsOff'
  // 在线更新
  | 'updateStaged'
  | 'updateCardTitle'
  | 'updateReady'
  | 'updateCurrentVersion'
  | 'updateProduct'
  | 'updateProductDesc'
  | 'updateSource'
  | 'updateFound'
  | 'updateStagedPending'
  | 'updateLatest'
  | 'updateUnchecked'
  | 'updateUncheckedShort'
  | 'updateCheckOff'
  | 'updateCheckOffShort'
  | 'updateDownloadTitle'
  | 'updateDownloading'
  | 'updateDownload'
  | 'updateCheckNow'
  | 'updateChecking'
  // 保存浮条
  | 'unsavedChanges'
  | 'discard'
  | 'saveAndApply'

export const settingsCopy = {
  zh: {
    title: '设置',
    secDatasources: '数据源连接',
    secDataAccess: '数据脱敏',
    secVersion: '版本与更新',
    cardPromTitle: 'Prometheus',
    cardAmTitle: 'Alertmanager',
    cardGrafanaTitle: 'Grafana',
    cardDataTitle: '数据脱敏',
    fieldMasking: '发给模型前的脱敏模式',
    /* 档位名括号里留英文 —— 这三个值要和后端设置里的值对得上，排障时截图给到的
       也是同一个词。英文那边不需要括号，档位名本来就是那个词。 */
    maskCloud: '云端（cloud）',
    maskPrivate: '私有（private）',
    maskAirgapped: '离网（airgapped）',
    mustTestFirst: '改了连接参数，请先点「测试连接」，通过后才能保存',
    maskingBlocked: '不支持「{mode}」，可用：{available}',

    fieldUrl: '地址',
    grafanaUrlDesc: '运维人员浏览器能打开的 Grafana 地址，用于从结果跳转到 Explore',
    errConnect: '连接失败',
    connOk: '已连接',
    connFail: '连不上',
    connTesting: '测试中',
    connUnverified: '未验证',
    noUrlYet: '尚未填写地址',
    testing: '测试中',
    testConnection: '测试连接',
    fieldUser: '用户名',
    fieldPassword: '密码',
    fieldAuth: '认证方式',
    authNone: '无',
    authBasic: '用户名 / 密码',
    authBearer: 'Bearer token',
    fieldToken: 'Token',
    tokenDesc: '换认证方式会清掉另一种的凭据。',
    fieldVerifyTls: '校验服务端证书',
    verifyTlsDesc: '自签证书可以关闭；生产环境建议保持开启',
    fieldDatasourceUid: '数据源 UID',
    datasourceUidDesc: 'Grafana 里 Prometheus 数据源的 UID，留空为 prometheus',

    setupOk: '已连接 · 正在加载数据',
    setupTitle: '连接到你的 Prometheus',
    setupDesc: '这是使用前唯一必需的一步。指标和告警都从你现有的 Prometheus 里读；Alertmanager 和 Grafana 可以稍后在设置里补。',
    setupLater: '稍后配置',
    setupSaving: '连接中',
    setupSave: '保存并连接',

    auditCardTitle: '审计 + 多通道转发',
    auditEnable: '启用审计',
    syslogDesc: '可选；RFC 5424',
    webhookDesc: '可选；POST JSON',
    keepCurrent: '留空保留现值',
    tlsVerify: 'TLS 校验',
    tlsVerifyDesc: '只影响 webhook sink',
    tlsDefault: '默认（校验）',
    tlsOn: '校验',
    tlsOff: '不校验',

    updateStaged: '镜像已下载并暂存',
    updateCardTitle: '在线更新',
    updateReady: '镜像已就绪（暂存版本 {version}）。请运维在宿主机安装目录执行 bash deploy/rst-update.sh 完成安装。',
    updateCurrentVersion: '当前版本',
    updateProduct: '产品',
    updateProductDesc: '许可、更新包和内容包都按这个产品标识校验',
    updateSource: '更新源',
    updateFound: '发现新版本 {version}',
    updateStagedPending: '已暂存 {version} · 待安装',
    updateLatest: '已是最新',
    updateUnchecked: '还没连上更新源（每天自动检查一次；离线环境用离线包升级）',
    updateUncheckedShort: '未检查',
    updateCheckOff: '更新检查已关闭（RST_UPDATE_CHECK=0），用离线包升级',
    updateCheckOffShort: '已关闭',
    updateDownloadTitle: '下载并暂存',
    updateDownloading: '下载并暂存中',
    updateDownload: '下载并暂存',
    updateCheckNow: '立即检查',
    updateChecking: '检查中…',

    unsavedChanges: '有未保存的更改',
    discard: '撤销',
    saveAndApply: '保存并应用',
  },
  en: {
    title: 'Settings',
    secDatasources: 'Data sources',
    secDataAccess: 'Data masking',
    secVersion: 'Version and updates',
    cardPromTitle: 'Prometheus',
    cardAmTitle: 'Alertmanager',
    cardGrafanaTitle: 'Grafana',
    cardDataTitle: 'Data masking',
    fieldMasking: 'Masking before data reaches the model',
    maskCloud: 'Cloud',
    maskPrivate: 'Private',
    maskAirgapped: 'Air-gapped',
    mustTestFirst: 'Connection settings changed — run "Test connection" and pass it before saving',
    maskingBlocked: '"{mode}" is not supported. Available: {available}',

    fieldUrl: 'Address',
    grafanaUrlDesc: 'The Grafana address operators can open in a browser, used for Explore links',
    errConnect: 'Connection failed',
    connOk: 'Connected',
    connFail: 'Unreachable',
    connTesting: 'Testing',
    connUnverified: 'Not verified',
    noUrlYet: 'No address yet',
    testing: 'Testing',
    testConnection: 'Test connection',
    fieldUser: 'Username',
    fieldPassword: 'Password',
    fieldAuth: 'Authentication',
    authNone: 'None',
    authBasic: 'Username / password',
    authBearer: 'Bearer token',
    fieldToken: 'Token',
    tokenDesc: 'Switching methods clears the other method\'s credentials.',
    fieldVerifyTls: 'Verify server certificate',
    verifyTlsDesc: 'Can be turned off for self-signed certificates; keep it on in production',
    fieldDatasourceUid: 'Data source UID',
    datasourceUidDesc: 'UID of the Prometheus data source in Grafana; blank means prometheus',

    setupOk: 'Connected · loading data',
    setupTitle: 'Connect to your Prometheus',
    setupDesc: 'This is the only required step. Metrics and alerts are read from your existing Prometheus; Alertmanager and Grafana can be added later in Settings.',
    setupLater: 'Later',
    setupSaving: 'Connecting',
    setupSave: 'Save and connect',

    auditCardTitle: 'Audit and forwarding',
    auditEnable: 'Enable auditing',
    syslogDesc: 'Optional; RFC 5424',
    webhookDesc: 'Optional; POSTs JSON',
    keepCurrent: 'Leave empty to keep the current value',
    tlsVerify: 'TLS verification',
    tlsVerifyDesc: 'Applies to the webhook sink only',
    tlsDefault: 'Default (verify)',
    tlsOn: 'Verify',
    tlsOff: "Don't verify",

    updateStaged: 'Image downloaded and staged',
    updateCardTitle: 'Online update',
    updateReady:
      'The image is ready (staged version {version}). Ops runs bash deploy/rst-update.sh in the install directory on the host to install it.',
    updateCurrentVersion: 'Current version',
    updateProduct: 'Product',
    updateProductDesc: 'Licenses, update bundles and content packs are checked against this product ID',
    updateSource: 'Update source',
    updateFound: 'Version {version} available',
    updateStagedPending: '{version} staged · not installed',
    updateLatest: 'Up to date',
    updateUnchecked: 'Not connected to the update source yet (checked daily; offline hosts upgrade with the bundle)',
    updateUncheckedShort: 'Not checked',
    updateCheckOff: 'Update checks are off (RST_UPDATE_CHECK=0); upgrade with the offline bundle',
    updateCheckOffShort: 'Off',
    updateDownloadTitle: 'Download and stage',
    updateDownloading: 'Downloading',
    updateDownload: 'Download and stage',
    updateCheckNow: 'Check now',
    updateChecking: 'Checking…',

    unsavedChanges: 'Unsaved changes',
    discard: 'Discard',
    saveAndApply: 'Save and apply',
  },
} satisfies Bundle<SettingsKey>
