// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useSyncExternalStore } from 'react'

import { getPrefs, savePref } from '@/lib/prefs'
import { PREFS_EVENT, USER_SCOPE_EVENT, userKey } from '@/lib/userScope'

/*
 * 界面语言。
 *
 * 为什么不上 i18n 库：这个产品的文案是中文优先写的，键值对加插值就够了，
 * react-i18next 那套（命名空间、懒加载、复数规则、后备链）解决的问题这里一个都没有，
 * 而它会把「这句话在哪」从一次跳转变成一次全局搜索。真需要复数或日期本地化时，
 * Intl 已经在浏览器里。
 *
 * 语言存在 **per-user prefs**（`lib/prefs`），不是 settings.yml：后者是全局的，一个
 * 管理员切成英文会把所有人的界面一起切掉。prefs 本地即时生效、跨设备同步，和主题、
 * 默认索引是同一套机制。
 *
 * 文案按页/按块放在 `src/locales/<名字>.ts`，一个 Bundle 就是 { zh, en } 两张同构的
 * 表。分文件不是为了懒加载，是为了让两个人（或两个 agent）改不同的页时不会打架。
 *
 * 用法：
 *   const t = useT(alertsCopy)
 *   <h1>{t('title')}</h1>
 *   <p>{t('matched', { n: 12 })}</p>      // 文案里写 "命中 {n} 条"
 */

export type Lang = 'zh' | 'en'

/** 一块文案：两张同构的表。en 缺键时回落到 zh，界面上不会出现空白或裸键。 */
export interface Bundle<K extends string = string> {
  zh: Record<K, string>
  en: Partial<Record<K, string>>
}

const EVENT = 'rst-lang-changed'

function fromNavigator(): Lang {
  try {
    return navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en'
  } catch {
    return 'zh'
  }
}

/* 这台浏览器上次用的语言，和主题一样跟着设备走：首帧和登录页都还不知道是谁，
   读不了个人偏好。老版本没有这个键，取一次它那份不分用户的偏好里的语言。 */
const DEVICE_KEY = 'rst.lang'

function read(): Lang {
  try {
    const saved = localStorage.getItem(DEVICE_KEY)
      ?? (JSON.parse(localStorage.getItem('rst.uiPrefs') ?? '{}') as { lang?: string }).lang
    if (saved === 'zh' || saved === 'en') {
      rememberOnDevice(saved)
      return saved
    }
  } catch {
    /* 存储不可用或内容坏了 */
  }
  return fromNavigator()
}

function rememberOnDevice(lang: Lang): void {
  try {
    localStorage.setItem(DEVICE_KEY, lang)
  } catch {
    /* 存储不可用 */
  }
}

// 同步快照：首帧就要拿到语言，不能等一次 effect 翻转，否则整屏文字会闪一下。
let current: Lang = read()

// 模型输出语言跟界面走：后端从这个 cookie 读（backend/output_lang.py）。用 cookie
// 而不是请求头，是因为它会跟着每个同源请求走，SSE 和裸 fetch 都不用各自记得带。
function writeLangCookie(lang: Lang): void {
  try {
    document.cookie = `rst_lang=${lang}; path=/; max-age=31536000; SameSite=Lax`
  } catch {
    /* 没有 document 的环境（node 环境的单测） */
  }
}
writeLangCookie(current)

// index.html 写死 zh-CN；不在这里按已存的语言改一次，选了英文的用户刷新后屏幕阅读器、
// 浏览器翻译和断字仍按中文处理，直到再切一次语言。
function applyDocumentLang(lang: Lang): void {
  try {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en'
  } catch {
    /* 没有 document 的环境（node 环境的单测） */
  }
}
applyDocumentLang(current)

export function getLang(): Lang {
  return current
}

/**
 * 格式化日期和数字用的 locale：跟界面语言走，不跟浏览器语言走。
 * 不传 locale 的 toLocaleString() 用的是浏览器语言，中文界面配英文浏览器时
 * 日期会变成 "12/4/2026, 1:05:00 AM"，反过来也一样。
 */
export function uiLocale(): string {
  return current === 'zh' ? 'zh-CN' : 'en-US'
}

/** 登录页上选的语言：那时还不知道是谁，登录之后再记到他的偏好里。 */
let chosenBeforeSignIn: Lang | null = null

export function setLang(next: Lang): void {
  if (next === current) return
  apply(next)
  if (userKey('')) savePref({ lang: next })
  else chosenBeforeSignIn = next
}

/** 换了用户，或服务端的偏好同步下来了：用这个人自己存的语言。 */
function adoptUserLang(): void {
  if (chosenBeforeSignIn && userKey('')) {
    const lang = chosenBeforeSignIn
    chosenBeforeSignIn = null
    savePref({ lang })
    return
  }
  const saved = getPrefs().lang
  if ((saved === 'zh' || saved === 'en') && saved !== current) apply(saved)
}

try {
  window.addEventListener(USER_SCOPE_EVENT, adoptUserLang)
  window.addEventListener(PREFS_EVENT, adoptUserLang)
} catch {
  /* 没有 window 的环境（node 环境的单测） */
}

function apply(next: Lang): void {
  current = next
  rememberOnDevice(next)
  writeLangCookie(next)
  applyDocumentLang(next)
  try {
    // 没有 window 的环境（node 环境的单测）里 `current` 已经改完了 —— 通知不出去
    // 不该让整个调用抛出来。
    window.dispatchEvent(new CustomEvent(EVENT))
  } catch {
    /* 服务端渲染或测试环境里没有 document / window */
  }
}

function subscribe(cb: () => void): () => void {
  window.addEventListener(EVENT, cb)
  return () => window.removeEventListener(EVENT, cb)
}

export function useLang(): Lang {
  return useSyncExternalStore(subscribe, getLang, getLang)
}

/** 把 "命中 {n} 条" 里的占位符换掉。没给的占位符原样留着，方便一眼看出漏了什么。 */
export function interpolate(s: string, vars?: Record<string, string | number>): string {
  if (!vars) return s
  return s.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m))
}

export type Translate<K extends string> = (
  key: K,
  vars?: Record<string, string | number>,
) => string

export function useT<K extends string>(bundle: Bundle<K>): Translate<K> {
  const lang = useLang()
  return useCallback(
    (key, vars) => interpolate(bundle[lang][key] ?? bundle.zh[key] ?? key, vars),
    [bundle, lang],
  )
}

/** 组件外（工具函数、事件处理里攒的字符串）用这个；它不订阅，读的是当下的语言。 */
export function translate<K extends string>(
  bundle: Bundle<K>,
  key: K,
  vars?: Record<string, string | number>,
): string {
  return interpolate(bundle[current][key] ?? bundle.zh[key] ?? key, vars)
}
