import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api'
import { useAccounts } from './accounts'
import { useSession } from './session'

export interface FeatureStatus {
  enabled: boolean
  state: 'done' | 'ready' | 'cooldown' | 'in_progress' | 'not_applicable' | 'unknown'
  evidence: string
  remaining: number | null
  cooldown_until: string | null
}

export interface RuntimeStatus {
  account_id: number
  name: string
  state: string
  enabled: boolean
  online: boolean
  transport_connected?: boolean
  stopped?: boolean
  connection_error?: string | null
  ws_url?: string
  group_id?: string | number
  self_qq?: string | number
  self_name?: string
  captcha_pending?: boolean
  captcha_ai_enabled?: boolean
  captcha_provider_mode?: string
  captcha_provider_available?: boolean
  captcha?: { started_at: string | null; expires_at: string | null; last_reason: string | null }
  secret_realm_active?: boolean
  herb_listing_active?: boolean
  runtime_switches: Record<string, boolean>
  feature_switches?: Record<string, boolean>
  daily_panel?: {
    state: 'unavailable' | 'stale' | 'fresh'
    sampled_at?: string
    business_date?: string
    source?: string
    character_state?: string
    daily_complete?: boolean
    enabled_daily_complete?: boolean
    features?: Record<string, FeatureStatus>
    error?: string | null
  }
  recent_errors: Array<{ time: string; message: string }>
  log_storage?: { queued: number; dropped: number; failures: number }
}

export interface RuntimeEvent {
  id: number
  kind: string
  summary: string
  created_at: string
}

export interface OperationRecord {
  operation_id: string
  task: string
  status: string
  result: string | null
  error: string | null
}

const taskNames: Record<string, string> = {
  checkin: '修仙签到', pill: '宗门丹药领取', sect: '宗门任务', bounty: '悬赏令',
  realm: '秘境与秘域', youlai: '游历感悟', farm: '灵田收取', beichuangong: '被传功提醒',
  start: '启动机器人', stop: '停止机器人', reload: '重载配置', daily: '每日流程',
  nightly: '晚间查漏', explore: '秘境与秘域', herb: '药材上架',
  market_monitor: '坊市监控', dual_cultivation: '双修',
}

export function featureState(feature?: FeatureStatus) {
  if (!feature) return '待采集'
  if (feature.state === 'not_applicable') return '不适用'
  if (!feature.enabled) return '已关闭'
  return {
    done: '已完成', ready: '待执行', cooldown: '冷却中',
    in_progress: '进行中', unknown: '待识别',
  }[feature.state]
}

export const useRuntime = defineStore('runtime', () => {
  const session = useSession()
  const accounts = useAccounts()
  const status = ref<RuntimeStatus | null>(null)
  const events = ref<RuntimeEvent[]>([])
  const operations = ref<OperationRecord[]>([])
  const lastError = ref('')
  const currentAccountId = ref<number | null>(null)
  let controller: AbortController | undefined
  let accountRequests = new AbortController()
  let timer: number | undefined
  let refreshPromise: Promise<void> | undefined
  let generation = 0

  function setAccount(accountId: number | null) {
    if (currentAccountId.value === accountId) return
    currentAccountId.value = accountId
    generation += 1
    controller?.abort()
    accountRequests.abort()
    accountRequests = new AbortController()
    window.clearTimeout(timer)
    status.value = null
    events.value = []
    operations.value = []
    lastError.value = ''
    refreshPromise = undefined
  }

  async function refresh() {
    const accountId = currentAccountId.value
    if (accountId === null || refreshPromise) return refreshPromise
    const requestGeneration = generation
    controller?.abort()
    controller = new AbortController()
    const signal = controller.signal
    refreshPromise = (async () => {
      try {
        const [snapshot, recentEvents, recentOperations] = await Promise.all([
          api<RuntimeStatus>(`/api/accounts/${accountId}/status`, 'GET', undefined, signal),
          api<RuntimeEvent[]>(`/api/accounts/${accountId}/events?limit=20`, 'GET', undefined, signal),
          api<Array<{ operation_id: string; task: string; state: string; result: string | null }>>(
            `/api/accounts/${accountId}/operations?limit=50`, 'GET', undefined, signal),
        ])
        if (signal.aborted || requestGeneration !== generation) return
        status.value = snapshot
        events.value = recentEvents
        operations.value = recentOperations.map(item => ({
          ...item, status: item.state, error: item.state === 'failed' ? item.result : null,
        }))
        lastError.value = ''
      } catch (error) {
        if (!(error instanceof DOMException && error.name === 'AbortError')
            && requestGeneration === generation) {
          lastError.value = error instanceof Error ? error.message : '状态更新失败'
        }
      } finally {
        if (requestGeneration === generation) refreshPromise = undefined
      }
    })()
    return refreshPromise
  }

  function startPolling() {
    let active = true
    const schedule = () => {
      if (!active || document.hidden) return
      window.clearTimeout(timer)
      timer = window.setTimeout(async () => {
        await refresh()
        schedule()
      }, 6000)
    }
    const onVisibility = () => {
      if (document.hidden) {
        window.clearTimeout(timer)
        controller?.abort()
      } else {
        void refresh().finally(schedule)
      }
    }
    document.addEventListener('visibilitychange', onVisibility)
    if (!document.hidden) void refresh().finally(schedule)
    return () => {
      active = false
      window.clearTimeout(timer)
      controller?.abort()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }

  async function submit(action: string, feature = false, enabled?: boolean) {
    const accountId = currentAccountId.value
    const requestGeneration = generation
    if (accountId === null) throw new Error('请先选择挂机账号')
    const body: Record<string, unknown> = {
      action: feature ? 'feature' : action,
    }
    if (feature) body.feature = action
    if (enabled !== undefined) body.enabled = enabled
    const result = await api<{ operation_id?: string; state?: string; completed?: boolean;
      stopped?: boolean; message?: string; applied?: boolean; reason?: string }>(
      `/api/accounts/${accountId}/operations`, 'POST', body, accountRequests.signal)
    if (requestGeneration !== generation || accountId !== currentAccountId.value) {
      throw new DOMException('已切换档案', 'AbortError')
    }
    if (result.operation_id) {
      operations.value.unshift({
        operation_id: result.operation_id,
        task: feature ? `feature:${action}` : action,
        status: 'running', result: null, error: null,
      })
    }
    await refresh()
    if (requestGeneration !== generation) throw new DOMException('已切换档案', 'AbortError')
    return result
  }

  async function waitFor(operationId: string, interval = 1000): Promise<OperationRecord> {
    const accountId = currentAccountId.value
    const requestGeneration = generation
    if (accountId === null) throw new Error('请先选择挂机账号')
    for (let attempts = 0; attempts < 900; attempts++) {
      if (requestGeneration !== generation) throw new DOMException('已切换档案', 'AbortError')
      const result = await api<{ operation_id: string; state: string; result: string | null; task?: string }>(
        `/api/accounts/${accountId}/operations/${operationId}`,
        'GET', undefined, accountRequests.signal)
      if (requestGeneration !== generation || accountId !== currentAccountId.value) {
        throw new DOMException('已切换档案', 'AbortError')
      }
      const record = operations.value.find(item => item.operation_id === operationId)
      if (record) {
        if (result.task) record.task = result.task
        record.status = result.state
        record.result = result.result
        record.error = result.state === 'failed' ? result.result : null
      }
      if (result.state !== 'running') {
        await refresh()
        if (requestGeneration !== generation) throw new DOMException('已切换档案', 'AbortError')
        return record ?? {
          operation_id: operationId, task: result.task ?? 'operation', status: result.state,
          result: result.result,
          error: result.state === 'failed' ? result.result : null,
        }
      }
      await new Promise(resolve => window.setTimeout(resolve, interval))
    }
    throw new Error('操作仍在运行，请稍后刷新状态')
  }

  async function cancelOperation(operationId: string) {
    const accountId = currentAccountId.value
    if (accountId === null) throw new Error('请先选择挂机账号')
    const signal = accountRequests.signal
    const prefix = `/api/accounts/${accountId}/operations/${operationId}`
    await api(`${prefix}/cancel`, 'POST', undefined, signal)
    if (signal.aborted) throw signal.reason
    return waitFor(operationId)
  }

  function labelFor(task: string) {
    return taskNames[task.replace('feature:', '')] ?? task
  }

  function reset() {
    setAccount(null)
    accounts.reset()
  }

  return { status, events, operations, lastError, currentAccountId,
    setAccount, refresh, startPolling, submit, waitFor, cancelOperation, labelFor, reset }
})
