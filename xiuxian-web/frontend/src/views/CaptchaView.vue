<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, ApiError, errorMessage } from '../api'
import { formatTime } from '../format'
import { useRuntime } from '../stores/runtime'

interface Provider {
  id?: number
  name: string
  base_url: string
  model: string
  enabled: boolean
  api_key_configured?: boolean
  api_key_masked?: string
  api_key: string
}

const runtime = useRuntime()
const busy = ref(false)
const error = ref('')
const mainVersion = ref(0)
const captchaVersion = ref(0)
const providersVersion = ref(0)
const mainValues = ref<Record<string, any>>({})
const settings = ref({ enabled: true, timeout: 60, confidence_threshold: 0.8, click_action: 'click_inline_keyboard_button' })
const providers = ref<Provider[]>([])
const pending = computed(() => !!runtime.status?.captcha_pending)
const captchaStatus = computed(() => runtime.status?.captcha)
const conflict = ref(false)

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  conflict.value = false
  try {
    const [main, captcha, list] = await Promise.all([
      api<{ version: number; values: Record<string, any> }>('/api/config/main'),
      api<{ version: number; values: typeof settings.value }>('/api/config/captcha/settings'),
      api<{ version: number; items: Omit<Provider, 'api_key'>[] }>('/api/config/lists/captcha-providers'),
    ])
    mainVersion.value = main.version
    mainValues.value = main.values
    captchaVersion.value = captcha.version
    settings.value = captcha.values
    providersVersion.value = list.version
    providers.value = list.items.map(item => ({ ...item, api_key: '' }))
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function addProvider() {
  providers.value.push({ name: '', base_url: '', model: '', enabled: true, api_key: '' })
}

async function saveSettings() {
  busy.value = true
  error.value = ''
  try {
    if (captchaVersion.value !== mainVersion.value) {
      conflict.value = true
      return
    }
    const previous = captchaVersion.value
    const captcha = await api<{ version: number }>('/api/config/captcha/settings', 'PUT', {
      version: previous, values: settings.value,
    })
    advanceVersion(previous, captcha.version)
    const main = await api<{ version: number }>('/api/config/main', 'PUT', {
      version: captcha.version,
      values: { captcha_notify_mode: mainValues.value.captcha_notify_mode },
    }).catch(cause => {
      throw new ApiError(cause instanceof ApiError ? cause.status : 500, 'notify_save_failed',
        '识别设置已保存，通知方式保存失败。' + errorMessage(cause), null)
    })
    advanceVersion(captcha.version, main.version)
    ElMessage.success('验证码设置已保存')
  } catch (cause) {
    conflict.value = cause instanceof ApiError && cause.status === 409
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function saveProviders() {
  busy.value = true
  error.value = ''
  try {
    const previous = providersVersion.value
    const result = await api<{ version: number }>('/api/config/lists/captcha-providers', 'PUT', {
      version: previous, items: providers.value,
    })
    advanceVersion(previous, result.version)
    const list = await api<{ version: number; items: Omit<Provider, 'api_key'>[] }>(
      '/api/config/lists/captcha-providers')
    providersVersion.value = list.version
    providers.value = list.items.map(item => ({ ...item, api_key: '' }))
    ElMessage.success('服务商列表已保存')
  } catch (cause) {
    conflict.value = cause instanceof ApiError && cause.status === 409
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function removeProvider(index: number) {
  providers.value.splice(index, 1)
}

function advanceVersion(previous: number, next: number) {
  for (const version of [mainVersion, captchaVersion, providersVersion]) {
    if (version.value === previous) version.value = next
  }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading">
      <div><p class="page-kicker">人工验证</p><h1>验证码</h1><p>配置 AI 识别服务，并查看当前验证状态。</p></div>
      <span class="status-chip" :class="pending ? 'is-warning' : 'is-calm'">
        <i></i>{{ pending ? '等待处理' : '无待处理验证码' }}
      </span>
    </div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <div v-if="conflict" class="notice notice-warning" role="status">
      配置版本已变化。当前输入仍保留，重新读取会替换本页草稿。
      <el-button link @click="load">重新读取</el-button>
    </div>
    <div v-if="pending" class="notice notice-warning">
      机器人正在等待验证。请前往 QQ 群处理验证码，通过后自动恢复任务。
    </div>
    <section class="content-panel" aria-label="验证码状态">
      <dl class="runtime-details">
        <div><dt>开始时间</dt><dd>{{ formatTime(captchaStatus?.started_at) }}</dd></div>
        <div><dt>到期时间</dt><dd>{{ formatTime(captchaStatus?.expires_at) }}</dd></div>
        <div><dt>最近通知原因</dt><dd>{{ captchaStatus?.last_reason ?? '—' }}</dd></div>
        <div><dt>通知接收人</dt><dd>{{ mainValues.admin_qq ? '已配置' : '未配置' }}</dd></div>
      </dl>
    </section>

    <section id="captcha-settings" class="content-panel">
      <div class="panel-heading"><div><h2>识别与通知</h2><p>识别失败会转入 QQ 人工处理。</p></div></div>
      <div class="field-grid">
        <div class="field-row"><div class="field-copy"><label>AI 识别</label><small>关闭后验证码直接交给人工处理。</small></div>
          <el-switch v-model="settings.enabled" /></div>
        <div class="field-row"><div class="field-copy"><label>通知方式</label><small>发送到群聊或管理员私聊。</small></div>
          <el-select v-model="mainValues.captcha_notify_mode">
            <el-option label="群聊并提醒管理员" value="group" /><el-option label="私聊管理员" value="private" />
          </el-select></div>
        <div class="field-row"><div class="field-copy"><label for="captcha-timeout">识别超时</label><small>秒</small></div>
          <el-input-number id="captcha-timeout" v-model="settings.timeout" :min="5" :max="600" /></div>
        <div class="field-row"><div class="field-copy"><label for="captcha-confidence">置信度阈值</label><small>识别结果的最低可信度</small></div>
          <el-input-number id="captcha-confidence" v-model="settings.confidence_threshold" :min="0.01" :max="1" :step="0.01" :precision="2" /></div>
        <div class="field-row field-wide"><div class="field-copy"><label for="click-action">按钮 action</label><small>由 OneBotButtonBridge 提供。</small></div>
          <el-input id="click-action" v-model="settings.click_action" /></div>
      </div>
      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :disabled="!captchaVersion || conflict"
                   :loading="busy" @click="saveSettings">保存验证码设置</el-button>
      </div>
    </section>

    <section id="captcha-providers" class="content-panel">
      <div class="panel-heading"><div><h2>AI 服务商</h2><p>密钥只显示脱敏状态。留空表示保留已存密钥。</p></div>
        <el-button @click="addProvider">添加服务商</el-button></div>
      <div v-if="!providers.length" class="empty-state">尚未配置服务商。</div>
      <div v-else class="provider-list">
        <article v-for="(provider, index) in providers" :key="provider.id ?? 'new-' + index" class="provider-row">
          <div class="provider-title">
            <strong>{{ provider.name || '新服务商' }}</strong>
            <el-switch v-model="provider.enabled" active-text="启用" />
            <el-button link type="danger" @click="removeProvider(index)">移除</el-button>
          </div>
          <div class="field-grid">
            <div class="field-row"><label :for="'provider-name-' + index">名称</label><el-input :id="'provider-name-' + index" v-model="provider.name" /></div>
            <div class="field-row"><label :for="'provider-model-' + index">模型</label><el-input :id="'provider-model-' + index" v-model="provider.model" /></div>
            <div class="field-row field-wide"><label :for="'provider-url-' + index">服务地址</label><el-input :id="'provider-url-' + index" v-model="provider.base_url" /></div>
            <div class="field-row field-wide"><label :for="'provider-key-' + index">API 密钥</label>
              <el-input :id="'provider-key-' + index" v-model="provider.api_key" type="password" show-password autocomplete="new-password"
                        :placeholder="provider.api_key_configured ? provider.api_key_masked : '请输入服务商密钥'" />
            </div>
          </div>
        </article>
      </div>
      <div class="panel-actions"><el-button class="primary-button" type="primary" :disabled="!providersVersion || conflict" :loading="busy"
                                            @click="saveProviders">保存服务商</el-button></div>
    </section>
  </section>
</template>
