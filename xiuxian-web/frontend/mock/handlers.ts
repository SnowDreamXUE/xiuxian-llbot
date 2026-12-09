// Mock 路由表：按 方法 + 路径 匹配，handler 返回 {status, body, cookies?}。
// 响应结构对齐后端 Envelope：{code: 0, message, data}；错误同样使用信封结构。

import {
  ASYNC_ACTIONS, ASYNC_DONE_MESSAGES, EXPLORE_FAIL_MESSAGE,
  FEATURE_DONE_MESSAGES, FEATURE_KEYS, IMMEDIATE_ACTIONS, LIST_KEYS,
  SCHEMA_FIELDS, SCHEMA_FIELD_NAMES,
} from './data'
import {
  addAudit, addEvent, maybePulseLiveEvent, nowIso, state,
  type OperationRecord,
} from './state'

export class MockHttpError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export interface MockResult {
  status: number
  body: unknown
  cookies?: string[]
}

type Handler = (ctx: {
  params: Record<string, string>
  query: URLSearchParams
  body: Record<string, unknown>
}) => MockResult | Promise<MockResult>

interface MockRoute {
  method: string
  pattern: RegExp
  handler: Handler
}

function ok(data: unknown, message = 'ok', status = 200): MockResult {
  return { status, body: { code: 0, message, data } }
}

function fail(status: number, message: string, data: unknown = null): MockResult {
  return { status, body: { code: status, message, data } }
}

function requireSession(): string {
  if (!state.session.active) throw new MockHttpError(401, '未登录')
  return state.session.username || 'admin'
}

function readString(source: Record<string, unknown>, key: string): string {
  const value = source[key]
  return typeof value === 'string' ? value : value == null ? '' : String(value)
}

// ---------------------------------------------------------------------------
// 认证
// ---------------------------------------------------------------------------
const authHandlers: MockRoute[] = [
  {
    method: 'GET', pattern: /^\/api\/auth\/csrf$/,
    handler: () => {
      if (state.session.active) {
        return ok({ token: state.session.csrfToken, username: state.session.username })
      }
      return {
        status: 200,
        body: { code: 0, message: 'ok', data: { token: state.session.csrfToken } },
        cookies: ['xiuxian_csrf_preauth=' + state.session.csrfToken + '; HttpOnly; SameSite=Lax; Max-Age=1800; Path=/'],
      }
    },
  },
  {
    method: 'GET', pattern: /^\/api\/auth\/me$/,
    handler: () => {
      if (!state.session.active) return fail(401, '未登录')
      return ok(sessionUser())
    },
  },
  {
    method: 'POST', pattern: /^\/api\/auth\/login$/,
    handler: ({ body }) => {
      const username = readString(body, 'username') || 'admin'
      const password = readString(body, 'password')
      if (!password) return fail(401, '用户名或密码错误')
      state.session.active = true
      state.session.username = username
      addEvent('auth', '登录成功：' + username)
      addAudit(username, 'login', null, 'success', '会话建立')
      return { ...ok({ user: sessionUser() }), cookies: ['xiuxian_csrf_preauth=; Max-Age=0; Path=/'] }
    },
  },
  {
    method: 'POST', pattern: /^\/api\/auth\/logout$/,
    handler: () => {
      const actor = requireSession()
      state.session.active = false
      state.session.username = ''
      addAudit(actor, 'logout', null, 'success', '会话撤销')
      return ok({})
    },
  },
  {
    method: 'POST', pattern: /^\/api\/auth\/password$/,
    handler: ({ body }) => {
      requireSession()
      if (readString(body, 'new_password') !== readString(body, 'confirm_password')) {
        return fail(422, '两次输入的新密码不一致')
      }
      return ok({ must_change_password: false }, '密码已修改')
    },
  },
]

function sessionUser() {
  return { id: 1, username: state.session.username || 'admin', role: 'admin', must_change_password: false }
}

// ---------------------------------------------------------------------------
// 运行状态与操作
// ---------------------------------------------------------------------------
const operationsHandlers: MockRoute[] = [
  {
    method: 'GET', pattern: /^\/api\/status$/,
    handler: () => {
      requireSession()
      maybePulseLiveEvent()
      const businessDate = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
      const cooldownUntil = new Date(Date.now() + 2 * 3600000).toISOString()
      const online = state.online
      return ok({
        online,
        stopped: !online,
        ws_url: state.configValues.ws_url,
        group_id: state.configValues.group_id,
        self_qq: state.configValues.self_qq,
        self_name: '小小修仙·挂机号',
        captcha_pending: false,
        captcha: { started_at: null, expires_at: null, last_reason: null },
        secret_realm_active: false,
        herb_listing_active: state.herbListingActive,
        runtime_switches: { ...state.switches },
        daily_panel: online ? {
          state: 'fresh',
          sampled_at: nowIso(),
          business_date: businessDate,
          source: '日常面板',
          character_state: '炼气期十层',
          daily_complete: false,
          enabled_daily_complete: false,
          features: {
            checkin: { enabled: true, state: 'done', evidence: '面板', remaining: null, cooldown_until: null },
            pill: { enabled: true, state: 'done', evidence: '面板', remaining: null, cooldown_until: null },
            sect: { enabled: true, state: 'done', evidence: '面板', remaining: null, cooldown_until: null },
            bounty: { enabled: true, state: 'cooldown', evidence: '面板', remaining: 7200, cooldown_until: cooldownUntil },
            realm: { enabled: true, state: 'ready', evidence: '面板', remaining: null, cooldown_until: null },
            youlai: { enabled: true, state: 'ready', evidence: '面板', remaining: null, cooldown_until: null },
            farm: { enabled: true, state: 'ready', evidence: '成熟推送', remaining: null, cooldown_until: null },
            beichuangong: { enabled: false, state: 'not_applicable', evidence: '未配置师父', remaining: null, cooldown_until: null },
          },
        } : { state: 'unavailable' },
        recent_errors: [],
        recent_events: state.events.map(event => ({ ...event })),
        config_version: state.configVersion,
        active_operation_ids: state.operations
          .filter(item => item.status === 'queued' || item.status === 'running')
          .map(item => item.operation_id),
      })
    },
  },
  {
    method: 'GET', pattern: /^\/api\/operations$/,
    handler: () => {
      requireSession()
      return ok({ items: state.operations.map(item => ({ ...item, result: item.result && { ...item.result } })) })
    },
  },
  {
    method: 'GET', pattern: /^\/api\/operations\/(?<id>[^/]+)$/,
    handler: ({ params }) => {
      requireSession()
      const record = state.operations.find(item => item.operation_id === params.id)
      if (!record) return fail(404, '操作记录不存在')
      return ok({ ...record, result: record.result && { ...record.result } })
    },
  },
  {
    method: 'POST', pattern: /^\/api\/operations\/feature\/(?<key>[^/]+)$/,
    handler: ({ params }) => {
      const actor = requireSession()
      const key = params.key
      if (!FEATURE_KEYS.includes(key)) return fail(404, '功能不存在')
      if (!state.online) return fail(409, '机器人未运行')
      assertNotBusy('feature:' + key)
      const record = createOperation('feature:' + key, actor)
      setTimeout(() => beginRunning(record), 400)
      setTimeout(() => finishFeature(record, actor, key), 2400 + jitter())
      return accepted(record)
    },
  },
  {
    method: 'POST', pattern: /^\/api\/operations\/(?<action>[^/]+)$/,
    handler: ({ params, body }) => {
      const actor = requireSession()
      const action = params.action
      if (!ASYNC_ACTIONS.has(action) && !IMMEDIATE_ACTIONS.has(action)) {
        return fail(404, '操作不存在')
      }
      if (action === 'reload-config') {
        addAudit(actor, 'operation', action, 'success', '配置已重读')
        return ok({ applied: true }, '配置已重读')
      }
      if (action === 'start-bot') {
        if (state.online) return fail(409, '机器人已在运行')
      } else if (action === 'stop-bot') {
        if (!state.online) return fail(409, '机器人未运行')
      } else if (!state.online) {
        return fail(409, '机器人未运行')
      }
      if (IMMEDIATE_ACTIONS.has(action)) {
        const switchKey = action === 'market-on' || action === 'market-off' ? 'market_monitor'
          : action === 'dual-on' || action === 'dual-off' ? 'dual_cultivation' : 'beichuangong'
        const enabled = action.endsWith('-on')
        state.switches[switchKey] = enabled
        addAudit(actor, 'operation', action, 'success', String(enabled))
        return ok({ result: enabled }, '操作已完成')
      }
      assertNotBusy(action)
      const record = createOperation(action, actor)
      if (action === 'herb') state.herbListingActive = true
      setTimeout(() => beginRunning(record), 400)
      setTimeout(() => finishAction(record, actor, action), (action === 'herb' ? 4000 : 2400) + jitter())
      return accepted(record)
    },
  },
]

function assertNotBusy(task: string): void {
  const active = state.operations.some(
    item => item.task === task && (item.status === 'queued' || item.status === 'running'))
  if (active) throw new MockHttpError(409, '已有操作进行中')
}

function createOperation(task: string, actor: string): OperationRecord {
  const record: OperationRecord = {
    operation_id: 'op-' + ++state.operationSeq + '-' + Date.now().toString(36),
    task,
    source: 'web',
    submitted_by: actor,
    submitted_at: nowIso(),
    status: 'queued',
    started_at: null,
    finished_at: null,
    result: null,
    error: null,
  }
  state.operations.unshift(record)
  addAudit(actor, 'operation', task, 'accepted', JSON.stringify({ operation_id: record.operation_id }))
  return record
}

function accepted(record: OperationRecord): MockResult {
  return ok({ operation_id: record.operation_id, status: 'queued', submitted_at: record.submitted_at }, '操作已受理', 202)
}

function beginRunning(record: OperationRecord): void {
  if (record.status !== 'queued') return
  record.status = 'running'
  record.started_at = nowIso()
}

function jitter(): number {
  return Math.floor(Math.random() * 800)
}

function finishFeature(record: OperationRecord, actor: string, key: string): void {
  if (record.status !== 'running') return
  record.status = 'success'
  record.finished_at = nowIso()
  record.result = { status: 'success', message: FEATURE_DONE_MESSAGES[key] ?? '功能执行完成' }
  addAudit(actor, 'operation', record.task, 'success', record.result.message ?? '')
}

function finishAction(record: OperationRecord, actor: string, action: string): void {
  if (record.status !== 'running') return
  record.finished_at = nowIso()
  if (action === 'start-bot') {
    state.online = true
    record.status = 'success'
    record.result = { message: ASYNC_DONE_MESSAGES['start-bot'] }
    addEvent('bot', '机器人已启动')
  } else if (action === 'stop-bot') {
    state.online = false
    record.status = 'success'
    record.result = { stopped: true, message: ASYNC_DONE_MESSAGES['stop-bot'] }
    addEvent('bot', '机器人已停止')
  } else if (action === 'herb') {
    state.herbListingActive = false
    record.status = 'success'
    record.result = { message: ASYNC_DONE_MESSAGES.herb }
  } else if (action === 'explore') {
    record.status = 'failed'
    record.result = { status: 'failed', message: EXPLORE_FAIL_MESSAGE }
    record.error = EXPLORE_FAIL_MESSAGE
  } else {
    record.status = 'success'
    record.result = { message: ASYNC_DONE_MESSAGES[action] ?? '操作完成' }
  }
  addAudit(actor, 'operation', action, record.status, record.error ?? String(record.result?.message ?? ''))
}

// ---------------------------------------------------------------------------
// 配置
// ---------------------------------------------------------------------------
const configHandlers: MockRoute[] = [
  {
    method: 'GET', pattern: /^\/api\/schema$/,
    handler: () => {
      requireSession()
      const fields = SCHEMA_FIELDS.map(field => {
        const item: Record<string, unknown> = { ...field }
        if (field.type === 'secret') {
          item.secret_status = { configured: state.accessConfigured, masked: state.accessMasked }
        }
        return item
      })
      return ok({ fields })
    },
  },
  {
    method: 'GET', pattern: /^\/api\/config\/main$/,
    handler: () => {
      requireSession()
      return ok({ version: state.configVersion, values: mainValuesForRead() })
    },
  },
  {
    method: 'PUT', pattern: /^\/api\/config\/main$/,
    handler: ({ body }) => {
      requireSession()
      const values = body.values
      if (typeof body.version !== 'number' || !values || typeof values !== 'object') {
        return fail(422, '请求需包含 version 和 values')
      }
      if (body.version !== state.configVersion) {
        return fail(409, '配置已被他人修改，请刷新后重试', { current_version: state.configVersion })
      }
      const submitted = values as Record<string, unknown>
      const unknown = Object.keys(submitted).filter(key => !SCHEMA_FIELD_NAMES.has(key))
      if (unknown.length) return fail(422, '包含未知配置字段：' + unknown.join('、'))
      for (const [key, value] of Object.entries(submitted)) {
        if (key === 'access_token') {
          state.accessConfigured = value != null && String(value) !== ''
          if (state.accessConfigured) state.accessMasked = 'sk-****' + Math.random().toString(16).slice(2, 6)
          continue
        }
        state.configValues[key] = value
      }
      state.configVersion += 1
      return ok({
        version: state.configVersion,
        changed: Object.keys(submitted),
        secrets_changed: 'access_token' in submitted,
        application: { applied: true },
      }, '配置已保存')
    },
  },
  {
    method: 'GET', pattern: /^\/api\/config\/lists\/(?<key>[^/]+)$/,
    handler: ({ params }) => {
      requireSession()
      if (!LIST_KEYS.has(params.key)) return fail(404, '名单类型不存在')
      return ok({ version: state.configVersion, items: clone(state.lists[params.key]) })
    },
  },
  {
    method: 'PUT', pattern: /^\/api\/config\/lists\/(?<key>[^/]+)$/,
    handler: ({ params, body }) => {
      requireSession()
      if (!LIST_KEYS.has(params.key)) return fail(404, '名单类型不存在')
      if (typeof body.version !== 'number') return fail(422, 'version 必须是整数')
      if (!Array.isArray(body.items)) return fail(422, 'items 必须是数组')
      if (body.version !== state.configVersion) {
        return fail(409, '配置已被他人修改，请刷新后重试', { current_version: state.configVersion })
      }
      state.lists[params.key] = body.items
      state.configVersion += 1
      return ok({ version: state.configVersion, application: { applied: true } }, '名单已保存')
    },
  },
  {
    method: 'GET', pattern: /^\/api\/config\/captcha\/settings$/,
    handler: () => {
      requireSession()
      const enabled = !!state.configValues.captcha_ai_enabled && state.captcha.enabled
      return ok({
        version: state.configVersion,
        values: {
          enabled,
          timeout: state.captcha.timeout,
          confidence_threshold: state.captcha.confidence_threshold,
          click_action: state.captcha.click_action,
        },
      })
    },
  },
  {
    method: 'PUT', pattern: /^\/api\/config\/captcha\/settings$/,
    handler: ({ body }) => {
      requireSession()
      if (typeof body.version !== 'number' || !body.values || typeof body.values !== 'object') {
        return fail(422, '请求需包含 version 和 values')
      }
      if (body.version !== state.configVersion) {
        return fail(409, '配置已被他人修改，请刷新后重试', { current_version: state.configVersion })
      }
      const values = body.values as Record<string, unknown>
      const allowed = new Set(['enabled', 'timeout', 'confidence_threshold', 'click_action'])
      const unknown = Object.keys(values).filter(key => !allowed.has(key))
      if (unknown.length) return fail(422, '包含未知验证码字段：' + unknown.join('、'))
      Object.assign(state.captcha, values)
      if ('enabled' in values) state.configValues.captcha_ai_enabled = !!values.enabled
      if ('click_action' in values && typeof values.click_action === 'string') {
        state.configValues.captcha_click_action = values.click_action
      }
      state.configVersion += 1
      return ok({ version: state.configVersion, application: { applied: true } }, '验证码设置已保存')
    },
  },
]

function mainValuesForRead(): Record<string, unknown> {
  const values: Record<string, unknown> = { ...state.configValues }
  values.access_token = { configured: state.accessConfigured, masked: state.accessMasked }
  return values
}

// ---------------------------------------------------------------------------
// 用户与审计
// ---------------------------------------------------------------------------
const usersAuditHandlers: MockRoute[] = [
  {
    method: 'GET', pattern: /^\/api\/users$/,
    handler: () => {
      requireSession()
      return ok({ items: state.users.map(user => ({ ...user })) })
    },
  },
  {
    method: 'POST', pattern: /^\/api\/users\/create$/,
    handler: ({ body }) => {
      const actor = requireSession()
      const username = readString(body, 'username')
      const password = readString(body, 'password')
      const role = readString(body, 'role') || 'viewer'
      if (!username) return fail(422, '用户名不能为空')
      if (state.users.some(user => user.username === username)) return fail(422, '用户名已存在')
      if (password.length < 8) return fail(422, '密码至少 8 位')
      const created: typeof state.users[number] = {
        id: Math.max(...state.users.map(user => user.id)) + 1,
        username, role, is_active: true, must_change_password: true,
        created_at: nowIso(), last_login_at: null,
      }
      state.users.push(created)
      addAudit(actor, 'user.create', username, 'success', '临时密码已生成')
      return ok({ id: created.id, username }, '用户已创建')
    },
  },
  {
    method: 'POST', pattern: /^\/api\/users\/(?<id>\d+)\/(?<action>[^/]+)$/,
    handler: ({ params, body }) => {
      const actor = requireSession()
      const target = state.users.find(user => user.id === Number(params.id))
      if (!target) return fail(404, '用户不存在')
      switch (params.action) {
        case 'enable':
          target.is_active = true
          break
        case 'disable':
          if (target.id === 1) return fail(422, '不能禁用当前账号')
          target.is_active = false
          break
        case 'role': {
          const role = readString(body, 'role')
          if (role !== 'admin' && role !== 'viewer') return fail(422, '角色只能是 admin 或 viewer')
          target.role = role
          break
        }
        case 'reset-password': {
          if (readString(body, 'password').length < 8) return fail(422, '密码至少 8 位')
          target.must_change_password = true
          break
        }
        case 'revoke-sessions':
          if (target.id === 1) state.session.active = false
          addAudit(actor, 'user.revoke_sessions', target.username, 'success', '撤销全部会话')
          return ok({}, '用户已更新')
        default:
          return fail(404, '用户操作不存在')
      }
      addAudit(actor, 'user.' + params.action, target.username, 'success', '')
      return ok({}, '用户已更新')
    },
  },
  {
    method: 'GET', pattern: /^\/api\/audit$/,
    handler: ({ query }) => {
      requireSession()
      const page = Number(query.get('page') || 1)
      const pageSize = Number(query.get('page_size') || 50)
      if (page < 1 || pageSize < 1 || pageSize > 100) return fail(422, '分页参数超出范围')
      const event = query.get('event') || ''
      const result = query.get('result') || ''
      const matched = state.audit.filter(entry =>
        (!event || entry.event === event) && (!result || entry.result === result))
      const start = (page - 1) * pageSize
      return ok({
        items: matched.slice(start, start + pageSize).map(entry => ({ ...entry })),
        page, page_size: pageSize, total: matched.length,
      })
    },
  },
]

function clone<T>(items: T[]): T[] {
  return items.map(item => ({ ...item }))
}

// 匹配顺序：具体路由在前，动态段在后
export const routes: MockRoute[] = [
  ...authHandlers,
  ...operationsHandlers,
  ...configHandlers,
  ...usersAuditHandlers,
]
