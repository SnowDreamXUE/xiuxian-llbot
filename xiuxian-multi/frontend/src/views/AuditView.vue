<script setup lang="ts">
import { ElPagination, ElTable, ElTableColumn } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { api, errorMessage } from '../api'
import { formatTime } from '../format'

interface AuditItem {
  id: number
  actor_user_id: number | null
  account_id: number | null
  event: string
  detail?: string
  created_at: string
}
const items = ref<AuditItem[]>([])
const page = ref(1)
const pageSize = 30
const eventFilter = ref('')
const filtered = computed(() => items.value.filter(row => row.event.includes(eventFilter.value.trim())))
const pageItems = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const error = ref('')
const busy = ref(false)

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  try {
    items.value = await api<AuditItem[]>('/api/admin/audit?limit=500')
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading"><div><p class="page-kicker">操作记录</p><h1>审计日志</h1><p>按时间倒序显示账号、配置和运行操作。</p></div></div>
    <div v-if="error" class="notice notice-error">{{ error }}</div>
    <section class="content-panel table-panel">
      <div class="table-toolbar">
        <el-input v-model="eventFilter" placeholder="按事件筛选，如 config.save" clearable @input="page = 1" />
        <el-button :loading="busy" @click="page = 1; load()">刷新</el-button>
      </div>
      <el-table :data="pageItems" stripe :aria-busy="busy" empty-text="没有匹配的记录">
        <el-table-column label="时间" min-width="170"><template #default="{ row }">{{ formatTime(row.created_at) }}</template></el-table-column>
        <el-table-column prop="actor_user_id" label="操作者 ID" min-width="120" />
        <el-table-column prop="event" label="事件" min-width="150" />
        <el-table-column prop="account_id" label="档案 ID" min-width="105" />
        <el-table-column label="详情" min-width="220"><template #default="{ row }"><code>{{ row.detail || '—' }}</code></template></el-table-column>
      </el-table>
      <div class="pagination-row">
        <span>共 {{ filtered.length }} 条</span>
        <el-pagination v-model:current-page="page" :page-size="pageSize" :total="filtered.length"
                       layout="prev, pager, next" />
      </div>
    </section>
  </section>
</template>
