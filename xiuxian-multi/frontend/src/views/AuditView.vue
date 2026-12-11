<script setup lang="ts">
import { ElPagination, ElTable, ElTableColumn } from 'element-plus'
import { onMounted, ref } from 'vue'
import { api, errorMessage } from '../api'
import { formatTime } from '../format'

interface AuditItem {
  id: number
  actor: string
  event: string
  target?: string
  result: string
  source_ip?: string
  detail?: string
  created_at: string
}
const items = ref<AuditItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 30
const eventFilter = ref('')
const resultFilter = ref('')
const error = ref('')
const busy = ref(false)

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  const query = new URLSearchParams({ page: String(page.value), page_size: String(pageSize) })
  if (eventFilter.value) query.set('event', eventFilter.value)
  if (resultFilter.value) query.set('result', resultFilter.value)
  try {
    const result = await api<{ items: AuditItem[]; total: number }>('/api/audit?' + query)
    items.value = result.items
    total.value = result.total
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
        <el-input v-model="eventFilter" placeholder="按事件筛选，如 config.save" clearable @keyup.enter="page = 1; load()" />
        <el-select v-model="resultFilter" clearable placeholder="全部结果" @change="page = 1; load()">
          <el-option label="成功" value="success" /><el-option label="失败" value="failure" />
          <el-option label="受理" value="accepted" /><el-option label="拒绝" value="rejected" />
        </el-select>
        <el-button @click="page = 1; load()">筛选</el-button>
      </div>
      <el-table :data="items" stripe :loading="busy" empty-text="没有匹配的记录">
        <el-table-column label="时间" min-width="170"><template #default="{ row }">{{ formatTime(row.created_at) }}</template></el-table-column>
        <el-table-column prop="actor" label="操作者" min-width="120" />
        <el-table-column prop="event" label="事件" min-width="150" />
        <el-table-column prop="target" label="对象" min-width="140" />
        <el-table-column prop="result" label="结果" width="105" />
        <el-table-column prop="source_ip" label="来源 IP" min-width="130" />
        <el-table-column label="详情" min-width="220"><template #default="{ row }"><code>{{ row.detail || '—' }}</code></template></el-table-column>
      </el-table>
      <div class="pagination-row">
        <span>共 {{ total }} 条</span>
        <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total"
                       layout="prev, pager, next" @current-change="load" />
      </div>
    </section>
  </section>
</template>
