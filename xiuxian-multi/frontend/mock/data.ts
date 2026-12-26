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
  { name: 'dual_cultivation', label: '双修默认开启', type: 'bool', default: false, apply_mode: 'hot-reload', desc: '启动时双修调度默认值；运行时可切换' },
  { name: 'dual_time', label: '双修时间', type: 'time', default: '07:30', apply_mode: 'hot-reload', desc: 'HH:MM（24 小时制）' },
  { name: 'auto_gift_enabled', label: '自动赠送灵石', type: 'bool', default: false, apply_mode: 'hot-reload', desc: '名单玩家 @挂机号 发送「接收码」时自动赠送满上限灵石' },
  { name: 'send_interval', label: '发送间隔（秒）', type: 'float', default: 2.0, min: 0.5, max: 60, apply_mode: 'hot-reload', desc: 'OneBot 消息限速' },
  { name: 'api_timeout', label: 'API 回执超时（秒）', type: 'float', default: 15, min: 3, max: 300, apply_mode: 'hot-reload', desc: 'OneBot API 等待回执' },
  { name: 'reply_timeout', label: '回复等待超时（秒）', type: 'float', default: 60, min: 10, max: 600, apply_mode: 'hot-reload', desc: '等待小小回复' },
  { name: 'reconnect_initial_seconds', label: '重连初始间隔（秒）', type: 'int', default: 5, min: 1, max: 600, apply_mode: 'hot-reload', desc: '断线重连指数退避初始值' },
  { name: 'reconnect_max_seconds', label: '重连最大间隔（秒）', type: 'int', default: 60, min: 1, max: 3600, apply_mode: 'hot-reload', desc: '断线重连指数退避上限' },
  { name: 'debug', label: '调试日志', type: 'bool', default: false, apply_mode: 'hot-reload', desc: '输出 DEBUG 级别日志' },
]

export const FEATURE_KEYS = ['checkin', 'pill', 'sect', 'bounty', 'realm', 'youlai', 'farm', 'beichuangong']
