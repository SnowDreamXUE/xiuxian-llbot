import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api, ApiError } from '../api'

export interface Account {
  id: number
  username: string
  role: 'admin' | 'viewer'
  must_change_password: boolean
}

export const useSession = defineStore('session', () => {
  const user = ref<Account | null>(null)
  const loaded = ref(false)

  async function load() {
    try {
      user.value = await api<Account>('/api/auth/me')
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error
      user.value = null
    }
    loaded.value = true
  }

  async function login(username: string, password: string) {
    const result = await api<{ user: Account }>('/api/auth/login', 'POST', { username, password })
    user.value = result.user
    loaded.value = true
  }

  function clear() {
    user.value = null
    loaded.value = true
  }

  async function logout() {
    await api('/api/auth/logout', 'POST')
    clear()
  }

  return { user, loaded, load, login, clear, logout }
})
