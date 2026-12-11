<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api'
import { useRuntime } from '../stores/runtime'

const runtime = useRuntime()
const busy = ref(false)
const latest = ref('')

async function start() {
  busy.value = true
  latest.value = ''
  try {
    const accepted = await runtime.submit('herb')
    if (!accepted.operation_id) return
    const record = await runtime.waitFor(accepted.operation_id)
    latest.value = record.result ?? '上架任务结束'
    if (record.status === 'success') ElMessage.success(latest.value)
    else ElMessage.warning(latest.value)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') return
    latest.value = errorMessage(error)
    ElMessage.error(latest.value)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading"><div><p class="page-kicker">手动操作</p><h1>药材上架</h1>
      <p>读取药材背包后按平均价格逐个上架，单次失败会留在结果中。</p></div></div>
    <section class="content-panel herb-panel">
      <div class="herb-emblem" aria-hidden="true"><span></span><span></span><span></span></div>
      <div class="herb-copy"><h2>准备上架药材</h2><p>开始后可以在总览查看操作状态与最终结果。</p>
        <p v-if="runtime.status?.herb_listing_active" class="status-inline">药材上架正在执行</p></div>
      <el-button class="primary-button" type="primary" :loading="busy || runtime.status?.herb_listing_active"
                 :disabled="!runtime.status?.online || !!runtime.status?.herb_listing_active" @click="start">开始上架</el-button>
    </section>
    <div class="notice">
      也可由管理员在目标群发送「/药材」启动。群聊和网页共用同一个上架任务，执行中重复触发会被拦截。
    </div>
    <div v-if="latest" class="notice" :class="latest.includes('失败') ? 'notice-warning' : 'notice-success'">{{ latest }}</div>
  </section>
</template>
