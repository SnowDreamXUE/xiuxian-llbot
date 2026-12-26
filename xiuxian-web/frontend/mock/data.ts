// Mock 模式静态种子数据：与后端 app/services/config_schema.py 的 FIELD_DEFS
// 及各接口真实响应结构保持对齐，仅在 dev-server（node 侧）使用，不进入构建产物。

export interface SchemaField {
  name: string
  label: string
  type: string
  default: unknown
  desc?: string
  required?: boolean
  choices?: string[]
  min?: number
  max?: number
  apply_mode: string
}

export const SCHEMA_FIELDS: SchemaField[] = [
  { name: 'ws_url', label: 'WebSocket 地址', type: 'str', default: '', required: true, apply_mode: 'controlled-reconnect', desc: 'LLBot OneBot 11 正向 WebSocket 地址，如 ws://<服务器地址>:3001' },
  { name: 'access_token', label: '访问令牌', type: 'secret', default: '', apply_mode: 'controlled-reconnect', desc: 'LLBot 配置了 token 时填写；留空表示无 token' },
  { name: 'group_id', label: '修仙群群号', type: 'int', default: null, required: true, min: 1, apply_mode: 'controlled-reconnect', desc: '目标 QQ 群号' },
  { name: 'self_qq', label: '挂机号 QQ', type: 'qq', default: null, required: true, apply_mode: 'controlled-reconnect', desc: '启动时与登录号校对' },
  { name: 'bot_qq', label: '小小机器人 QQ', type: 'qq', default: null, apply_mode: 'hot-reload', desc: '用于过滤非小小消息；留空不过滤' },
  { name: 'admin_qq', label: '管理员 QQ', type: 'qq', default: null, apply_mode: 'hot-reload', desc: '验证码/坊市/药材通知接收人；留空则不发通知' },
  { name: 'captcha_notify_mode', label: '验证码通知方式', type: 'enum', default: 'group', choices: ['group', 'private'], apply_mode: 'hot-reload', desc: 'group 群聊 @管理员；private 私聊管理员' },
  { name: 'default_state', label: '默认状态', type: 'enum', default: '闭关', choices: ['闭关', '宗门闭关'], apply_mode: 'hot-reload', desc: '悬赏令、宗门任务及秘境或秘域探索结束后，空闲时进入的状态' },
  { name: 'realm_type', label: '自动探索类型', type: 'enum_nullable', default: '秘境', choices: ['秘境', '秘域'], apply_mode: 'hot-reload', desc: '秘境/秘域共享每日次数；空（NULL）表示不自动探索' },
  { name: 'manual_secret_realm', label: '手动秘域接管', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '接管群内手动「探索秘域」返回的地图面板' },
  { name: 'manual_secret_realm_notice', label: '接管提示', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '接管结果在群内 @ 触发者简短提示' },
  { name: 'master_qq', label: '师父 QQ', type: 'qq_nullable', default: null, apply_mode: 'hot-reload', desc: '拜师后被传功 @ 对象；空表示关闭传功提醒' },
  { name: 'task_checkin_enabled', label: '修仙签到', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '定时执行签到' },
  { name: 'task_pill_enabled', label: '宗门丹药领取', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '定时领取宗门丹药' },
  { name: 'task_sect_enabled', label: '宗门任务', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '定时执行宗门任务' },
  { name: 'sect_task_mode', label: '宗门任务模式', type: 'enum', default: '除魔令+宗门密令', choices: ['仅除魔令', '除魔令+宗门密令', '全部任务'], apply_mode: 'hot-reload', desc: '仅除魔令：只执行除魔令；除魔令+宗门密令：与旧版一致；全部任务：刷出什么做什么' },
  { name: 'task_bounty_enabled', label: '悬赏令', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '定时执行悬赏令' },
  { name: 'task_realm_enabled', label: '探索秘境/秘域', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '按设置的开始时间自动探索' },
  { name: 'task_youlai_enabled', label: '游历感悟', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '开启后按日常面板冷却状态执行或安排游历' },
  { name: 'task_farm_enabled', label: '灵田收取', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '开启后按日常面板或成熟推送收取灵田' },
  { name: 'task_beichuangong_enabled', label: '被传功提醒', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '配置师父 QQ 后，冷却剩余 12 小时以内开始倒计时' },
  { name: 'daily_hour', label: '日常检查小时', type: 'int', default: 8, min: 0, max: 23, apply_mode: 'hot-reload', desc: '北京时间整点检查日常和冷却，也是各任务留空时的开始时间' },
  ...Object.entries({
    checkin: '签到', pill: '丹药领取', bounty: '悬赏令', sect: '宗门任务', realm: '秘境/秘域',
  }).map(([key, label]) => ({
    name: `task_${key}_time`, label: label + '开始时间', type: 'time_nullable',
    default: null, desc: '北京时间，留空沿用日常检查时间', apply_mode: 'hot-reload',
  })),
  { name: 'market_monitor', label: '坊市监控默认开启', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '启动时的坊市监控默认值；运行时可由指令/网页切换' },
  { name: 'bot_auto_start', label: 'Web 启动时自动运行', type: 'bool', default: false, apply_mode: 'next-web-start', desc: 'Web 服务启动时自动启动机器人；连接配置不完整时启动会失败' },
  { name: 'dual_cultivation', label: '双修默认开启', type: 'bool', default: false, apply_mode: 'hot-reload', desc: '启动时双修调度默认值；运行时可切换' },
  { name: 'dual_time', label: '双修时间', type: 'time', default: '07:30', apply_mode: 'hot-reload', desc: 'HH:MM（24 小时制）' },
  { name: 'auto_gift_enabled', label: '自动赠送灵石', type: 'bool', default: false, apply_mode: 'hot-reload', desc: '名单玩家 @挂机号 发送「接收码」时自动赠送满上限灵石' },
  { name: 'send_interval', label: '发送间隔（秒）', type: 'float', default: 2.0, min: 0.5, max: 60, apply_mode: 'hot-reload', desc: 'OneBot 消息限速' },
  { name: 'api_timeout', label: 'API 回执超时（秒）', type: 'float', default: 15, min: 3, max: 300, apply_mode: 'hot-reload', desc: 'OneBot API 等待回执' },
  { name: 'reply_timeout', label: '回复等待超时（秒）', type: 'float', default: 60, min: 10, max: 600, apply_mode: 'hot-reload', desc: '等待小小回复' },
  { name: 'captcha_ai_enabled', label: '验证码 AI 总开关', type: 'bool', default: true, apply_mode: 'hot-reload', desc: '关闭后遇验证码直接转人工' },
  { name: 'captcha_click_action', label: '按钮点击 action', type: 'str', default: 'click_inline_keyboard_button', apply_mode: 'hot-reload', desc: 'OneBotButtonBridge 提供的原生回调按钮 action' },
  { name: 'reconnect_initial_seconds', label: '重连初始间隔（秒）', type: 'int', default: 5, min: 1, max: 600, apply_mode: 'hot-reload', desc: '断线重连指数退避初始值' },
  { name: 'reconnect_max_seconds', label: '重连最大间隔（秒）', type: 'int', default: 60, min: 1, max: 3600, apply_mode: 'hot-reload', desc: '断线重连指数退避上限' },
  { name: 'debug', label: '调试日志', type: 'bool', default: false, apply_mode: 'hot-reload', desc: '输出 DEBUG 级别日志' },
  { name: 'log_file', label: '日志文件路径', type: 'str', default: 'log/xiuxian.log', apply_mode: 'web-restart', desc: '相对项目根目录；部署类路径项由部署环境控制' },
  { name: 'log_backup_days', label: '日志保留天数', type: 'int', default: 30, min: 1, max: 3650, apply_mode: 'web-restart', desc: '每日切割后保留天数' },
]

export const SCHEMA_FIELD_NAMES = new Set(SCHEMA_FIELDS.map(field => field.name))

export const DEFAULT_MAIN_VALUES: Record<string, unknown> = {
  ws_url: 'ws://127.0.0.1:3001',
  group_id: 123456789,
  self_qq: 10001,
  bot_qq: 3889000000,
  admin_qq: 10000,
  captcha_notify_mode: 'group',
  default_state: '闭关',
  realm_type: '秘境',
  manual_secret_realm: true,
  manual_secret_realm_notice: true,
  master_qq: null,
  task_checkin_enabled: true,
  task_pill_enabled: true,
  task_sect_enabled: true,
  task_bounty_enabled: true,
  task_realm_enabled: true,
  task_youlai_enabled: true,
  task_farm_enabled: true,
  task_beichuangong_enabled: true,
  daily_hour: 8,
  task_checkin_time: null,
  task_pill_time: null,
  task_bounty_time: null,
  task_sect_time: null,
  task_realm_time: null,
  market_monitor: true,
  bot_auto_start: false,
  dual_cultivation: false,
  dual_time: '07:30',
  auto_gift_enabled: false,
  send_interval: 2.0,
  api_timeout: 15,
  reply_timeout: 60,
  captcha_ai_enabled: true,
  captcha_click_action: 'click_inline_keyboard_button',
  reconnect_initial_seconds: 5,
  reconnect_max_seconds: 60,
  debug: false,
  log_file: 'log/xiuxian.log',
  log_backup_days: 30,
}

export const FEATURE_KEYS = ['checkin', 'pill', 'sect', 'bounty', 'realm', 'youlai', 'farm', 'beichuangong']

export const ASYNC_ACTIONS = new Set(['start-bot', 'stop-bot', 'daily', 'nightly', 'explore', 'herb'])
export const IMMEDIATE_ACTIONS = new Set([
  'market-on', 'market-off', 'dual-on', 'dual-off',
  'beichuangong-on', 'beichuangong-off', 'reload-config',
])

export const LIST_KEYS = new Set(['dual-partners', 'gift-whitelist', 'custom-commands', 'captcha-providers'])

export const FEATURE_DONE_MESSAGES: Record<string, string> = {
  checkin: '签到成功，修为 +20',
  pill: '宗门丹药已领取',
  sect: '宗门任务已完成',
  bounty: '悬赏令已完成',
  realm: '探索完成，获得灵石 300',
  youlai: '游历感悟完成',
  farm: '灵田收取完成',
  beichuangong: '传功提醒已发送',
}

export const ASYNC_DONE_MESSAGES: Record<string, string> = {
  'start-bot': '机器人启动成功，OneBot 连接正常',
  'stop-bot': '机器人已停止',
  daily: '日常检查完成',
  nightly: '今日任务全部完成',
  herb: '上架完成：3 种药材 12 份，2 份流拍',
}

// explore 固定失败，便于开发错误提示 UI
export const EXPLORE_FAIL_MESSAGE = '今日秘境探索次数已用尽'

export const LIVE_EVENT_POOL = [
  { kind: 'market', summary: '坊市监控刷新完成，价格无波动' },
  { kind: 'farm', summary: '灵田收到成熟推送，已安排收取' },
  { kind: 'bot', summary: '心跳正常，消息链路延迟 120ms' },
  { kind: 'realm', summary: '秘境面板已采集，次数剩余 1' },
]
