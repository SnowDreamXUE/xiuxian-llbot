// Mock 模式的可变状态：dev server 启动时构建一次，重启即重置。
// 会话、配置版本、操作记录、审计与事件均在内存中流转，驱动前端轮询与状态变化。

import {
  DEFAULT_MAIN_VALUES, LIVE_EVENT_POOL,
} from './data'

export interface OperationRecord {
  operation_id: string
  task: string
  source: string
  submitted_by: string
  submitted_at: string
  status: string
  started_at: string | null
  finished_at: string | null
  result: { message?: string; reason?: string; status?: string; stopped?: boolean } | null
  error: string | null
}

export interface RuntimeEvent {
  id: number
  kind: string
  summary: string
  created_at: string
}

export interface AuditEntry {
  id: number
  actor: string
  event: string
  target: string | null
  result: string
  source_ip: string
  detail: string
  created_at: string
}

export interface MockUser {
  id: number
  username: string
  role: string
  is_active: boolean
  must_change_password: boolean
  created_at: string | null
  last_login_at: string | null
}

export function nowIso(): string {
  return new Date().toISOString()
}

function minutesAgo(minutes: number): string {
  return new Date(Date.now() - minutes * 60000).toISOString()
}

function hoursAgo(hours: number): string {
  return new Date(Date.now() - hours * 3600000).toISOString()
}

export const state = {
  passwords: { admin: 'mockpass123', observer: 'mockpass123', xiaoming: 'mockpass123' } as Record<string, string>,
  session: {
    active: false,
    username: '',
    csrfToken: 'mock-csrf-token',
  },
  online: true,
  herbListingActive: false,
  bountyReadyAt: Date.now() + 2 * 3600000,
  switches: {
    market_monitor: true,
    dual_cultivation: false,
    beichuangong: true,
  } as Record<string, boolean>,
  completedFeatures: new Set<string>(),
  configVersion: 7,
  configValues: { ...DEFAULT_MAIN_VALUES } as Record<string, unknown>,
  accessConfigured: true,
  accessMasked: 'sk-****3f9a',
  lists: {
    'dual-partners': [
      { dao_id: '青崖客', count: 2 },
      { dao_id: '云中鹤', count: 1 },
    ],
    'gift-whitelist': ['123456789', '987654321'],
    'custom-commands': [
      { time: '08:00', command: '查询', count: 1, interval: 0, enabled: true },
      { time: '12:30', command: '打坐', count: 2, interval: 30, enabled: true },
      { time: '21:00', command: '闭关', count: 1, interval: 0, enabled: false },
    ],
    'captcha-providers': [
      { id: 1, name: 'OpenAI', base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini', enabled: true, api_key_configured: true, api_key_masked: 'sk-****c2d1' },
    ],
  } as Record<string, unknown[]>,
  captcha: {
    enabled: true,
    timeout: 60,
    confidence_threshold: 0.8,
    click_action: 'click_inline_keyboard_button',
  },
  operations: [] as OperationRecord[],
  events: [
    { id: 5, kind: 'operation', summary: '每日流程完成', created_at: minutesAgo(118) },
    { id: 4, kind: 'bot', summary: '机器人已启动', created_at: minutesAgo(360) },
    { id: 3, kind: 'auth', summary: '登录成功：admin', created_at: minutesAgo(362) },
    { id: 2, kind: 'config', summary: '主配置已保存并应用', created_at: minutesAgo(365) },
    { id: 1, kind: 'web', summary: 'Web 服务启动完成', created_at: minutesAgo(366) },
  ] as RuntimeEvent[],
  users: [
    { id: 1, username: 'admin', role: 'admin', is_active: true, must_change_password: false, created_at: hoursAgo(24 * 30), last_login_at: minutesAgo(5) },
    { id: 2, username: 'owner', role: 'owner', is_active: true, must_change_password: false, created_at: hoursAgo(24 * 12), last_login_at: hoursAgo(2) },
    { id: 3, username: 'disabled-owner', role: 'owner', is_active: false, must_change_password: true, created_at: hoursAgo(24 * 3), last_login_at: null },
  ] as MockUser[],
  audit: [] as AuditEntry[],
  eventSeq: 5,
  auditSeq: 0,
  operationSeq: 0,
  statusCalls: 0,
}

// ---- 操作记录种子覆盖启动、手动任务与失败状态 ----
;[
  { task: 'daily', submitted_at: minutesAgo(18), status: 'success', result: { message: '每日流程完成：签到、丹药、宗门任务、悬赏令均已执行' }, error: null },
  { task: 'feature:realm', submitted_at: minutesAgo(42), status: 'failed', result: { status: 'failed', message: '今日秘境探索次数已用尽' }, error: '今日秘境探索次数已用尽' },
  { task: 'herb', submitted_at: hoursAgo(2), status: 'success', result: { message: '上架完成：3 种药材 12 份，2 份流拍' }, error: null },
  { task: 'nightly', submitted_at: hoursAgo(5), status: 'success', result: { message: '晚间查漏完成：今日事项已全部完成' }, error: null },
  { task: 'start-bot', submitted_at: hoursAgo(8), status: 'success', result: { message: '机器人启动成功，OneBot 连接正常' }, error: null },
].forEach(seed => {
  state.operations.push({
    operation_id: 'seed-' + seed.task,
    task: seed.task,
    source: 'web',
    submitted_by: 'admin',
    submitted_at: seed.submitted_at,
    status: seed.status,
    started_at: seed.submitted_at,
    finished_at: seed.submitted_at,
    result: seed.result,
    error: seed.error,
  })
})

// ---- 审计种子（45 条，覆盖各事件与结果类型）----
const AUDIT_SAMPLES: Array<Omit<AuditEntry, 'id' | 'created_at' | 'source_ip'>> = [
  { actor: 'admin', event: 'login', target: null, result: 'success', detail: '会话建立' },
  { actor: 'admin', event: 'operation', target: 'daily', result: 'accepted', detail: '{"operation_id": "seed-daily"}' },
  { actor: 'admin', event: 'operation', target: 'daily', result: 'success', detail: '每日流程完成' },
  { actor: 'admin', event: 'operation', target: 'herb', result: 'failure', detail: '没有可上架的药材' },
  { actor: 'admin', event: 'config.save', target: 'main', result: 'success', detail: '变更 2 个字段' },
  { actor: 'admin', event: 'logout', target: null, result: 'success', detail: '会话撤销' },
  { actor: 'observer', event: 'login', target: null, result: 'failure', detail: '密码错误' },
  { actor: 'admin', event: 'user.create', target: 'xiaoming', result: 'success', detail: '临时密码已生成' },
  { actor: 'admin', event: 'user.revoke_sessions', target: 'xiaoming', result: 'success', detail: '撤销全部会话' },
]
for (let index = 0; index < 45; index++) {
  const sample = AUDIT_SAMPLES[index % AUDIT_SAMPLES.length]
  state.audit.push({
    ...sample,
    id: 45 - index,
    source_ip: '192.168.1.100',
    created_at: minutesAgo(37 * index + 4),
  })
}
state.auditSeq = 45

// ---- 事件与审计写入 ----
export function addEvent(kind: string, summary: string): void {
  state.events.unshift({ id: ++state.eventSeq, kind, summary, created_at: nowIso() })
  if (state.events.length > 20) state.events.length = 20
}

export function addAudit(actor: string, event: string, target: string | null, result: string, detail: string): void {
  state.audit.unshift({
    id: ++state.auditSeq, actor, event, target, result,
    source_ip: '192.168.1.100', detail, created_at: nowIso(),
  })
}

// 状态轮询时注入“活”事件，让总览页每隔几次刷新出现新内容
export function maybePulseLiveEvent(): void {
  state.statusCalls += 1
  if (state.statusCalls % 5 === 0) {
    const pick = LIVE_EVENT_POOL[Math.floor(Math.random() * LIVE_EVENT_POOL.length)]
    addEvent(pick.kind, pick.summary)
  }
}
