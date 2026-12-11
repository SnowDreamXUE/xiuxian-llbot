<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElDialog, ElForm, ElFormItem, ElRadioButton, ElRadioGroup, ElTable, ElTableColumn } from 'element-plus'
import { ElMessage, ElMessageBox } from 'element-plus'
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

const providerDialog = ref(false)
const providerEditIndex = ref(-1)
const providerDialogTitle = computed(() => (providerEditIndex.value >= 0 ? '编辑服务商' : '添加服务商'))
const providerForm = ref<Provider>({ name: '', base_url: '', model: '', enabled: true, api_key: '' })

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

function openProviderCreate() {
  providerEditIndex.value = -1
  providerForm.value = { name: '', base_url: '', model: '', enabled: true, api_key: '' }
  providerDialog.value = true
}

function openProviderEdit(index: number) {
  providerEditIndex.value = index
  providerForm.value = { ...providers.value[index], api_key: '' }
  providerDialog.value = true
}

function confirmProviderDialog() {
  const form = providerForm.value
  const name = form.name.trim()
  const baseUrl = form.base_url.trim()
  if (!name) {
    ElMessage.warning('名称不能为空')
    return
  }
  if (!baseUrl) {
    ElMessage.warning('服务地址不能为空')
    return
  }
  const apiKey = form.api_key.trim()
  if (providerEditIndex.value >= 0) {
    const target = providers.value[providerEditIndex.value]
    Object.assign(target, { name, base_url: baseUrl, model: form.model.trim(), enabled: form.enabled })
    if (apiKey) target.api_key = apiKey
  } else {
    providers.value.push({ name, base_url: baseUrl, model: form.model.trim(), enabled: form.enabled, api_key: apiKey })
  }
  providerDialog.value = false
}

async function removeProvider(index: number) {
  const provider = providers.value[index]
  try {
    await ElMessageBox.confirm(
      '确定移除「' + (provider.name || '未命名服务商') + '」？移除后需保存服务商列表才会生效。',
      '移除服务商', { confirmButtonText: '移除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch { return }
  providers.value.splice(index, 1)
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
    <section v-if="pending || captchaStatus?.last_reason" class="content-panel" aria-label="验证码状态">
      <dl class="runtime-details captcha-details">
        <div><dt>开始时间</dt><dd>{{ formatTime(captchaStatus?.started_at) }}</dd></div>
        <div><dt>到期时间</dt><dd>{{ formatTime(captchaStatus?.expires_at) }}</dd></div>
        <div><dt>最近通知原因</dt><dd>{{ captchaStatus?.last_reason ?? '—' }}</dd></div>
      </dl>
    </section>

    <section id="captcha-settings" class="content-panel">
      <div class="panel-heading"><div><h2>识别与通知</h2><p>识别失败会转入 QQ 人工处理。</p></div></div>
      <div class="field-grid">
        <div class="field-row field-switch"><div class="field-copy"><label for="captcha-enabled">AI 识别</label><small>关闭后验证码直接交给人工处理。</small></div>
          <el-switch id="captcha-enabled" v-model="settings.enabled" /></div>
        <div class="field-row"><div class="field-copy"><label id="captcha-notify-label">通知方式</label><small>{{ mainValues.admin_qq ? '通知已配置的管理员。' : '请先在高级设置中填写管理员 QQ。' }}</small></div>
          <el-radio-group v-model="mainValues.captcha_notify_mode" aria-labelledby="captcha-notify-label" class="segmented-control">
            <el-radio-button value="group">群聊提醒</el-radio-button>
            <el-radio-button value="private">私聊管理员</el-radio-button>
          </el-radio-group></div>
        <div class="field-row"><div class="field-copy"><label for="captcha-timeout">识别超时</label><small>秒</small></div>
          <el-input-number id="captcha-timeout" v-model="settings.timeout" :min="5" :max="600" :controls="false" /></div>
        <div class="field-row"><div class="field-copy"><label for="captcha-confidence">置信度阈值</label><small>识别结果的最低可信度</small></div>
          <el-input-number id="captcha-confidence" v-model="settings.confidence_threshold" :min="0.01" :max="1" :step="0.01" :precision="2" :controls="false" /></div>
        <div class="field-row field-wide"><div class="field-copy"><label for="click-action">按钮 action</label><small>由 OneBotButtonBridge 提供。</small></div>
          <el-input id="click-action" v-model="settings.click_action" /></div>
      </div>
      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :disabled="!captchaVersion || conflict"
                   :loading="busy" @click="saveSettings">保存验证码设置</el-button>
      </div>
    </section>

    <section id="captcha-providers" class="content-panel table-panel">
      <div class="panel-heading"><div><h2>AI 服务商</h2><p>密钥只显示脱敏状态。留空表示保留已存密钥。</p></div>
        <el-button @click="openProviderCreate">添加服务商</el-button></div>
      <el-table :data="providers" stripe empty-text="尚未配置服务商。">
        <el-table-column label="名称" min-width="150">
          <template #default="{ row }">{{ row.name || '未命名' }}</template>
        </el-table-column>
        <el-table-column label="模型" min-width="130">
          <template #default="{ row }">{{ row.model || '—' }}</template>
        </el-table-column>
        <el-table-column label="服务地址" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">{{ row.base_url || '—' }}</template>
        </el-table-column>
        <el-table-column label="API 密钥" width="140">
          <template #default="{ row }">
            <span v-if="row.api_key_configured">{{ row.api_key_masked }}</span>
            <span v-else class="muted">未配置</span>
          </template>
        </el-table-column>
        <el-table-column label="启用" width="100">
          <template #default="{ row }">
            <span class="status-chip" :class="row.enabled ? 'is-calm' : 'is-warning'">
              <i></i>{{ row.enabled ? '已启用' : '已停用' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" min-width="120">
          <template #default="{ $index }">
            <div class="table-actions">
              <el-button link @click="openProviderEdit($index)">编辑</el-button>
              <el-button link type="danger" @click="removeProvider($index)">移除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
      <div class="panel-actions"><el-button class="primary-button" type="primary" :disabled="!providersVersion || conflict" :loading="busy"
                                            @click="saveProviders">保存服务商</el-button></div>
    </section>

    <el-dialog v-model="providerDialog" :title="providerDialogTitle" width="min(480px, 92vw)">
      <el-form class="dialog-form-grid" label-position="top" @submit.prevent="confirmProviderDialog">
        <el-form-item label="名称"><el-input v-model="providerForm.name" /></el-form-item>
        <el-form-item label="模型"><el-input v-model="providerForm.model" placeholder="gpt-4o-mini" /></el-form-item>
        <el-form-item class="dialog-form-wide" label="服务地址"><el-input v-model="providerForm.base_url" placeholder="https://api.openai.com/v1" /></el-form-item>
        <el-form-item class="dialog-form-wide" label="API 密钥">
          <el-input v-model="providerForm.api_key" type="password" show-password autocomplete="new-password"
                    :placeholder="providerForm.api_key_configured ? providerForm.api_key_masked + '（留空保留）' : '请输入服务商密钥'" />
        </el-form-item>
        <el-form-item class="dialog-form-switch" label="启用"><el-switch v-model="providerForm.enabled" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="providerDialog = false">取消</el-button>
        <el-button type="primary" @click="confirmProviderDialog">{{ providerEditIndex >= 0 ? '保存修改' : '添加' }}</el-button>
      </template>
    </el-dialog>
  </section>
</template>
