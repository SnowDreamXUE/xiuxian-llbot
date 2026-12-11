<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, ApiError, errorMessage } from '../api'

interface Provider {
  name: string
  base_url: string
  model: string
  enabled: boolean
  api_key_configured?: boolean
  api_key: string
}

const busy = ref(false)
const error = ref('')
const version = ref(0)
const conflict = ref(false)
const values = reactive({
  bot_log_path: '', system_log_path: '', log_max_bytes: 10 * 1024 * 1024,
  log_backup_count: 5, log_retention_days: 30,
  log_max_total_bytes: 1024 * 1024 * 1024,
  provider_endpoint_allowlist: [] as string[],
})
const allowlistText = ref('')
const providers = ref<Provider[]>([])
const providerDraft = reactive({ name: '', base_url: '', model: '', api_key: '', enabled: true })
const providerIndex = ref(-1)
const providerDialog = ref(false)
const storage = ref({ queued: 0, dropped: 0, failures: 0, disk_bytes: 0,
  bot_log_path: '', system_log_path: '' })

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  conflict.value = false
  try {
    const [settings, providerRows, storageInfo] = await Promise.all([
      api<{ version: number; values: Partial<typeof values> }>('/api/admin/system-settings'),
      api<Omit<Provider, 'api_key'>[]>('/api/captcha/providers'),
      api<typeof storage.value>('/api/admin/log-storage'),
    ])
    version.value = settings.version
    Object.assign(values, settings.values)
    allowlistText.value = values.provider_endpoint_allowlist.join('\n')
    providers.value = providerRows.map(provider => ({ ...provider, api_key: '' }))
    storage.value = storageInfo
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function saveSettings() {
  busy.value = true
  error.value = ''
  const cleanAllowlist = [...new Set(allowlistText.value.split(/[\n,]/)
    .map(host => host.trim().toLowerCase()).filter(Boolean))]
  try {
    const result = await api<{ version: number }>('/api/admin/system-settings', 'PUT', {
      version: version.value,
      values: { ...values, provider_endpoint_allowlist: cleanAllowlist },
    })
    version.value = result.version
    values.provider_endpoint_allowlist = cleanAllowlist
    conflict.value = false
    ElMessage.success('系统设置已保存。日志路径与轮转策略在 Web 重启后生效。')
  } catch (cause) {
    conflict.value = cause instanceof ApiError && cause.status === 409
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function openProvider(index = -1) {
  providerIndex.value = index
  const item = index >= 0 ? providers.value[index] : null
  Object.assign(providerDraft, item
    ? { ...item, api_key: '' }
    : { name: '', base_url: '', model: '', api_key: '', enabled: true })
  providerDialog.value = true
}

function saveProviderDraft() {
  if (!providerDraft.name.trim() || !providerDraft.base_url.trim() || !providerDraft.model.trim()) {
    ElMessage.warning('名称、HTTPS 地址和模型不能为空')
    return
  }
  const row = { ...providerDraft, name: providerDraft.name.trim(),
    base_url: providerDraft.base_url.trim(), model: providerDraft.model.trim(),
    api_key: providerDraft.api_key.trim() }
  const original = providers.value[providerIndex.value]
  if (!row.api_key && (!original?.api_key_configured || row.name !== original.name
      || row.base_url !== original.base_url)) {
    ElMessage.warning('添加服务或修改名称、地址时，请输入 API 密钥')
    return
  }
  if (providerIndex.value >= 0) providers.value[providerIndex.value] = row
  else providers.value.push(row)
  providerDialog.value = false
}

async function removeProvider(index: number) {
  const provider = providers.value[index]
  try {
    await ElMessageBox.confirm(`移除系统默认服务「${provider.name}」？`, '移除默认服务', {
      confirmButtonText: '移除', cancelButtonText: '返回', type: 'warning',
    })
  } catch { return }
  providers.value.splice(index, 1)
}

async function saveProviders() {
  busy.value = true
  error.value = ''
  try {
    const result = await api<{ providers: Omit<Provider, 'api_key'>[]; version: number }>(
      '/api/captcha/providers', 'PUT', { providers: providers.value, version: version.value })
    providers.value = result.providers.map(provider => ({ ...provider, api_key: '' }))
    version.value = result.version
    ElMessage.success('系统默认服务已保存')
  } catch (cause) {
    conflict.value = cause instanceof ApiError && cause.status === 409
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function clearProviders() {
  try {
    await ElMessageBox.confirm('清空后，使用系统默认服务的挂机号将显示服务不可用。', '清空系统默认服务', {
      confirmButtonText: '清空', cancelButtonText: '保留', type: 'warning',
    })
  } catch { return }
  busy.value = true
  try {
    const result = await api<{ version: number }>('/api/captcha/providers', 'DELETE')
    providers.value = []
    version.value = result.version
    ElMessage.success('系统默认服务已清空')
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading"><div><p class="page-kicker">管理员</p><h1>系统设置</h1>
      <p>日志目录和轮转规则在 Web 服务重启后生效。</p></div></div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <div v-if="conflict" class="notice notice-warning">
      系统设置已被其他管理员更新。<el-button link @click="load">重新读取</el-button>
    </div>
    <section class="content-panel config-panel" :aria-busy="busy">
      <div class="panel-heading"><div><h2>日志保存</h2><p>Bot 日志按账号隔离，系统日志单独保存。</p></div></div>
      <div class="field-grid">
        <div class="field-row field-wide"><div class="field-copy"><label for="bot-log-path">Bot 日志目录</label></div>
          <el-input id="bot-log-path" v-model="values.bot_log_path" /></div>
        <div class="field-row field-wide"><div class="field-copy"><label for="system-log-path">系统日志目录</label></div>
          <el-input id="system-log-path" v-model="values.system_log_path" /></div>
        <div class="field-row"><div class="field-copy"><label for="max-bytes">单文件上限</label></div>
          <el-input-number id="max-bytes" v-model="values.log_max_bytes" :min="1024" :max="1073741824" :controls="false" /></div>
        <div class="field-row"><div class="field-copy"><label for="backup-count">轮转份数</label></div>
          <el-input-number id="backup-count" v-model="values.log_backup_count" :min="1" :max="100" :controls="false" /></div>
        <div class="field-row"><div class="field-copy"><label for="retention-days">保留天数</label></div>
          <el-input-number id="retention-days" v-model="values.log_retention_days" :min="1" :max="3650" :controls="false" /></div>
        <div class="field-row"><div class="field-copy"><label for="total-bytes">日志总空间上限</label></div>
          <el-input-number id="total-bytes" v-model="values.log_max_total_bytes" :min="1024" :max="1099511627776" :controls="false" /></div>
        <div class="field-row field-wide"><div class="field-copy"><label for="endpoint-hosts">允许的 AI 服务域名</label>
          <small>每行一个主机名。仅 HTTPS 且列入此表的服务地址可保存。</small></div>
          <el-input id="endpoint-hosts" v-model="allowlistText" type="textarea" :rows="4" /></div>
      </div>
      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :loading="busy" @click="saveSettings">保存系统设置</el-button>
      </div>
    </section>

    <section class="content-panel table-panel">
      <div class="panel-heading"><div><h2>系统默认 AI 服务</h2>
        <p>密钥只写入。修改服务地址时必须重新输入密钥。</p></div>
        <div class="panel-toolbar-actions">
          <el-button @click="openProvider()">添加服务</el-button>
          <el-button type="danger" plain :disabled="!providers.length" @click="clearProviders">清空默认服务</el-button>
        </div>
      </div>
      <el-table :data="providers" stripe empty-text="未配置系统默认服务。">
        <el-table-column prop="name" label="名称" min-width="130" />
        <el-table-column prop="model" label="模型" min-width="130" />
        <el-table-column prop="base_url" label="服务地址" min-width="220" show-overflow-tooltip />
        <el-table-column label="密钥" width="100"><template #default="{ row }">{{ row.api_key_configured ? '已设置' : '未设置' }}</template></el-table-column>
        <el-table-column label="操作" width="130"><template #default="{ $index }">
          <el-button link @click="openProvider($index)">编辑</el-button>
          <el-button link type="danger" @click="removeProvider($index)">移除</el-button>
        </template></el-table-column>
      </el-table>
      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :loading="busy" :disabled="!version || conflict" @click="saveProviders">保存默认服务</el-button>
      </div>
    </section>

    <section class="content-panel storage-status-panel">
      <div class="panel-heading"><div><h2>日志存储状态</h2><p>{{ storage.bot_log_path }} · {{ storage.system_log_path }}</p></div></div>
      <dl class="runtime-details">
        <div><dt>磁盘占用</dt><dd>{{ formatBytes(storage.disk_bytes) }}</dd></div>
        <div><dt>待写入</dt><dd>{{ storage.queued }}</dd></div>
        <div><dt>队列丢弃</dt><dd>{{ storage.dropped }}</dd></div>
        <div><dt>写入失败</dt><dd>{{ storage.failures }}</dd></div>
      </dl>
    </section>

    <el-dialog v-model="providerDialog" :title="providerIndex >= 0 ? '编辑默认服务' : '添加默认服务'" width="min(540px, 94vw)">
      <el-form class="dialog-form-grid" label-position="top">
        <el-form-item label="名称"><el-input v-model="providerDraft.name" /></el-form-item>
        <el-form-item label="模型"><el-input v-model="providerDraft.model" /></el-form-item>
        <el-form-item class="dialog-form-wide" label="HTTPS 服务地址"><el-input v-model="providerDraft.base_url" placeholder="https://api.example.com/v1" /></el-form-item>
        <el-form-item class="dialog-form-wide" label="API 密钥"><el-input v-model="providerDraft.api_key" type="password" show-password autocomplete="new-password"
          :placeholder="providerIndex >= 0 && providers[providerIndex]?.api_key_configured ? '留空保持当前密钥' : '输入 API 密钥'" /></el-form-item>
        <el-form-item class="dialog-form-switch" label="启用"><el-switch v-model="providerDraft.enabled" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="providerDialog = false">取消</el-button>
        <el-button type="primary" @click="saveProviderDraft">保存服务</el-button></template>
    </el-dialog>
  </section>
</template>
