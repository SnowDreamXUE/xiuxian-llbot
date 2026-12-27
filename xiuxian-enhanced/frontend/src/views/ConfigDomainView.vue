<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElRadioButton, ElRadioGroup, ElTimePicker } from 'element-plus'
import { api, ApiError, errorMessage } from '../api'
import { formatTime } from '../format'
import { featureState, useRuntime } from '../stores/runtime'

interface Field {
  name: string
  label: string
  type: string
  default: unknown
  desc?: string
  apply_mode?: string
  choices?: string[]
  min?: number
  max?: number
  secret_status?: { configured: boolean; masked: string }
}

const props = defineProps<{ domain: string }>()
const runtime = useRuntime()
const schema = ref<Field[]>([])
const values = ref<Record<string, any>>({})
const version = ref(0)
const busy = ref(false)
const error = ref('')
const saved = ref('')
const conflict = ref(false)
const secretDraft = ref('')
const clearSecret = ref(false)

const domains: Record<string, { title: string; summary: string; fields: string[]; features?: string[]; actions?: string[] }> = {
  tasks: {
    title: '控制日常', summary: '各项任务按北京时间排队，前一项结束后再执行。同一时间依次执行签到、丹药领取、悬赏令、宗门任务和探索。',
    fields: ['task_checkin_enabled', 'task_checkin_time', 'task_pill_enabled', 'task_pill_time',
      'task_bounty_enabled', 'task_bounty_time', 'assistant_bounty_strategy', 'task_sect_enabled', 'sect_task_mode', 'task_sect_time', 'daily_hour', 'default_state'],
    features: ['checkin', 'pill', 'bounty', 'sect'], actions: ['daily', 'nightly'],
  },
  cooldown: {
    title: '冷却与传功', summary: '根据「日常」面板的冷却信息安排游历、灵田收取和传功提醒。',
    fields: ['task_youlai_enabled', 'task_farm_enabled', 'task_beichuangong_enabled', 'master_qq'],
    features: ['youlai', 'farm', 'beichuangong'],
    actions: ['beichuangong-on', 'beichuangong-off'],
  },
  realm: {
    title: '秘境与秘域', summary: '选择自动探索类型，查看进度，或手动接管一次探索。',
    fields: ['task_realm_enabled', 'task_realm_time', 'realm_type', 'assistant_realm_priority', 'manual_secret_realm', 'manual_secret_realm_notice'],
    features: ['realm'], actions: ['explore'],
  },
  market: {
    title: '坊市监控', summary: '保存下次启动的默认值，运行时切换立即生效。',
    fields: ['market_monitor'], actions: ['market-on', 'market-off'],
  },
  connection: {
    title: '连接配置', summary: '配置 OneBot 正向 WebSocket 与目标群。连接身份更改会触发受控重连。',
    fields: ['ws_url', 'access_token', 'group_id', 'self_qq', 'bot_qq', 'assistant_qq'],
  },
  advanced: {
    title: '高级设置', summary: '连接节奏、通知对象和日志设置。',
    fields: ['bot_auto_start', 'admin_qq', 'assistant_wait_timeout', 'send_interval', 'api_timeout', 'reply_timeout',
      'reconnect_initial_seconds', 'reconnect_max_seconds', 'debug', 'log_file', 'log_backup_days'],
  },
}

const page = computed(() => domains[props.domain] ?? domains.tasks)
const selectedFields = computed(() => page.value.fields
  .flatMap(name => schema.value.filter(field => field.name === name)))
const usesSegments = (field: Field) => field.type !== 'priority' && (field.choices?.length ?? 0) > 0
  && (field.choices?.length ?? 0) + Number(field.type === 'enum_nullable') <= 3
const runtimeValue = computed(() => {
  if (props.domain === 'market') return runtime.status?.runtime_switches.market_monitor
  if (props.domain === 'cooldown') return runtime.status?.runtime_switches.beichuangong
  return undefined
})
const runtimeLabel = computed(() => props.domain === 'market' ? '坊市监控'
  : props.domain === 'cooldown' ? '被传功提醒' : '')
// 开关对（xxx-on/off）收敛为面板标题的运行开关，只留流程类操作在页脚
const flowActions = computed(() => (page.value.actions ?? [])
  .filter(action => !action.endsWith('-on') && !action.endsWith('-off')))
const panel = computed(() => runtime.status?.daily_panel)
const applyLabel = (mode?: string) => ({
  'controlled-reconnect': '保存后受控重连',
  'web-restart': 'Web 服务重启后生效',
  'next-web-start': '下次 Web 启动时生效',
  'hot-reload': '保存后热生效',
}[mode ?? 'hot-reload'] ?? '保存后生效')
onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  conflict.value = false
  try {
    const [schemaResult, configResult] = await Promise.all([
      api<{ fields: Field[] }>('/api/schema'),
      api<{ version: number; values: Record<string, any> }>('/api/config/main'),
    ])
    schema.value = schemaResult.fields
    values.value = configResult.values
    version.value = configResult.version
    secretDraft.value = ''
    clearSecret.value = false
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function save() {
  busy.value = true
  error.value = ''
  saved.value = ''
  const changed: Record<string, unknown> = {}
  for (const field of selectedFields.value) {
    if (field.type === 'secret') {
      if (clearSecret.value) changed[field.name] = null
      else if (secretDraft.value) changed[field.name] = secretDraft.value
      continue
    }
    changed[field.name] = values.value[field.name]
  }
  try {
    const result = await api<{ version: number; application: { applied?: boolean; reason?: string; error?: string } }>(
      '/api/config/main', 'PUT', { version: version.value, values: changed })
    version.value = result.version
    saved.value = result.application?.applied
      ? '配置已保存并应用'
      : result.application?.error
        ? '配置已保存，但运行时应用失败：' + result.application.error
        : result.application?.reason
          ? '配置已保存，' + result.application.reason
          : '配置已保存'
    await load()
    ElMessage.success(saved.value)
  } catch (cause) {
    error.value = errorMessage(cause)
    conflict.value = cause instanceof ApiError && cause.status === 409
  } finally {
    busy.value = false
  }
}

async function run(action: string, feature = false) {
  busy.value = true
  error.value = ''
  try {
    const accepted = await runtime.submit(action, feature)
    if (accepted.operation_id) {
      const result = await runtime.waitFor(accepted.operation_id)
      if (result.status === 'success') {
        ElMessage.success(result.result?.message ?? runtime.labelFor(result.task) + '已完成')
      }
      else ElMessage.warning(result.error || '操作未完成')
    } else {
      ElMessage.success(typeof accepted.result === 'string' ? accepted.result : '操作已完成')
    }
  } catch (cause) {
    error.value = errorMessage(cause)
    ElMessage.error(error.value)
  } finally {
    busy.value = false
  }
}

function toggleRuntime(value: string | number | boolean) {
  const prefix = props.domain === 'market' ? 'market' : 'beichuangong'
  void run(prefix + (value ? '-on' : '-off'))
}

function movePriority(name: string, index: number, delta: number) {
  const current = Array.isArray(values.value[name]) ? [...values.value[name]] : []
  const target = index + delta
  if (target < 0 || target >= current.length) return
  const [item] = current.splice(index, 1)
  current.splice(target, 0, item)
  values.value[name] = current
}

function operationLabel(action: string) {
  return ({ daily: '检查日常', nightly: '运行晚间查漏', explore: '开始探索',
    'market-on': '开启坊市监控', 'market-off': '关闭坊市监控',
    'dual-on': '开启双修', 'dual-off': '关闭双修',
    'beichuangong-on': '开启传功提醒', 'beichuangong-off': '关闭传功提醒' } as Record<string, string>)[action] ?? action
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading">
      <div><p class="page-kicker">功能设置</p><h1>{{ page.title }}</h1><p>{{ page.summary }}</p></div>
      <span v-if="version" class="version-chip">配置版本 {{ version }}</span>
    </div>

    <div v-if="domain === 'market' || domain === 'cooldown'" class="notice">
      <template v-if="domain === 'market'">
        也可在目标群发送「/开启监控」或「/关闭监控」切换运行状态。
      </template>
      <template v-else>
        也可在目标群发送「/开启传功提醒」或「/关闭传功提醒」切换运行状态。
      </template>
      仅高级设置中配置的管理员 QQ 可用。
    </div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <div v-if="saved" class="notice notice-success" role="status">{{ saved }}</div>
    <div v-if="conflict" class="notice notice-warning" role="status">
      当前输入仍保留，重新读取会替换本页草稿。
      <el-button link @click="load">重新读取</el-button>
    </div>

    <section class="content-panel config-panel" :aria-busy="busy">
      <div class="panel-heading"><div><h2>配置</h2><p>保存后应用本页设置。</p></div></div>
      <div v-if="busy && !schema.length" class="empty-state">正在读取配置…</div>
      <div v-else class="field-grid">
        <template v-for="field in selectedFields" :key="field.name">
          <div class="field-row" :class="{
            'field-wide': field.type === 'secret' || ['ws_url', 'log_file'].includes(field.name),
            'field-switch': field.type === 'bool',
          }">
            <div class="field-copy">
              <label :id="'label-' + field.name" :for="usesSegments(field) ? undefined : 'field-' + field.name">
                {{ field.name === 'default_state' ? '任务完成后的角色状态' : field.label }}
              </label>
              <small v-if="field.name === 'realm_type'">秘境与秘域共享每日探索次数。</small>
              <small v-else-if="field.desc">{{ field.desc }}</small>
              <small v-if="field.apply_mode && field.apply_mode !== 'hot-reload'" class="apply-label">{{ applyLabel(field.apply_mode) }}</small>
            </div>
            <div class="field-control">
              <el-switch v-if="field.type === 'bool'" :id="'field-' + field.name"
                         v-model="values[field.name]" />
              <div v-else-if="field.type === 'priority'" class="priority-list">
                <div v-for="(choice, index) in (values[field.name] ?? field.choices ?? [])"
                     :key="choice" class="priority-item">
                  <span class="priority-index">{{ Number(index) + 1 }}</span>
                  <span>{{ choice }}</span>
                  <span class="priority-actions">
                    <el-button text size="small" :disabled="Number(index) === 0"
                               @click="movePriority(field.name, Number(index), -1)">上移</el-button>
                    <el-button text size="small"
                               :disabled="Number(index) === (values[field.name]?.length ?? 1) - 1"
                               @click="movePriority(field.name, Number(index), 1)">下移</el-button>
                  </span>
                </div>
              </div>
              <el-radio-group v-else-if="usesSegments(field)"
                              :model-value="values[field.name] ?? ''"
                              :aria-labelledby="'label-' + field.name"
                              @update:model-value="values[field.name] = $event === '' ? null : $event"
                              class="segmented-control">
                <el-radio-button v-for="choice in field.choices" :key="choice" :value="choice">
                  {{ choice }}
                </el-radio-button>
                <el-radio-button v-if="field.type === 'enum_nullable'" value="">不自动</el-radio-button>
              </el-radio-group>
              <el-select v-else-if="field.choices" :id="'field-' + field.name"
                         v-model="values[field.name]" :clearable="field.type === 'enum_nullable'"
                         placeholder="不自动" class="control-input">
                <el-option v-for="choice in field.choices" :key="choice"
                           :label="choice" :value="choice" />
              </el-select>
              <div v-else-if="field.type === 'secret'" class="secret-field">
                <el-input :id="'field-' + field.name" v-model="secretDraft" type="password" show-password
                          :disabled="clearSecret" autocomplete="new-password"
                          :placeholder="field.secret_status?.configured ? field.secret_status.masked : '尚未设置'" />
                <el-button v-if="field.secret_status?.configured" text type="danger"
                           @click="clearSecret = !clearSecret">{{ clearSecret ? '取消清除' : '清除令牌' }}</el-button>
                <small v-if="clearSecret">保存后会清除已保存的令牌。</small>
              </div>
              <el-input-number v-else-if="['int', 'float'].includes(field.type) && field.name !== 'group_id'"
                               :id="'field-' + field.name" v-model="values[field.name]"
                               :min="field.min" :max="field.max" :controls="false" />
              <el-time-picker v-else-if="field.type === 'time_nullable'" :id="'field-' + field.name"
                              v-model="values[field.name]" format="HH:mm" value-format="HH:mm"
                              :placeholder="String(values.daily_hour ?? 8).padStart(2, '0') + ':00（默认）'"
                              class="control-input" />
              <el-input v-else :id="'field-' + field.name" v-model="values[field.name]"
                        :inputmode="field.type.startsWith('qq') || field.name === 'group_id' ? 'numeric' : undefined"
                        :type="field.name.includes('password') ? 'password' : 'text'" class="control-input" />
            </div>
          </div>
        </template>
      </div>
      <div class="panel-actions">
        <span v-if="domain === 'advanced'">日志路径和保留天数在 Web 服务重启后生效。</span>
        <el-button class="primary-button" type="primary" :disabled="!version || conflict"
                   :loading="busy" @click="save">保存配置</el-button>
      </div>
    </section>

    <section v-if="page.features?.length || flowActions.length" class="content-panel action-panel">
      <div class="panel-heading"><div><h2>运行操作</h2><p>单项任务会先读取最新面板状态。</p></div>
        <span v-if="runtimeLabel" class="runtime-state-line">
          <span>当前{{ runtimeLabel }}{{ runtimeValue === undefined ? '状态未知' : runtimeValue ? '已开启' : '已关闭' }}</span>
          <el-switch :model-value="!!runtimeValue" :disabled="!runtime.status?.online || runtimeValue === undefined"
                     @change="toggleRuntime" />
        </span>
      </div>
      <p v-if="domain === 'realm' && runtime.status?.secret_realm_active">探索或手动接管正在执行。</p>
      <div v-if="page.features?.length" class="feature-list">
        <div v-for="feature in page.features" :key="feature"
             class="feature-line" :class="{ 'is-actionable': domain !== 'realm' }">
          <span class="feature-status-mark" :class="'state-' + panel?.features?.[feature]?.state"></span>
          <span class="feature-name">{{ runtime.labelFor(feature) }}</span>
          <small>{{ featureState(panel?.features?.[feature]) }}
            <template v-if="panel?.features?.[feature]?.cooldown_until">
              · 至 {{ formatTime(panel.features[feature].cooldown_until) }}
            </template>
            <template v-if="panel?.state === 'stale'"> · 快照已过期</template>
          </small>
          <el-button v-if="domain !== 'realm'" class="feature-run-button" size="small"
                     :loading="busy" :disabled="!runtime.status?.online || (domain === 'cooldown'
                       && (panel?.state !== 'fresh' || panel.features?.[feature]?.state !== 'ready'))"
                     :aria-label="'执行' + runtime.labelFor(feature)"
                     @click="run(feature, true)">执行</el-button>
        </div>
      </div>
      <div v-if="flowActions.length" class="flow-actions">
        <el-button v-for="(action, index) in flowActions" :key="action"
                   :class="{ 'primary-button': index === 0 }" :type="index === 0 ? 'primary' : undefined"
                   :loading="busy" :disabled="!runtime.status?.online"
                   @click="run(action)">{{ operationLabel(action) }}</el-button>
      </div>
    </section>
  </section>
</template>
