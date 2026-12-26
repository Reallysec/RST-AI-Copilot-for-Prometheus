// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
/*
 * Browser storage split by user.
 *
 * History, saved queries and UI preferences are cached in localStorage and
 * mirrored to the signed-in account. Under one shared key the next person on the
 * same browser saw the previous person's cache and uploaded it to their own
 * account, so every personal key carries the owner's name. The owner follows the
 * backend's bucket (user_state.owner_for): the username, or `_shared` on a
 * deployment without sign-in.
 *
 * Until /api/me has answered, and on the login page, there is no owner: reads
 * return null and writes are dropped, never filed under somebody else.
 */

export const USER_SCOPE_EVENT = 'rst-user-scope-changed'
/** prefs 变了。放在这个不依赖任何模块的文件里：i18n 和 prefs 互相引用，加载时就要用到它。 */
export const PREFS_EVENT = 'rst-prefs-changed'

const SHARED = '_shared'
/** The owner last seen on this browser. Other tabs watch it, see `watchOtherTabs`. */
const ACTIVE_KEY = 'rst.activeUser'
/** Personal keys written before they carried an owner. */
const UNSCOPED = ['rst-query-history', 'rst.savedQueries', 'rst.uiPrefs']
const UNSCOPED_ONE_SHOT = ['rst-pending', 'rst-pending-question', 'rst-pending-index']

let owner: string | null = null

interface Identity {
  authenticated: boolean
  login_enabled: boolean
  sso_enabled: boolean
  user: { username: string } | null
}

export function ownerOf(me: Identity): string | null {
  if (me.user?.username) return me.user.username
  // Somebody has to sign in here and nobody has: not the shared bucket.
  return me.login_enabled || me.sso_enabled ? null : SHARED
}

/** The localStorage / sessionStorage key for this user, or null when no user is known. */
export function userKey(base: string): string | null {
  return owner === null ? null : `${base}:${owner}`
}

export function readUserItem(base: string): string | null {
  const key = userKey(base)
  if (!key) return null
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

/** Best effort: storage can be full or disabled. */
export function writeUserItem(base: string, value: string): void {
  const key = userKey(base)
  if (!key) return
  try {
    localStorage.setItem(key, value)
  } catch {
    /* quota / private mode */
  }
}

export function removeUserItem(base: string): void {
  const key = userKey(base)
  if (!key) return
  try {
    localStorage.removeItem(key)
  } catch {
    /* storage disabled */
  }
}

/*
 * The old keys do not say whose data they hold, so nobody who signs in gets to
 * see them. Without a database they may be the only copy, so they stay where they
 * are, unread, until `dropUnscopedKeys`. Without sign-in everybody shares one
 * bucket anyway, and they move to it.
 */
function moveUnscopedKeys(): void {
  try {
    for (const base of UNSCOPED) {
      const old = localStorage.getItem(base)
      if (old === null) continue
      if (readUserItem(base) === null) writeUserItem(base, old)
      if (readUserItem(base) === old) localStorage.removeItem(base) // not if the write failed
    }
  } catch {
    /* storage disabled */
  }
}

/** The server store has answered, so accounts have their own copy there: the old
 * keys can go. Does nothing on a deployment without sign-in. */
export function dropUnscopedKeys(): void {
  if (owner === null || owner === SHARED) return
  try {
    for (const base of UNSCOPED) localStorage.removeItem(base)
  } catch {
    /* storage disabled */
  }
}

/** Called with every /api/me answer (lib/auth). */
export function setUserScope(me: Identity): void {
  const next = ownerOf(me)
  if (next !== null) {
    const changed = next !== owner
    owner = next
    if (!changed) return
    if (next === SHARED && !me.user) moveUnscopedKeys()
    try {
      for (const base of UNSCOPED_ONE_SHOT) localStorage.removeItem(base)
      localStorage.setItem(ACTIVE_KEY, next)
    } catch {
      /* storage disabled */
    }
  } else {
    if (owner === null) return
    owner = null
  }
  try {
    window.dispatchEvent(new Event(USER_SCOPE_EVENT))
  } catch {
    /* no window (unit tests) */
  }
}

/*
 * Signing in as someone else in one tab replaces the session cookie for all of
 * them. A tab still showing the previous user would then save that user's
 * history under the new session, so it starts over.
 */
export function watchOtherTabs(): void {
  window.addEventListener('storage', (e) => {
    if (e.key === ACTIVE_KEY && e.newValue && owner !== null && e.newValue !== owner) window.location.reload()
  })
}
