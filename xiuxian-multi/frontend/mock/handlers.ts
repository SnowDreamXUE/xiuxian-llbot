import { randomUUID } from 'node:crypto'
import { SCHEMA_FIELDS, FEATURE_KEYS } from './data'

type Body = Record<string, unknown>
type Role = 'admin' | 'owner'
interface User {
  id: number
  username: string
  role: Role
  password: string
  is_active: boolean
  must_change_password: boolean
  created_at: string
}
interface Provider {
  name: string
  base_url: string
  model: string
  enabled: boolean
  api_key_configured: true
  api_key: null
}
interface Operation { operation_id: string; task: string; state: string; result: string | null }

const now = () => new Date().toISOString()
const fields = SCHEMA_FIELDS
const listNames = ['gift_whitelist', 'dual_partners', 'custom_commands']
let nextUser = 0
let nextAccount = 20
let nextRecord = 0

function makeUser(username: string, role: Role, password = 'mockpass123', active = true, temporary = false): User {
  return { id: ++nextUser, username, role, password, is_active: active,
    must_change_password: temporary, created_at: now() }
}

function makeAccount(user: User, name: string, login_qq: string, initial: Body, online = false) {
  const identity = { id: ++nextAccount, owner_user_id: user.id, name, login_qq, enabled: true,
    auto_start: false, deleted_at: null as string | null }
  const config = { ...Object.fromEntries(fields.map(field => [field.name, field.default])), ...initial,
    self_qq: Number(login_qq), access_token: null }
  return {
    identity, config: config as Body, accessConfigured: Boolean(initial.access_token),
    version: 1, online, connectionError: '', captcha: {
      enabled: false, provider_mode: 'custom', timeout_seconds: 60,
      confidence_threshold: 0.8, click_action: 'click_inline_keyboard_button',
    },
    switches: { market_monitor: true, dual_cultivation: false, beichuangong: true } as Record<string, boolean>,
    lists: Object.fromEntries(listNames.map(name => [name, []])) as Record<string, unknown[]>,
    providers: [] as Provider[], operations: [] as Operation[],
    events: [] as Array<{ id: number; kind: string; summary: string; created_at: string }>,
    featuresDone: new Set<string>(),
  }
}

type Account = ReturnType<typeof makeAccount>
const users = [
  makeUser('admin', 'admin'), makeUser('owner', 'owner'), makeUser('second-owner', 'owner'),
  makeUser('disabled-owner', 'owner', 'mockpass123', false),
]
const accounts = [
  makeAccount(users[1], '青崖挂机号', '10001', { ws_url: 'ws://bot-a.invalid:6700', group_id: 20001 }, true),
  makeAccount(users[2], '云鹤挂机号', '10002', { ws_url: 'ws://bot-b.invalid:6700', group_id: 20002 }),
  makeAccount(users[3], '停用示例', '10003', { ws_url: 'ws://bot-c.invalid:6700', group_id: 20003 }),
]
accounts[0].featuresDone.add('checkin')
accounts[0].lists.dual_partners.push({ dao_id: '云中鹤', count: 1 })
const userPublic = ({ password: _password, ...publicUser }: User) => publicUser
const sessions = new Map<string, { user: User; csrf: string }>()
const system = {
  version: 1,
  values: { bot_log_path: 'logs/xiuxian-multi', system_log_path: 'logs/xiuxian-multi/system',
    log_max_bytes: 10 * 1024 ** 2, log_backup_count: 5, log_retention_days: 30,
    log_max_total_bytes: 1024 ** 3, provider_endpoint_allowlist: ['api.example.com'] },
  providers: [] as Provider[],
}
const audit: Body[] = []
const systemLogs = [{ id: ++nextRecord, level: 'INFO', message: 'Mock Web 服务已启动', created_at: now() }]
const botLogs: Array<{ id: number; account_id: number; qq: string; level: string; message: string; created_at: string }> = []

function addEvent(account: Account, kind: string, message: string) {
  const { id, login_qq } = account.identity
  account.events.unshift({ id: ++nextRecord, kind, summary: message, created_at: now() })
  botLogs.unshift({ id: ++nextRecord, account_id: id, qq: login_qq, level: 'INFO', message, created_at: now() })
}
addEvent(accounts[0], 'connection', '青崖挂机号已连接')
addEvent(accounts[1], 'connection', '云鹤挂机号已停止')

const sessionCookie = 'xiuxian_multi_session'
const csrfCookie = 'xiuxian_multi_csrf_preauth'

export class MockHttpError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

function fail(status: number, message: string): never {
  throw new MockHttpError(status, message)
}

export interface MockResult { status: number; body: unknown; cookies?: string[] }

function ok(data: unknown, cookies?: string[]): MockResult {
  return { status: 200, body: { code: 0, message: 'ok', data }, cookies }
}

function cookie(name: string, value: string, httpOnly = false) {
  return name + '=' + value + '; Path=/; SameSite=Lax' + (httpOnly ? '; HttpOnly' : '')
    + (value ? '' : '; Max-Age=0')
}

function revoke(user: User, except?: string) {
  for (const [id, session] of sessions) {
    if (session.user === user && id !== except) sessions.delete(id)
  }
}

function availability(account: Account) {
  return { default_available: system.providers.some(row => row.enabled),
    custom_available: account.providers.some(row => row.enabled) }
}

function readConfig(account: Account) {
  return { ...account.config, auto_start: account.identity.auto_start, version: account.version,
    captcha_ai_enabled: account.captcha.enabled, captcha_provider_mode: account.captcha.provider_mode,
    secret_status: { access_token: { configured: account.accessConfigured } } }
}

function checkVersion(body: Body, version: number) {
  if (body.version !== version) fail(409, '配置已被其他请求修改，请刷新后重试')
}

function validWebSocketAddress(value: unknown): boolean {
  if (typeof value !== 'string' || /\s|#/.test(value)) return false
  try {
    const url = new URL(value)
    const credentials = new Set([
      'apikey', 'auth', 'authorization', 'authtoken', 'password',
      'secret', 'token', 'accesstoken', 'bearertoken', 'key',
    ])
    return ['ws:', 'wss:'].includes(url.protocol) && !!url.hostname && url.port !== '0'
      && !url.username && !url.password
      && [...url.searchParams.keys()].every(name =>
        !credentials.has(name.toLowerCase().replace(/[^a-z0-9]/g, '')))
  } catch {
    return false
  }
}

function replaceProviders(body: Body, original: Provider[]): Provider[] {
  if (!Array.isArray(body.providers)) fail(422, 'providers 必须是对象列表')
  return body.providers.map(row => {
    const name = String(row.name ?? '').trim()
    const base_url = String(row.base_url ?? '').trim()
    const model = String(row.model ?? '').trim()
    let url: URL
    try { url = new URL(base_url) } catch { return fail(422, '请输入合法 HTTPS 服务地址') }
    if (url.protocol !== 'https:' || url.username || url.password
        || !system.values.provider_endpoint_allowlist.includes(url.hostname)) {
      fail(422, 'Provider endpoint 必须为 allowlist 内的 HTTPS 地址')
    }
    if (!name || !model || (!row.api_key && !original.some(
      provider => provider.name === name && provider.base_url === base_url))) {
      fail(422, '请填写名称、模型和 API 密钥')
    }
    return { name, base_url, model, enabled: row.enabled !== false,
      api_key_configured: true, api_key: null }
  })
}

function status(account: Account) {
  const active = (task: string) => account.operations.some(row => row.task === task && row.state === 'running')
  const features = Object.fromEntries(FEATURE_KEYS.map(key => {
    const cooldown = key === 'bounty' && !account.featuresDone.has(key)
    return [key, { enabled: account.config['task_' + key + '_enabled'],
      state: active('feature:' + key) ? 'in_progress' : account.featuresDone.has(key) ? 'done'
        : cooldown ? 'cooldown' : 'ready',
      remaining: cooldown ? 120 : null,
      cooldown_until: cooldown ? new Date(Date.now() + 120_000).toISOString() : null,
    }]
  }))
  const flags = availability(account)
  return { account_id: account.identity.id, name: account.identity.name,
    self_qq: account.identity.login_qq, enabled: account.identity.enabled, online: account.online,
    state: account.online ? 'online' : account.connectionError ? 'error' : 'stopped',
    connection_error: account.connectionError, transport_connected: account.online,
    ws_url: account.config.ws_url, group_id: account.config.group_id, runtime_switches: account.switches,
    captcha_pending: false, captcha_ai_enabled: account.captcha.enabled,
    captcha_provider_available: account.captcha.provider_mode === 'default' ? flags.default_available : flags.custom_available,
    secret_realm_active: active('explore') || active('feature:realm'), herb_listing_active: active('herb'),
    daily_panel: account.online ? { state: 'fresh', business_date: new Date().toLocaleDateString('sv-SE', {
      timeZone: 'Asia/Shanghai' }), features } : { state: 'unavailable' },
    recent_errors: account.connectionError ? [{ time: now(), message: account.connectionError }] : [],
  }
}

function stop(account: Account) {
  account.online = false
  account.connectionError = ''
  for (const operation of account.operations) {
    if (operation.state === 'running') operation.state = 'cancelled'
  }
}

function runOperation(account: Account, body: Body) {
  const action = String(body.action)
  if (action === 'stop') {
    stop(account)
    addEvent(account, 'connection', account.identity.name + '已停止')
    return ok({ stopped: true })
  }
  if (action === 'reload') return ok({ applied: account.online })
  if (action === 'start') {
    if (!account.identity.enabled || account.online) fail(409, '档案已停用或已在运行')
    if (String(account.config.ws_url).includes('offline.invalid')) {
      account.connectionError = '模拟连接失败，正在重试'
      return ok({ completed: false, message: account.connectionError })
    }
    account.online = true
    account.connectionError = ''
    addEvent(account, 'connection', account.identity.name + '已连接')
    return ok({ completed: true })
  }
  if (!account.online) fail(409, '账号尚未运行')
  const feature = String(body.feature)
  const task = action === 'feature' ? 'feature:' + feature : action
  const isSwitch = Object.hasOwn(account.switches, action)
  if (!(isSwitch || ['daily', 'nightly', 'explore', 'herb'].includes(action)
      || (action === 'feature' && FEATURE_KEYS.includes(feature)))) fail(422, '未知操作')
  if (isSwitch && typeof body.enabled !== 'boolean') fail(422, 'enabled 必须是布尔值')
  if (account.operations.some(row => row.task === task && row.state === 'running')) fail(409, '已有操作进行中')
  const operation = { operation_id: randomUUID(), state: 'running', task, result: null }
  account.operations.unshift(operation)
  setTimeout(() => {
    if (operation.state !== 'running') return
    if (action === 'feature') account.featuresDone.add(feature)
    if (action === 'nightly') {
      for (const key of ['checkin', 'pill', 'bounty', 'sect', 'realm']) {
        if (account.config['task_' + key + '_enabled']) account.featuresDone.add(key)
      }
    }
    if (isSwitch) account.switches[action] = Boolean(body.enabled)
    operation.state = 'success'
    addEvent(account, 'operation', '完成操作 ' + task)
  }, action === 'herb' ? 3000 : 900)
  return ok({ operation_id: operation.operation_id, state: operation.state })
}

type Request = { method: string; url: URL; body: Body; cookies: Record<string, string>; csrf?: string }

export function handleMock({ method, url, body, cookies, csrf }: Request): MockResult {
  const path = url.pathname.slice('/api'.length)
  const sid = cookies[sessionCookie]
  const session = sessions.get(sid)
  const user = session?.user
  if (path === '/auth/csrf' && method === 'GET') {
    const token = session?.csrf || cookies[csrfCookie] || randomUUID()
    return ok({ token }, [cookie(csrfCookie, token)])
  }
  if (path === '/auth/login' && method === 'POST') {
    if (!csrf || csrf !== cookies[csrfCookie]) fail(403, 'CSRF 校验失败')
    const target = users.find(row => row.username === String(body.username).trim())
    if (!target?.is_active || target.password !== body.password) fail(401, '用户名或密码错误')
    const id = randomUUID()
    const token = randomUUID()
    sessions.set(id, { user: target, csrf: token })
    return ok({ user: userPublic(target) }, [cookie(sessionCookie, id, true), cookie(csrfCookie, token)])
  }
  if (!user?.is_active || !session) fail(401, '请先登录')
  if (user.must_change_password && !['/auth/me', '/auth/logout', '/auth/password'].includes(path)) {
    fail(403, '请先修改临时密码')
  }
  if (method !== 'GET' && (!csrf || csrf !== cookies[csrfCookie] || csrf !== session.csrf)) {
    fail(403, 'CSRF 校验失败')
  }
  if (path === '/auth/me' && method === 'GET') return ok(userPublic(user))
  if (path === '/auth/logout' && method === 'POST') {
    sessions.delete(sid)
    return ok({}, [cookie(sessionCookie, '', true), cookie(csrfCookie, '')])
  }
  const password = String(body.password ?? '')
  if (path === '/auth/password' && method === 'POST') {
    if (password.length < 8) fail(422, '密码至少 8 位')
    user.password = password
    user.must_change_password = false
    revoke(user, sid)
    return ok({ changed: true })
  }
  const isAdmin = user.role === 'admin'
  const visible = accounts.filter(account => !account.identity.deleted_at
    && (isAdmin || account.identity.owner_user_id === user.id))
  const limit = Math.max(1, Math.min(500, Number(url.searchParams.get('limit')) || 100))
  const qq = url.searchParams.get('qq')
  if (path === '/accounts' && method === 'GET') return ok(visible.map(item => item.identity))
  const accountPath = /^\/accounts\/(\d+)(\/.*)?$/.exec(path)
  if (accountPath) {
    const account = visible.find(item => item.identity.id === Number(accountPath[1]))
    if (!account) fail(404, '档案不存在')
    const route = accountPath[2] ?? ''
    if (!route && method === 'GET') return ok(account.identity)
    if (!route && method === 'PATCH') {
      if (Object.keys(body).some(key => !['name', 'enabled', 'auto_start'].includes(key))) fail(422, '字段不可修改')
      if (!isAdmin && ('auto_start' in body || 'enabled' in body)) fail(403, '只有管理员可修改运行策略')
      if ('name' in body) {
        const name = String(body.name ?? '').trim()
        if (!name || name.length > 100) fail(422, '无效档案名称')
        account.identity.name = name
      }
      if (typeof body.enabled === 'boolean') account.identity.enabled = body.enabled
      if (typeof body.auto_start === 'boolean') account.identity.auto_start = body.auto_start
      if (!account.identity.enabled) stop(account)
      return ok(account.identity)
    }
    if (!route && method === 'DELETE' && isAdmin) {
      stop(account)
      account.identity.deleted_at = now()
      account.identity.enabled = false
      const owner = users.find(row => row.id === account.identity.owner_user_id)!
      owner.is_active = false
      revoke(owner)
      return ok({ deleted: true })
    }
    if (route === '/status' && method === 'GET') return ok(status(account))
    if (route === '/events' && method === 'GET') return ok(account.events.slice(0, limit))
    if (route === '/logs' && method === 'GET') return ok(botLogs.filter(row =>
      row.account_id === account.identity.id && (!qq || row.qq === qq)).slice(0, limit))
    if (route === '/operations' && method === 'GET') return ok(account.operations.slice(0, limit))
    if (route === '/operations' && method === 'POST') return runOperation(account, body)
    const operationPath = /^\/operations\/([^/]+)(\/cancel)?$/.exec(route)
    if (operationPath) {
      const operation = account.operations.find(row => row.operation_id === operationPath[1])
      if (!operation) fail(404, '操作不存在')
      if (method === 'GET' && !operationPath[2]) return ok(operation)
      if (method === 'POST' && operationPath[2]) {
        if (operation.state === 'running') operation.state = 'cancelled'
        return ok({ operation_id: operation.operation_id, cancelled: operation.state === 'cancelled' })
      }
    }
    if (route === '/config/schema' && method === 'GET') return ok({ fields: [
      { name: 'self_qq', label: '挂机 QQ', type: 'qq', default: account.identity.login_qq, read_only: true },
      ...fields.map(field => field.type === 'secret' ? { ...field,
        secret_status: readConfig(account).secret_status.access_token } : field),
    ] })
    if (route === '/config' && method === 'GET') return ok(readConfig(account))
    if (route === '/config' && method === 'PUT') {
      checkVersion(body, account.version)
      const values = body.values as Body
      if (!values || Object.keys(values).some(key => !fields.some(field => field.name === key))) fail(422, '字段不可修改')
      if ('ws_url' in values && !validWebSocketAddress(values.ws_url)) fail(422, 'WebSocket 地址无效或包含凭据')
      for (const [key, value] of Object.entries(values)) {
        if (key === 'access_token') account.accessConfigured = Boolean(value)
        else account.config[key] = value
      }
      account.version++
      addEvent(account, 'config', '挂机配置已保存')
      return ok(readConfig(account))
    }
    const listName = route.startsWith('/lists/') ? route.slice(7) : ''
    if (listNames.includes(listName)) {
      if (method === 'GET') return ok(account.lists[listName])
      if (method === 'PUT') {
        checkVersion(body, account.version)
        if (!Array.isArray(body.items)) fail(422, '名单必须是数组')
        account.lists[listName] = body.items
        return ok({ version: ++account.version })
      }
    }
    if (route === '/captcha' && method === 'GET') return ok({ ...account.captcha,
      version: account.version, ...availability(account) })
    if (route === '/captcha' && method === 'PUT') {
      checkVersion(body, account.version)
      const mode = body.provider_mode
      if (mode !== 'default' && mode !== 'custom') fail(422, '未知服务来源')
      if (body.enabled && !availability(account)[mode === 'default' ? 'default_available' : 'custom_available']) {
        fail(422, '启用验证码 AI 前请配置至少一个可用 Provider')
      }
      account.captcha = { provider_mode: mode, enabled: Boolean(body.enabled),
        timeout_seconds: Number(body.timeout_seconds), confidence_threshold: Number(body.confidence_threshold),
        click_action: String(body.click_action) }
      return ok({ version: ++account.version })
    }
    if (route === '/providers' && method === 'GET') return ok(account.providers)
    if (route === '/providers' && method === 'PUT') {
      checkVersion(body, account.version)
      account.providers = replaceProviders(body, account.providers)
      return ok({ version: ++account.version, providers: account.providers, reload: [], ...availability(account) })
    }
  }
  if (!isAdmin) fail(404, '资源不存在')
  if (path === '/admin/users' && method === 'GET') return ok(users.map(row => ({ ...userPublic(row),
    account: visible.find(account => account.identity.owner_user_id === row.id)?.identity ?? null })))
  if (path === '/admin/users' && method === 'POST') {
    const username = String(body.username ?? '').trim()
    const role = body.role
    if (!/^[\w.-]{3,64}$/.test(username) || password.length < 8 || users.some(row => row.username === username)
        || (role !== 'admin' && role !== 'owner')) fail(422, '用户名、临时密码或角色无效')
    const loginQq = String(body.login_qq ?? '').trim()
    const botName = String(body.bot_name ?? '').trim()
    const initial = body.initial_config as Body | undefined
    if (role === 'owner' && (!/^\d{1,16}$/.test(loginQq) || !botName || botName.length > 100
        || accounts.some(item => !item.identity.deleted_at && item.identity.login_qq === loginQq)
        || !validWebSocketAddress(initial?.ws_url) || !/^[1-9]\d*$/.test(String(initial?.group_id)))) {
      fail(422, '请填写有效且未绑定的挂机 QQ、名称、连接地址和目标群')
    }
    const created = makeUser(username, role, password, true, true)
    const account = role === 'owner' ? makeAccount(created, botName, loginQq,
      { ws_url: initial!.ws_url, group_id: Number(initial!.group_id), access_token: initial!.access_token }) : null
    users.push(created)
    if (account) accounts.push(account)
    audit.unshift({ id: ++nextRecord, actor_user_id: user.id, account_id: account?.identity.id ?? null,
      event: account ? 'account.create' : 'user.create_admin', detail: '{}', created_at: now() })
    return ok({ user: userPublic(created), account: account?.identity ?? null })
  }
  const userPath = /^\/admin\/users\/(\d+)\/(active|password|revoke-sessions)$/.exec(path)
  if (userPath && method === 'POST') {
    const target = users.find(row => row.id === Number(userPath[1]))
    if (!target) fail(404, '用户不存在')
    if (userPath[2] === 'active') {
      if (typeof body.active !== 'boolean') fail(422, 'active 必须是布尔值')
      if (!body.active && target.role === 'admin' && users.filter(row => row.role === 'admin' && row.is_active).length === 1) {
        fail(422, '不能停用最后一个管理员')
      }
      target.is_active = body.active
      if (!target.is_active) revoke(target)
    } else if (userPath[2] === 'password') {
      if (password.length < 8) fail(422, '密码至少 8 位')
      target.password = password
      target.must_change_password = true
      revoke(target)
    } else revoke(target)
    return ok({})
  }
  if (path === '/admin/audit' && method === 'GET') return ok(audit.slice(0, limit))
  if (path === '/admin/logs/system' && method === 'GET') return ok(systemLogs.slice(0, limit))
  if (path === '/admin/logs/bots' && method === 'GET') return ok(botLogs.filter(row => !qq || row.qq === qq).slice(0, limit))
  if (path === '/admin/log-storage' && method === 'GET') return ok({ queued: 0, dropped: 0, failures: 0,
    disk_bytes: 8420, bot_log_path: system.values.bot_log_path, system_log_path: system.values.system_log_path })
  if (path === '/admin/system-settings' && method === 'GET') return ok({ version: system.version, values: system.values })
  if (path === '/admin/system-settings' && method === 'PUT') {
    checkVersion(body, system.version)
    Object.assign(system.values, body.values)
    return ok({ version: ++system.version, values: system.values })
  }
  if (path === '/captcha/providers' && method === 'GET') return ok(system.providers)
  if (path === '/captcha/providers' && (method === 'PUT' || method === 'DELETE')) {
    if (method === 'PUT') checkVersion(body, system.version)
    system.providers = method === 'PUT' ? replaceProviders(body, system.providers) : []
    return ok({ version: ++system.version, providers: system.providers, reload: [] })
  }
  return fail(404, 'API 路由不存在')
}
