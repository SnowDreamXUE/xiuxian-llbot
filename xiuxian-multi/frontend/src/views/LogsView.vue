<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api, errorMessage } from '../api'
import { formatTime } from '../format'
import { useSession } from '../stores/session'

const props = defineProps<{ accountId?: string }>()
const session = useSession()
const isAccountLog = computed(() => !!props.accountId)
const rowHasAccount = computed(() => !systemLogMode.value && !isAccountLog.value)
const systemLogMode = ref(false)
const qqFilter = ref('')
const busy = ref(false)
const error = ref('')
const rows = ref<Array<Record<string, any>>>([])
let requestId = 0
const title = computed(() => systemLogMode.value ? '系统日志'
  : isAccountLog.value ? '挂机日志' : 'Bot 日志')

onMounted(load)
watch([() => props.accountId, systemLogMode], () => void load())

async function load() {
  const request = ++requestId
  busy.value = true
  error.value = ''
  rows.value = []
  let path: string
  if (systemLogMode.value) path = '/api/admin/logs/system?limit=300'
  else if (isAccountLog.value) path = `/api/accounts/${Number(props.accountId)}/logs?limit=300`
  else {
    const query = new URLSearchParams({ limit: '300' })
    if (qqFilter.value.trim()) query.set('qq', qqFilter.value.trim())
    path = `/api/admin/logs/bots?${query}`
  }
  try {
    const result = await api<typeof rows.value>(path)
    if (request === requestId) rows.value = result
  } catch (cause) {
    if (request === requestId) error.value = errorMessage(cause)
  } finally {
    if (request === requestId) busy.value = false
  }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading">
      <div><p class="page-kicker">运行记录</p><h1>{{ title }}</h1>
        <p>{{ isAccountLog ? '记录只属于当前挂机号。' : systemLogMode ? 'Web 服务与数据库的独立系统记录。' : '按挂机 QQ 查看各账号的 Bot 记录。' }}</p>
      </div>
      <el-switch v-if="session.user?.role === 'admin' && !isAccountLog"
                 v-model="systemLogMode" active-text="系统日志" inactive-text="Bot 日志" />
    </div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <section class="content-panel table-panel" :aria-busy="busy">
      <div v-if="!isAccountLog && !systemLogMode" class="table-toolbar">
        <el-input v-model="qqFilter" clearable placeholder="按挂机 QQ 筛选" @keyup.enter="load" />
        <el-button @click="load">筛选</el-button>
      </div>
      <el-table :data="rows" stripe empty-text="暂无日志记录">
        <el-table-column label="时间" min-width="175">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column v-if="rowHasAccount" label="档案 ID" width="105">
          <template #default="{ row }"><RouterLink :to="`/accounts/${row.account_id}/logs`">{{ row.account_id }}</RouterLink></template>
        </el-table-column>
        <el-table-column v-if="!systemLogMode" prop="qq" label="挂机 QQ" width="145" />
        <el-table-column prop="level" label="级别" width="105" />
        <el-table-column prop="message" label="内容" min-width="380" show-overflow-tooltip />
      </el-table>
    </section>
  </section>
</template>
