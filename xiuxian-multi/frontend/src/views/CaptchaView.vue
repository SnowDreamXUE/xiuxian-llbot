<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, ApiError, errorMessage } from '../api'
import { useRuntime } from '../stores/runtime'

interface Provider {
  name: string
  base_url: string
  model: string
  enabled: boolean
  api_key_configured?: boolean
  api_key: string
}

const props = defineProps<{ accountId: string }>()
const accountPath = computed(() => `/api/accounts/${Number(props.accountId)}`)
const runtime = useRuntime()
const busy = ref(false)
const error = ref('')
const conflict = ref(false)
const version = ref(0)
const availability = ref({ default_available: false, custom_available: false })
type Availability = typeof availability.value
const settings = reactive({
  enabled: false,
  provider_mode: 'custom',
  timeout_seconds: 60,
  confidence_threshold: 0.8,
  click_action: 'click_inline_keyboard_button',
})
const providers = ref<Provider[]>([])
const providerDialog = ref(false)
const editIndex = ref(-1)
const providerForm = reactive({ name: '', base_url: '', model: '', api_key: '', enabled: true })
const pending = computed(() => !!runtime.status?.captcha_pending)
const captchaStatus = computed(() => runtime.status?.captcha)
const providerHelp = computed(() => settings.provider_mode === 'default'
  ? '使用管理员配置的系统默认服务。'
  : '仅供当前挂机号使用，服务地址须在系统 allowlist 中。')
const providerAvailable = computed(() => settings.provider_mode === 'default'
  ? availability.value.default_available : availability.value.custom_available)

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  conflict.value = false
  try {
    const result = await api<typeof settings & Availability & { version: number }>(`${accountPath.value}/captcha`)
    Object.assign(settings, {
      enabled: result.enabled,
      provider_mode: result.provider_mode,
      timeout_seconds: result.timeout_seconds,
      confidence_threshold: result.confidence_threshold,
      click_action: result.click_action,
    })
    version.value = result.version
    availability.value = { default_available: result.default_available, custom_available: result.custom_available }
    await loadProviders()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function loadProviders() {
  providers.value = (await api<Omit<Provider, 'api_key'>[]>(
    `${accountPath.value}/providers`)).map(provider => ({ ...provider, api_key: '' }))
}

async function saveSettings() {
  busy.value = true
  error.value = ''
  try {
    const result = await api<{ version: number }>(`${accountPath.value}/captcha`, 'PUT', {
      ...settings, version: version.value,
    })
    version.value = result.version
    conflict.value = false
    ElMessage.success('验证码设置已保存')
    await runtime.refresh()
  } catch (cause) {
    conflict.value = cause instanceof ApiError && cause.status === 409
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function openCreate() {
  editIndex.value = -1
  Object.assign(providerForm, { name: '', base_url: '', model: '', api_key: '', enabled: true })
  providerDialog.value = true
}

function openEdit(index: number) {
  editIndex.value = index
  const provider = providers.value[index]
  Object.assign(providerForm, { ...provider, api_key: '' })
  providerDialog.value = true
}

function saveProviderDraft() {
  const provider = { ...providerForm, name: providerForm.name.trim(),
    base_url: providerForm.base_url.trim(), model: providerForm.model.trim(),
    api_key: providerForm.api_key.trim() }
  if (!provider.name || !provider.base_url || !provider.model) {
    ElMessage.warning('名称、服务地址和模型不能为空')
    return
  }
  const original = providers.value[editIndex.value]
  if (!provider.api_key && (!original?.api_key_configured || provider.name !== original.name
      || provider.base_url !== original.base_url)) {
    ElMessage.warning('添加服务或修改名称、地址时，请输入 API 密钥')
    return
  }
  if (editIndex.value >= 0) providers.value[editIndex.value] = provider
  else providers.value.push(provider)
  providerDialog.value = false
}

async function removeProvider(index: number) {
  try {
    await ElMessageBox.confirm(`移除「${providers.value[index].name}」？`, '移除服务商', {
      confirmButtonText: '移除', cancelButtonText: '返回', type: 'warning',
    })
  } catch { return }
  providers.value.splice(index, 1)
}

async function saveProviders() {
  busy.value = true
  error.value = ''
  try {
    const result = await api<Availability & { providers: Omit<Provider, 'api_key'>[]; version: number }>(
      `${accountPath.value}/providers`, 'PUT', { providers: providers.value, version: version.value })
    providers.value = result.providers.map(provider => ({ ...provider, api_key: '' }))
    version.value = result.version
    availability.value = { default_available: result.default_available, custom_available: result.custom_available }
    ElMessage.success('当前挂机号的服务商已保存')
    await runtime.refresh()
  } catch (cause) {
    conflict.value = cause instanceof ApiError && cause.status === 409
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading">
      <div><p class="page-kicker">人工验证</p><h1>验证码与 AI</h1>
        <p>识别不可用或失败时，验证会转交 QQ 人工处理。</p></div>
      <span class="status-chip" :class="pending ? 'is-warning' : 'is-calm'">
        <i></i>{{ pending ? '等待处理' : '无待处理验证码' }}
      </span>
    </div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <div v-if="conflict" class="notice notice-warning" role="status">
      配置已被其他操作更新，当前输入保留。<el-button link @click="load">重新读取</el-button>
    </div>
    <div v-if="pending" class="notice notice-warning">
      机器人正在等待验证。完成 QQ 验证后，任务会自动继续。
    </div>

    <section v-if="pending || captchaStatus?.last_reason" class="content-panel" aria-label="验证码状态">
      <dl class="runtime-details">
        <div><dt>开始时间</dt><dd>{{ captchaStatus?.started_at ?? '—' }}</dd></div>
        <div><dt>到期时间</dt><dd>{{ captchaStatus?.expires_at ?? '—' }}</dd></div>
        <div><dt>最近原因</dt><dd>{{ captchaStatus?.last_reason ?? '—' }}</dd></div>
      </dl>
    </section>

    <section class="content-panel config-panel">
      <div class="panel-heading"><div><h2>识别设置</h2><p>{{ providerHelp }}</p></div></div>
      <div v-if="version && !providerAvailable" class="notice notice-warning">
        当前来源没有可用服务，验证码将由 QQ 人工处理。
      </div>
      <div class="field-grid">
        <div class="field-row field-switch">
          <div class="field-copy"><label for="captcha-enabled">启用 AI 识别</label>
            <small>关闭后直接通知人工处理。</small></div>
          <el-switch id="captcha-enabled" v-model="settings.enabled" />
        </div>
        <div class="field-row">
          <div class="field-copy"><label for="provider-mode">服务来源</label>
            <small>系统默认由管理员维护，自有服务仅供本挂机号使用。</small></div>
          <el-select id="provider-mode" v-model="settings.provider_mode">
            <el-option label="本账号自有服务" value="custom" />
            <el-option label="管理员默认服务" value="default" />
          </el-select>
        </div>
        <div class="field-row">
          <div class="field-copy"><label for="captcha-timeout">识别超时</label><small>秒</small></div>
          <el-input-number id="captcha-timeout" v-model="settings.timeout_seconds" :min="5" :max="600" :controls="false" />
        </div>
        <div class="field-row">
          <div class="field-copy"><label for="captcha-confidence">置信度阈值</label><small>超过此阈值才自动点击。</small></div>
          <el-input-number id="captcha-confidence" v-model="settings.confidence_threshold" :min="0.01" :max="1" :step="0.01" :precision="2" :controls="false" />
        </div>
        <div class="field-row field-wide">
          <div class="field-copy"><label for="click-action">按钮 action</label><small>由 OneBotButtonBridge 提供。</small></div>
          <el-input id="click-action" v-model="settings.click_action" />
        </div>
      </div>
      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :loading="busy" @click="saveSettings">保存验证码设置</el-button>
      </div>
    </section>

    <section v-if="settings.provider_mode === 'custom'" class="content-panel table-panel">
      <div class="panel-heading"><div><h2>本账号服务商</h2>
        <p>密钥只写入，不会再次显示。修改服务地址时需要重新填写密钥。</p></div>
        <el-button @click="openCreate">添加服务商</el-button></div>
      <el-table :data="providers" stripe empty-text="尚未添加本账号的 AI 服务商。">
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column prop="model" label="模型" min-width="130" />
        <el-table-column prop="base_url" label="服务地址" min-width="230" show-overflow-tooltip />
        <el-table-column label="密钥" width="110">
          <template #default="{ row }">{{ row.api_key_configured ? '已设置' : '未设置' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150">
          <template #default="{ $index }">
            <el-button link @click="openEdit($index)">编辑</el-button>
            <el-button link type="danger" @click="removeProvider($index)">移除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :loading="busy" @click="saveProviders">保存服务商</el-button>
      </div>
    </section>

    <el-dialog v-model="providerDialog" :title="editIndex >= 0 ? '编辑服务商' : '添加服务商'" width="min(540px, 94vw)">
      <el-form class="dialog-form-grid" label-position="top">
        <el-form-item label="名称"><el-input v-model="providerForm.name" /></el-form-item>
        <el-form-item label="模型"><el-input v-model="providerForm.model" /></el-form-item>
        <el-form-item class="dialog-form-wide" label="HTTPS 服务地址"><el-input v-model="providerForm.base_url" placeholder="https://api.example.com/v1" /></el-form-item>
        <el-form-item class="dialog-form-wide" label="API 密钥">
          <el-input v-model="providerForm.api_key" type="password" show-password autocomplete="new-password"
                    :placeholder="editIndex >= 0 && providers[editIndex]?.api_key_configured ? '留空保持当前密钥' : '输入 API 密钥'" />
        </el-form-item>
        <el-form-item class="dialog-form-switch" label="启用"><el-switch v-model="providerForm.enabled" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="providerDialog = false">取消</el-button>
        <el-button type="primary" @click="saveProviderDraft">保存服务商</el-button>
      </template>
    </el-dialog>
  </section>
</template>
