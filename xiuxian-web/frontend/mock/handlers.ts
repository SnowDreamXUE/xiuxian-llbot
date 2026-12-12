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

function requireAdmin(): string {
  const username = requireSession()
  const user = state.users.find(item => item.username === username)
  if (user?.role !== 'admin') throw new MockHttpError(403, '需要管理员权限')
  return username
}

function readString(source: Record<string, unknown>, key: string): string {
  const value = source[key]
  return typeof value === 'string' ? value : value == null ? '' : String(value)
}

function validateMainValue(name: string, value: unknown): string | null {
  const field = SCHEMA_FIELDS.find(item => item.name === name)
  if (!field) return '未知配置字段：' + name
  if (value == null || value === '') {
    return field.required || ['int', 'float', 'time', 'bool'].includes(field.type) ? field.label + '不能为空' : null
  }
  if (field.type === 'bool' && typeof value !== 'boolean') return field.label + '必须是布尔值'
  if (field.type === 'secret' && typeof value !== 'string') return field.label + '格式无效'
  if (typeof value === 'string' && value.includes('\n')) return field.label + '不能包含换行'
  if (typeof value === 'string' && field.required && !value.trim()) return field.label + '不能为空'
  if (['int', 'float'].includes(field.type)) {
    const number = typeof value === 'string' && value.trim() ? Number(value) : value
    if (typeof number !== 'number' || !Number.isFinite(number)
      || (field.type === 'int' && !Number.isInteger(number))) return field.label + '格式无效'
    if ((field.min != null && number < field.min) || (field.max != null && number > field.max)) {
      return field.label + '超出允许范围'
    }
  }
  if (field.choices && !field.choices.includes(String(value))) return field.label + '选项无效'
  if (field.type.startsWith('qq') && !/^\d{1,16}$/.test(String(value))) return field.label + '格式无效'
  if (['time', 'time_nullable'].includes(field.type) && !/^([01]\d|2[0-3]):[0-5]\d$/.test(String(value))) return field.label + '格式无效'
  if (field.name === 'ws_url' && !/^wss?:\/\//.test(String(value))) return 'WebSocket 地址必须以 ws:// 或 wss:// 开头'
  return null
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
      const username = readString(body, 'username').trim()
      const password = readString(body, 'password')
      const user = state.users.find(item => item.username === username)
      if (!user || !user.is_active || state.passwords[username] !== password) {
        addAudit(username || 'unknown', 'login', null, 'failure', '账号或密码错误')
        return fail(401, '用户名或密码错误')
      }
      state.session.active = true
      state.session.username = username
      user.last_login_at = nowIso()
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
      const actor = requireSession()
      const newPassword = readString(body, 'new_password')
      if (newPassword.length < 8) return fail(422, '密码至少 8 位')
      if (state.passwords[actor] !== readString(body, 'old_password')) return fail(422, '当前密码不正确')
      if (newPassword !== readString(body, 'confirm_password')) {
        return fail(422, '两次输入的新密码不一致')
      }
      const user = state.users.find(item => item.username === actor)
      state.passwords[actor] = newPassword
      if (user) user.must_change_password = false
      addAudit(actor, 'password.change', actor, 'success', '密码已更新')
      return ok({ must_change_password: false }, '密码已修改')
    },
  },
]

function sessionUser() {
  const user = state.users.find(item => item.username === state.session.username)
  return {
    id: user?.id ?? 1,
    username: user?.username ?? state.session.username ?? 'admin',
    role: user?.role ?? 'admin',
    must_change_password: user?.must_change_password ?? false,
  }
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
      const bountyRemaining = Math.max(0, Math.ceil((state.bountyReadyAt - Date.now()) / 1000))
      const online = state.online
      const featureStates: Record<string, { state: string; evidence: string; remaining: number | null; cooldown_until: string | null }> = {
        checkin: { state: 'done', evidence: '日常面板', remaining: null, cooldown_until: null },
        pill: { state: 'done', evidence: '日常面板', remaining: null, cooldown_until: null },
        sect: { state: 'done', evidence: '日常面板', remaining: null, cooldown_until: null },
        bounty: { state: bountyRemaining ? 'cooldown' : 'ready', evidence: '日常面板', remaining: bountyRemaining,
          cooldown_until: bountyRemaining ? new Date(state.bountyReadyAt).toISOString() : null },
        realm: { state: 'ready', evidence: '日常面板', remaining: null, cooldown_until: null },
        youlai: { state: 'ready', evidence: '日常面板', remaining: null, cooldown_until: null },
        farm: { state: 'ready', evidence: '成熟推送', remaining: null, cooldown_until: null },
        beichuangong: { state: 'not_applicable', evidence: '未配置师父', remaining: null, cooldown_until: null },
      }
      const features = Object.fromEntries(Object.entries(featureStates).map(([key, value]) => {
        const active = state.operations.some(operation => operation.task === 'feature:' + key
          && operation.status === 'running')
        const details = active || state.completedFeatures.has(key)
          ? { state: active ? 'in_progress' : 'done', evidence: '手动执行', remaining: null, cooldown_until: null }
          : value
        return [key, { ...details, enabled: !!state.configValues['task_' + key + '_enabled'] }]
      }))
      const dailyKeys = ['checkin', 'pill', 'sect', 'bounty', 'realm']
      const done = (key: string) => ['done', 'not_applicable'].includes(features[key].state)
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
          daily_complete: dailyKeys.every(done),
          enabled_daily_complete: dailyKeys.every(key => !features[key].enabled || done(key)),
          features,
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
      const actor = requireAdmin()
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
      const actor = requireAdmin()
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
  state.completedFeatures.add(key)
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
  } else if (action === 'nightly') {
    for (const key of ['checkin', 'pill', 'sect', 'bounty', 'realm']) {
      if (state.configValues['task_' + key + '_enabled']) state.completedFeatures.add(key)
    }
    record.status = 'success'
    record.result = { message: ASYNC_DONE_MESSAGES.nightly }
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
      requireAdmin()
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
      requireAdmin()
      return ok({ version: state.configVersion, values: mainValuesForRead() })
    },
  },
  {
    method: 'PUT', pattern: /^\/api\/config\/main$/,
    handler: ({ body }) => {
      const actor = requireAdmin()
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
        const validationError = validateMainValue(key, value)
        if (validationError) return fail(422, validationError)
      }
      const merged = { ...state.configValues, ...submitted }
      if (Number(merged.reconnect_max_seconds) < Number(merged.reconnect_initial_seconds)) {
        return fail(422, '重连最大间隔不能小于初始间隔')
      }
      for (const [key, value] of Object.entries(submitted)) {
        if (key === 'access_token') {
          state.accessConfigured = value != null && String(value) !== ''
          if (state.accessConfigured) state.accessMasked = 'sk-****' + Math.random().toString(16).slice(2, 6)
          continue
        }
        const type = SCHEMA_FIELDS.find(field => field.name === key)?.type
        state.configValues[key] = value !== null && value !== ''
          && ['int', 'float', 'qq', 'qq_nullable'].includes(type ?? '') ? Number(value) : value
      }
      state.configVersion += 1
      addAudit(actor, 'config.save', 'main', 'success', '变更 ' + Object.keys(submitted).length + ' 个字段')
      addEvent('config', '主配置已保存并应用')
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
      requireAdmin()
      if (!LIST_KEYS.has(params.key)) return fail(404, '名单类型不存在')
      return ok({ version: state.configVersion, items: structuredClone(state.lists[params.key]) })
    },
  },
  {
    method: 'PUT', pattern: /^\/api\/config\/lists\/(?<key>[^/]+)$/,
    handler: ({ params, body }) => {
      const actor = requireAdmin()
      if (!LIST_KEYS.has(params.key)) return fail(404, '名单类型不存在')
      if (typeof body.version !== 'number') return fail(422, 'version 必须是整数')
      if (!Array.isArray(body.items)) return fail(422, 'items 必须是数组')
      if (body.version !== state.configVersion) {
        return fail(409, '配置已被他人修改，请刷新后重试', { current_version: state.configVersion })
      }
      if (params.key === 'dual-partners') {
        for (const item of body.items) {
          if (!item || typeof item.dao_id !== 'string' || !item.dao_id.trim()
            || !Number.isInteger(item.count) || item.count < 1 || item.count > 100) {
            return fail(422, '双修对象需填写道号和 1 到 100 之间的次数')
          }
        }
      }
      if (params.key === 'gift-whitelist'
        && body.items.some(item => !/^\d{1,16}$/.test(String(item)))) {
        return fail(422, '白名单 QQ 号必须是 1 到 16 位数字')
      }
      if (params.key === 'custom-commands') {
        for (const item of body.items) {
          if (!item || !/^([01]\d|2[0-3]):[0-5]\d$/.test(String(item.time))
            || typeof item.command !== 'string' || !item.command.trim()
            || !Number.isInteger(item.count) || item.count < 1 || item.count > 100
            || !Number.isInteger(item.interval) || item.interval < 0 || item.interval > 3600
            || typeof item.enabled !== 'boolean') {
            return fail(422, '指令计划中包含无效时间、指令、次数或间隔')
          }
        }
      }
      let items = body.items
      if (params.key === 'captcha-providers') {
        const existing = state.lists[params.key] as Array<{ id: number; name: string; api_key_masked: string }>
        let nextId = Math.max(0, ...existing.map(item => item.id)) + 1
        items = body.items.map((item, index) => {
          if (!item || typeof item.name !== 'string' || !item.name.trim()
            || typeof item.base_url !== 'string' || !/^https?:\/\//.test(item.base_url)
            || typeof item.model !== 'string' || !item.model.trim()
            || typeof item.enabled !== 'boolean') {
            throw new MockHttpError(422, '第 ' + (index + 1) + ' 个服务商需填写名称、模型和有效 HTTP 服务地址')
          }
          const name = item.name.trim()
          const previous = existing.find(provider => provider.name === name)
          const apiKey = typeof item.api_key === 'string' ? item.api_key.trim() : ''
          const maskedKey = apiKey ? maskSecret(apiKey) : previous?.api_key_masked
          if (!maskedKey) {
            throw new MockHttpError(422, '新服务商「' + name + '」必须填写 API 密钥')
          }
          return {
            id: previous?.id ?? nextId++,
            name,
            base_url: item.base_url.trim(),
            model: item.model.trim(),
            enabled: item.enabled,
            api_key_configured: true,
            api_key_masked: maskedKey,
          }
        })
      }
      state.lists[params.key] = items
      state.configVersion += 1
      addAudit(actor, 'config.save', params.key, 'success', '更新 ' + body.items.length + ' 条记录')
      addEvent('config', '名单已更新：' + params.key)
      return ok({ version: state.configVersion, application: { applied: true } }, '名单已保存')
    },
  },
  {
    method: 'GET', pattern: /^\/api\/config\/captcha\/settings$/,
    handler: () => {
      requireAdmin()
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
      const actor = requireAdmin()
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
      const timeout = values.timeout ?? state.captcha.timeout
      const confidence = values.confidence_threshold ?? state.captcha.confidence_threshold
      const clickAction = values.click_action ?? state.captcha.click_action
      if (typeof timeout !== 'number' || !Number.isInteger(timeout) || timeout < 5 || timeout > 600) {
        return fail(422, '识别超时必须是 5 到 600 之间的整数')
      }
      if (typeof confidence !== 'number' || confidence < 0.01 || confidence > 1) {
        return fail(422, '置信度阈值必须在 0.01 到 1 之间')
      }
      if (typeof clickAction !== 'string' || !clickAction.trim()) {
        return fail(422, '按钮 action 不能为空')
      }
      Object.assign(state.captcha, values)
      if ('enabled' in values) state.configValues.captcha_ai_enabled = !!values.enabled
      if ('click_action' in values && typeof values.click_action === 'string') {
        state.configValues.captcha_click_action = values.click_action
      }
      state.configVersion += 1
      addAudit(actor, 'config.save', 'captcha', 'success', '验证码识别设置已更新')
      addEvent('config', '验证码识别设置已更新')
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
      requireAdmin()
      return ok({ items: state.users.map(user => ({ ...user })) })
    },
  },
  {
    method: 'POST', pattern: /^\/api\/users\/create$/,
    handler: ({ body }) => {
      const actor = requireAdmin()
      const username = readString(body, 'username')
      const password = readString(body, 'password')
      const role = readString(body, 'role') || 'viewer'
      if (!username) return fail(422, '用户名不能为空')
      if (!/^[A-Za-z0-9_.-]{3,32}$/.test(username)) return fail(422, '用户名需为 3 到 32 位字母、数字或 ._-')
      if (state.users.some(user => user.username === username)) return fail(422, '用户名已存在')
      if (password.length < 8) return fail(422, '密码至少 8 位')
      if (role !== 'admin' && role !== 'viewer') return fail(422, '角色只能是 admin 或 viewer')
      const created: typeof state.users[number] = {
        id: Math.max(...state.users.map(user => user.id)) + 1,
        username, role, is_active: true, must_change_password: true,
        created_at: nowIso(), last_login_at: null,
      }
      state.users.push(created)
      state.passwords[username] = password
      addAudit(actor, 'user.create', username, 'success', '临时密码已生成')
      return ok({ id: created.id, username }, '用户已创建')
    },
  },
  {
    method: 'POST', pattern: /^\/api\/users\/(?<id>\d+)\/(?<action>[^/]+)$/,
    handler: ({ params, body }) => {
      const actor = requireAdmin()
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
          const password = readString(body, 'password')
          if (password.length < 8) return fail(422, '密码至少 8 位')
          state.passwords[target.username] = password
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
      requireAdmin()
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

function maskSecret(value: string): string {
  return value.length <= 8 ? '****' : value.slice(0, 4) + '****' + value.slice(-4)
}

// 匹配顺序：具体路由在前，动态段在后
export const routes: MockRoute[] = [
  ...authHandlers,
  ...operationsHandlers,
  ...configHandlers,
  ...usersAuditHandlers,
]
