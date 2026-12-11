import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../api'
import { useSession } from './session'

export interface FeatureStatus {
  enabled: boolean
  state: 'done' | 'ready' | 'cooldown' | 'in_progress' | 'not_applicable' | 'unknown'
  evidence: string
  remaining: number | null
  cooldown_until: string | null
}

export interface RuntimeStatus {
  online: boolean
  stopped: boolean
  ws_url?: string
  group_id?: string | number
  self_qq?: string | number
  self_name?: string
  captcha_pending?: boolean
  captcha?: { started_at: string | null; expires_at: string | null; last_reason: string | null }
  secret_realm_active?: boolean
  herb_listing_active?: boolean
  runtime_switches: Record<string, boolean>
  feature_switches?: Record<string, boolean>
  daily_panel: {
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
  recent_events?: Array<{ id: number; kind: string; summary: string; created_at: string }>
  config_version?: number
  active_operation_ids?: string[]
}

export interface OperationRecord {
  operation_id: string
  task: string
  source: string
  submitted_by: string
  submitted_at: string
  status: string
  started_at: string | null
  finished_at: string | null
  result: { message?: string; reason?: string; completed?: boolean; status?: string } | null
  error: string | null
}

const taskNames: Record<string, string> = {
  checkin: '修仙签到', pill: '宗门丹药领取', sect: '宗门任务', bounty: '悬赏令',
  realm: '秘境与秘域', youlai: '游历感悟', farm: '灵田收取', beichuangong: '被传功提醒',
  'start-bot': '启动机器人', 'stop-bot': '停止机器人', daily: '每日流程',
  nightly: '晚间查漏', explore: '秘境与秘域', herb: '药材上架',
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
  const status = ref<RuntimeStatus | null>(null)
  const operations = ref<OperationRecord[]>([])
  const lastError = ref('')
  let controller: AbortController | undefined
  let timer: number | undefined
  let refreshPromise: Promise<void> | undefined

  async function refresh() {
    if (refreshPromise) return refreshPromise
    refreshPromise = (async () => {
      controller?.abort()
      controller = new AbortController()
      try {
        const signal = controller.signal
        const snapshot = await api<RuntimeStatus>('/api/status', 'GET', undefined, signal)
        if (signal.aborted) return
        status.value = snapshot
        lastError.value = ''
        if (session.user?.role === 'admin') {
          await refreshOperations(signal)
        }
      } catch (error) {
        if (!(error instanceof DOMException && error.name === 'AbortError')) {
          lastError.value = error instanceof Error ? error.message : '状态更新失败'
        }
      } finally {
        refreshPromise = undefined
      }
    })()
    return refreshPromise
  }

  async function refreshOperations(signal: AbortSignal) {
    try {
      const result = await api<{ items: OperationRecord[] }>('/api/operations', 'GET', undefined, signal)
      if (!signal.aborted) operations.value = result.items
    } catch {
      // Keep the last operation snapshot while the status endpoint is unavailable.
    }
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
        window.clearTimeout(timer)
        void refresh().then(() => active && !document.hidden && controller?.signal.aborted
          ? refresh() : undefined).finally(schedule)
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

  async function submit(action: string, feature = false) {
    const path = feature ? '/api/operations/feature/' + action : '/api/operations/' + action
    const result = await api<{ operation_id?: string; status?: string; result?: unknown; reason?: string }>(path, 'POST')
    await refresh()
    return result
  }

  async function waitFor(operationId: string, interval = 1000): Promise<OperationRecord> {
    for (let attempts = 0; attempts < 900; attempts++) {
      const record = await api<OperationRecord>('/api/operations/' + operationId)
      if (['success', 'failed', 'cancelled'].includes(record.status)) {
        await refresh()
        return record
      }
      await new Promise(resolve => window.setTimeout(resolve, interval))
    }
    throw new Error('操作仍在运行，请在总览查看结果')
  }

  function labelFor(task: string) {
    return taskNames[task.replace('feature:', '')] ?? task
  }

  function reset() {
    controller?.abort()
    status.value = null
    operations.value = []
    lastError.value = ''
  }

  return { status, operations, lastError, refresh,
    startPolling, submit, waitFor, labelFor, reset }
})
