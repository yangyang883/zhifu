export type AuthUser = {
  account: string
  name: string
  mode: 'account' | 'demo'
  loggedInAt: string
}

export const AUTH_STORAGE_KEY = 'pathpilot-auth-user'

export function loadAuthUser(): AuthUser | null {
  try {
    const raw = JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY) || 'null')
    if (
      raw &&
      typeof raw.account === 'string' &&
      raw.account.trim() &&
      typeof raw.name === 'string' &&
      raw.name.trim()
    ) {
      return {
        account: raw.account.trim(),
        name: raw.name.trim(),
        mode: raw.mode === 'demo' ? 'demo' : 'account',
        loggedInAt: typeof raw.loggedInAt === 'string' ? raw.loggedInAt : new Date().toISOString(),
      }
    }
  } catch {
    /* localStorage may be unavailable in restricted contexts */
  }
  return null
}

export function saveAuthUser(user: AuthUser): void {
  try {
    localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(user))
  } catch {
    /* optional persistence */
  }
}

export function clearAuthUser(): void {
  try {
    localStorage.removeItem(AUTH_STORAGE_KEY)
  } catch {
    /* optional persistence */
  }
}

export function createDemoAuthUser(): AuthUser {
  return {
    account: '2024080901',
    name: '体验同学',
    mode: 'demo',
    loggedInAt: new Date().toISOString(),
  }
}
