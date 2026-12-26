// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { Bundle } from '@/lib/i18n'

/** 产品激活页。样板见 `shell.ts` 开头。 */
export type LicenseKey =
  | 'title'
  | 'descUnactivated'
  | 'descNoEe'
  | 'stUnactivated'
  | 'stValid'
  | 'stExpiring'
  | 'stGrace'
  | 'stExpired'
  | 'stRevoked'
  | 'stInvalid'
  | 'stHeartbeatLost'
  | 'stUnknown'
  | 'errStatus'
  | 'errNeedAdmin'
  | 'errPasteKey'
  | 'errFileTooLarge'
  | 'errNoToken'
  | 'errReadFile'
  | 'modeOnline'
  | 'trialTitle'
  | 'trialBadge'
  | 'trialApply'
  | 'modeOffline'
  | 'modeOfflineBadge'
  | 'modeOfflineNote'
  | 'secSwap'
  | 'deactivateHint'
  | 'confirmDeactivate'
  | 'deactivate'
  | 'secStatus'
  | 'secReactivate'
  | 'secActivate'
  | 'secBinding'
  | 'noticeHeartbeatTitle'
  | 'noticeHeartbeatDesc'
  | 'noticeExpiredTitle'
  | 'noticeExpiredDesc'
  | 'noticeRevokedTitle'
  | 'noticeRevokedDesc'
  | 'noticeInvalidTitle'
  | 'noticeInvalidDesc'
  | 'fieldLicenseId'
  | 'fieldType'
  | 'fieldExpiry'
  | 'fieldLastHeartbeat'
  | 'fieldFeatures'
  | 'secOverview'
  | 'detailTitle'
  | 'kpiNoType'
  | 'kpiExpiry'
  | 'kpiNoExpiry'
  | 'expiredDays'
  | 'daysLeft'
  | 'renewSoon'
  | 'featureAllBadge'
  | 'featureWildcardTitle'
  | 'factDaysLeft'
  | 'edition_community'
  | 'edition_trial'
  | 'edition_enterprise'
  | 'secEditions'
  | 'cmpTitle'
  | 'cmpDesc'
  | 'cmpFeature'
  | 'cmpCurrent'
  | 'cmpTrialing'
  | 'cmpIncluded'
  | 'cmpNotIncluded'
  | 'cmpBase'
  | 'cmpUsers'
  | 'cmpNodes'
  | 'cmpModelCalls'
  | 'cmpUnlimited'
  | 'cardPasteTitle'
  | 'cardUploadTitle'
  | 'uploadFile'
  | 'keyPlaceholder'
  | 'termsAgree'
  | 'termsLink'
  | 'termsTitle'
  | 'termsClose'
  | 'activate'
  | 'activating'
  | 'fingerprintTitle'
  | 'copyFingerprint'
  | 'okCopiedFingerprint'
  | 'errCopyFingerprint'

export const licenseCopy = {
  zh: {
    title: '产品激活',
    descUnactivated: '当前状态：{status}，即免费的开源版。试用为 14 天企业版全功能：把收到的 license key 粘贴到下面；离线环境用「离线激活」。',
    descNoEe: '当前是开源版。这份构建不含企业版功能；要使用企业版，请安装官方安装包，再在这里激活。',

    stUnactivated: '未激活',
    stValid: '有效',
    stExpiring: '即将到期',
    stGrace: '宽限期内',
    stExpired: '已过期',
    stRevoked: '已吊销',
    stInvalid: '无效',
    stHeartbeatLost: '心跳丢失',
    stUnknown: '状态未知',

    errStatus: '无法获取 license 状态：{detail}',
    errNeedAdmin: '需要管理员权限',
    errPasteKey: '请粘贴 license key',
    errFileTooLarge: '文件过大，请确认选择的是 license token 文件（.lic / .txt / .json）。',
    errNoToken: '未在文件中找到 license token，请检查文件，或直接粘贴密钥。',
    errReadFile: '读取文件失败，请重试或直接粘贴。',

    modeOnline: '在线激活',
    trialTitle: '申请 14 天试用',
    trialBadge: '免费',
    trialApply: '到官网申请试用',
    modeOffline: '离线激活',
    modeOfflineBadge: '企业版',
    modeOfflineNote: '离线激活用的是企业版许可签发的离线令牌，适合不能连外网的环境。',
    secSwap: '更换或续期',
    deactivateHint: '撤销后回到未激活状态，可以重新激活。',
    confirmDeactivate: '确认撤销',
    deactivate: '撤销当前 license',
    secStatus: '许可证状态',
    secReactivate: '重新激活',
    secActivate: '激活',
    secBinding: '主机绑定',

    noticeHeartbeatTitle: '许可证心跳丢失',
    noticeHeartbeatDesc:
      '本机与许可服务器失联已超过离线宽限期，产品已按免费的开源版继续运行，企业版功能暂停。请检查本机到许可服务器的网络，恢复联系后自动还原。',
    noticeExpiredTitle: '许可证已过期',
    noticeExpiredDesc: '当前许可证已超过有效期，产品已按免费的开源版继续运行，企业版功能暂停。请联系销售续期后，粘贴新的 license key 重新激活。',
    noticeRevokedTitle: '许可证已被吊销',
    noticeRevokedDesc: '该许可证已被签发方吊销，产品已按免费的开源版继续运行，企业版功能暂停。请联系销售获取新的 license key 后重新激活。',
    noticeInvalidTitle: '许可证无效',
    noticeInvalidDesc:
      '许可证校验未通过（签名、所属产品或主机绑定不匹配），产品已按免费的开源版继续运行，企业版功能暂停。请确认粘贴的是与本机绑定的正确 license key 后重新激活。',

    fieldLicenseId: '许可证 ID',
    fieldType: '类型',
    fieldExpiry: '到期',
    fieldLastHeartbeat: '最后一次心跳',
    fieldFeatures: '功能',

    secOverview: '许可证概览',
    detailTitle: '许可证详情',
    kpiNoType: '未标注类型',
    kpiExpiry: '到期',
    kpiNoExpiry: '没有到期日',
    expiredDays: '已过期 {n} 天',
    daysLeft: '还剩 {n} 天',
    renewSoon: '该续期了',
    featureAllBadge: '全部功能',
    featureWildcardTitle: '通配符：解锁全部功能（企业版）',
    factDaysLeft: '剩余',
    edition_community: '开源版',
    edition_trial: '试用版',
    edition_enterprise: '企业版',
    secEditions: '版本对比',
    cmpTitle: '版本对比',
    cmpDesc: '同一个安装包，导入许可即原地解锁，不用重装。价格与购买见官网。',
    cmpFeature: '功能',
    cmpCurrent: '当前',
    cmpTrialing: '试用中',
    cmpIncluded: '包含',
    cmpNotIncluded: '不包含',
    cmpBase: '智能查询、实时告警、静默、网络运行态势、设备台账、知识库、覆盖基线等基础功能',
    cmpUsers: '用户数',
    cmpNodes: '更多节点（另购）',
    cmpModelCalls: '模型调用次数',
    cmpUnlimited: '不限',

    cardPasteTitle: '粘贴 license key',
    cardUploadTitle: '上传离线 license',
    uploadFile: '上传 license 文件',
    keyPlaceholder: 'ey…（粘贴销售提供的 license key）',
    termsAgree: '我已阅读并同意',
    termsLink: '企业版商业许可协议 v{version}（英文）',
    termsTitle: '企业版商业许可协议',
    termsClose: '关闭',
    activate: '激活',
    activating: '激活中…',

    fingerprintTitle: '主机指纹',
    copyFingerprint: '复制主机指纹',
    okCopiedFingerprint: '已复制主机指纹',
    errCopyFingerprint: '复制失败，请手动选中复制',
  },
  en: {
    title: 'License',
    descUnactivated: 'Current status: {status} — the free Open Source edition. A trial is 14 days of every Enterprise feature: paste the license key you receive below; air-gapped hosts use “Offline”.',
    descNoEe: 'You are on the Open Source edition. This build does not include the Enterprise features; to use them, install the official package and activate it here.',

    stUnactivated: 'Not activated',
    stValid: 'Valid',
    stExpiring: 'Expiring soon',
    stGrace: 'In grace period',
    stExpired: 'Expired',
    stRevoked: 'Revoked',
    stInvalid: 'Invalid',
    stHeartbeatLost: 'Heartbeat lost',
    stUnknown: 'Unknown',

    errStatus: 'Could not read the license status: {detail}',
    errNeedAdmin: 'Administrator permission required',
    errPasteKey: 'Paste a license key',
    errFileTooLarge: 'That file is too large — pick the license token file (.lic / .txt / .json).',
    errNoToken: 'No license token found in that file. Check the file, or paste the key directly.',
    errReadFile: 'Could not read the file. Try again, or paste the key directly.',

    modeOnline: 'Online',
    trialTitle: 'Request a 14-day trial',
    trialBadge: 'Free',
    trialApply: 'Apply for a trial on reallysec.com',
    modeOffline: 'Offline',
    modeOfflineBadge: 'Enterprise',
    modeOfflineNote: 'Offline activation takes an offline token issued for an Enterprise license, for hosts without internet access.',
    secSwap: 'Replace or renew',
    deactivateHint: 'Deactivating returns to the unactivated state; you can activate again.',
    confirmDeactivate: 'Confirm',
    deactivate: 'Deactivate this license',
    secStatus: 'License status',
    secReactivate: 'Activate again',
    secActivate: 'Activate',
    secBinding: 'Host binding',

    noticeHeartbeatTitle: 'License heartbeat lost',
    noticeHeartbeatDesc:
      'This host has been out of contact with the license server for longer than the offline grace period, so the product keeps running as the free Open Source edition and Enterprise features are paused. Check the network path to the license server; everything returns once contact resumes.',
    noticeExpiredTitle: 'License expired',
    noticeExpiredDesc:
      'This license is past its term. The product keeps running as the free Open Source edition and Enterprise features are paused. Renew it with sales, then paste the new license key to activate again.',
    noticeRevokedTitle: 'License revoked',
    noticeRevokedDesc:
      'The issuer revoked this license. The product keeps running as the free Open Source edition and Enterprise features are paused. Get a new license key from sales and activate again.',
    noticeInvalidTitle: 'License invalid',
    noticeInvalidDesc:
      'The license did not validate — its signature, product or host binding does not match. The product keeps running as the free Open Source edition and Enterprise features are paused. Make sure the key you pasted is the one bound to this host, then activate again.',

    fieldLicenseId: 'License ID',
    fieldType: 'Type',
    fieldExpiry: 'Expires',
    fieldLastHeartbeat: 'Last heartbeat',
    fieldFeatures: 'Features',

    secOverview: 'License overview',
    detailTitle: 'License details',
    kpiNoType: 'No type recorded',
    kpiExpiry: 'Expires',
    kpiNoExpiry: 'No expiry date',
    expiredDays: 'Expired {n} days ago',
    daysLeft: '{n} days left',
    renewSoon: 'Time to renew',
    featureAllBadge: 'All features',
    featureWildcardTitle: 'Wildcard: unlocks every feature (enterprise)',
    factDaysLeft: 'Remaining',
    edition_community: 'Open Source',
    edition_trial: 'Trial',
    edition_enterprise: 'Enterprise',
    secEditions: 'Editions',
    cmpTitle: 'Compare editions',
    cmpDesc: 'One install for every edition: importing a license unlocks it in place. Pricing and purchase are on the website.',
    cmpFeature: 'Feature',
    cmpCurrent: 'Current',
    cmpTrialing: 'On trial',
    cmpIncluded: 'Included',
    cmpNotIncluded: 'Not included',
    cmpBase: 'Smart query, live alerts, silences, network posture, device inventory, knowledge base, coverage baseline and every other core feature',
    cmpUsers: 'Users',
    cmpNodes: 'More nodes (sold separately)',
    cmpModelCalls: 'Model calls',
    cmpUnlimited: 'unlimited',

    cardPasteTitle: 'Paste a license key',
    cardUploadTitle: 'Upload an offline license',
    uploadFile: 'Upload a license file',
    keyPlaceholder: 'ey… (paste the license key sales gave you)',
    termsAgree: 'I have read and agree to the',
    termsLink: 'Commercial License Agreement v{version}',
    termsTitle: 'Commercial License Agreement',
    termsClose: 'Close',
    activate: 'Activate',
    activating: 'Activating…',

    fingerprintTitle: 'Host fingerprint',
    copyFingerprint: 'Copy the host fingerprint',
    okCopiedFingerprint: 'Host fingerprint copied',
    errCopyFingerprint: 'Could not copy — select it and copy by hand',
  },
} satisfies Bundle<LicenseKey>
