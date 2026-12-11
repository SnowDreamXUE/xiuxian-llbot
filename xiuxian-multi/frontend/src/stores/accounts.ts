import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api'

export interface BotAccount {
  id: number
  name: string
  owner_user_id: number
  login_qq: string
  enabled: boolean
  auto_start: boolean
  deleted_at: string | null
}

export const useAccounts = defineStore('accounts', () => {
  const items = ref<BotAccount[]>([])
  const activeId = ref<number | null>(null)
  const loaded = ref(false)
  let requestGeneration = 0
  const active = computed(() => items.value.find(item => item.id === activeId.value) ?? null)

  async function load() {
    const generation = ++requestGeneration
    const result = await api<BotAccount[]>('/api/accounts')
    if (generation !== requestGeneration) return items.value
    items.value = result
    loaded.value = true
    if (activeId.value !== null && !result.some(item => item.id === activeId.value)) {
      activeId.value = null
    }
    return result
  }

  function select(accountId: number | null) {
    activeId.value = accountId
  }

  function remove(accountId: number) {
    items.value = items.value.filter(account => account.id !== accountId)
    if (activeId.value === accountId) activeId.value = null
  }

  function reset() {
    requestGeneration += 1
    items.value = []
    activeId.value = null
    loaded.value = false
  }

  return { items, activeId, active, loaded, load, select, remove, reset }
})
