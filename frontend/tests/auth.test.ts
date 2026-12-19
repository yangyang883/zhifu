import { beforeEach, describe, expect, it } from 'vitest'
import { AUTH_STORAGE_KEY, clearAuthUser, createDemoAuthUser, loadAuthUser, saveAuthUser } from '../src/auth'

class MemoryStorage {
  private map = new Map<string, string>()
  getItem(key: string) { return this.map.get(key) ?? null }
  setItem(key: string, value: string) { this.map.set(key, value) }
  removeItem(key: string) { this.map.delete(key) }
  clear() { this.map.clear() }
}

describe('frontend auth session persistence', () => {
  beforeEach(() => {
    ;(globalThis as unknown as { localStorage: MemoryStorage }).localStorage = new MemoryStorage()
  })

  it('returns null when storage is empty or malformed', () => {
    expect(loadAuthUser()).toBeNull()
    localStorage.setItem(AUTH_STORAGE_KEY, '{broken')
    expect(loadAuthUser()).toBeNull()
    localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify({ account: '  ', name: '' }))
    expect(loadAuthUser()).toBeNull()
  })

  it('saves, loads and clears account and demo sessions', () => {
    const demo = createDemoAuthUser()
    saveAuthUser(demo)
    expect(loadAuthUser()).toMatchObject({ account: '2024080901', name: '体验同学', mode: 'demo' })
    clearAuthUser()
    expect(loadAuthUser()).toBeNull()

    saveAuthUser({ account: '20250101', name: '林同学', mode: 'account', loggedInAt: '2026-12-18T14:00:00Z' })
    expect(loadAuthUser()).toMatchObject({ account: '20250101', name: '林同学', mode: 'account' })
  })
})
