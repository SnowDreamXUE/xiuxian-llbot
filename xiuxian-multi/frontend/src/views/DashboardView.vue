<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { errorMessage } from '../api'
import { formatTime } from '../format'
import { useRuntime } from '../stores/runtime'

const runtime = useRuntime()
const busy = ref(false)
const status = computed(() => runtime.status)
const panel = computed(() => status.value?.daily_panel)
const featureEntries = computed(() => Object.entries(panel.value?.features ?? {}))
const dailyKeys = new Set(['checkin', 'pill', 'sect', 'bounty', 'realm'])
const dailyEntries = computed(() => featureEntries.value.filter(([key]) => dailyKeys.has(key)))
const completed = computed(() => dailyEntries.value.filter(([, item]) => item.enabled
  && ['done', 'not_applicable'].includes(item.state)).length)
const enabledCount = computed(() => dailyEntries.value.filter(([, item]) => item.enabled).length)
const progress = computed(() => enabledCount.value
  ? completed.value / enabledCount.value
  : panel.value?.enabled_daily_complete ? 1 : 0)
const arc = computed(() => ({ '--progress': (progress.value * 100) + '%' }))
const activeOps = computed(() => runtime.operations.filter(item => ['queued', 'running'].includes(item.status)))
const visibleOps = computed(() => runtime.operations.slice(0, 5))

const featureNames: Record<string, string> = {
  checkin: '修仙签到', pill: '宗门丹药领取', sect: '宗门任务', bounty: '悬赏令',
  realm: '秘境与秘域', youlai: '游历感悟', farm: '灵田收取', beichuangong: '被传功提醒',
}
const stateNames: Record<string, string> = {
  done: '已完成', ready: '待执行', cooldown: '冷却中',
  in_progress: '进行中', not_applicable: '不适用', unknown: '待识别',
}

async function submit(action: string) {
  if (action === 'stop-bot') {
    try {
      await ElMessageBox.confirm('停止后将暂停所有自动任务。', '停止机器人', {
        confirmButtonText: '停止机器人', cancelButtonText: '返回', type: 'warning',
      })
    } catch { return }
  }
  busy.value = true
  try {
    const accepted = await runtime.submit(action)
    if (accepted.operation_id) {
      const record = await runtime.waitFor(accepted.operation_id)
      if (record.status === 'success') ElMessage.success(runtime.labelFor(record.task) + '已完成')
      else ElMessage.error(record.error || '操作未完成')
    } else {
      ElMessage.success(action === 'reload-config' ? '配置已重读' : '操作已完成')
      await runtime.refresh()
    }
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    busy.value = false
  }
}

function operationStatus(state: string) {
  return ({ queued: '排队中', running: '运行中', success: '完成',
    failed: '失败', cancelled: '已取消' } as Record<string, string>)[state] ?? state
}
</script>

<template>
  <section class="page-stack dashboard-page">
    <div class="page-heading dashboard-heading">
      <div><p class="page-kicker">修行状态</p><h1>今日进度</h1>
        <p>{{ panel?.business_date ?? '等待连接状态' }}<span v-if="panel?.character_state"> · {{ panel.character_state }}</span></p>
      </div>
      <div class="connection-state" :class="{ online: status?.online }">
        <span class="connection-dot"></span>
        {{ status?.online ? '已连接' : status?.stopped ? '已停止' : '连接中' }}
      </div>
    </div>

    <div v-if="runtime.lastError" class="notice notice-error" role="alert">
      {{ runtime.lastError }}
      <el-button link @click="runtime.refresh()">重试</el-button>
    </div>

    <div class="dashboard-grid">
      <section class="content-panel progress-panel">
        <div class="progress-visual">
          <div class="progress-orbit" :style="arc">
            <div class="orbit-center">
              <strong>{{ Math.round(progress * 100) }}<small>%</small></strong>
              <span>今日完成</span>
            </div>
          </div>
          <div class="progress-meta">
            <h2>{{ panel?.enabled_daily_complete ? '今日修行已毕' : '修行进行中' }}</h2>
            <p v-if="panel?.state === 'unavailable'">面板尚未采集，连接成功后会自动刷新。</p>
            <p v-else-if="panel?.state === 'stale'">面板已过期，等待下一次「日常」确认。</p>
            <p v-else>已完成 {{ completed }} / {{ enabledCount }} 项开启的任务</p>
            <small v-if="panel?.sampled_at">面板更新于 {{ formatTime(panel.sampled_at) }}</small>
          </div>
        </div>
        <div v-if="featureEntries.length" class="feature-list">
          <div v-for="[key, feature] in featureEntries" :key="key" class="feature-line">
            <span class="feature-status-mark" :class="'state-' + feature.state"></span>
            <span class="feature-name">{{ featureNames[key] ?? key }}</span>
            <small v-if="!feature.enabled" class="muted">已关闭</small>
            <small v-else-if="feature.cooldown_until">至 {{ formatTime(feature.cooldown_until) }}</small>
            <small v-else>{{ stateNames[feature.state] ?? feature.state }}</small>
          </div>
        </div>
      </section>

      <section class="content-panel runtime-panel">
        <div class="panel-heading"><div><h2>机器人</h2><p>当前运行连接与操作入口</p></div></div>
        <dl class="runtime-details">
          <div><dt>登录账号</dt><dd>{{ status?.self_name || status?.self_qq || '—' }}</dd></div>
          <div><dt>目标群</dt><dd>{{ status?.group_id ?? '—' }}</dd></div>
          <div><dt>连接地址</dt><dd class="truncate">{{ status?.ws_url || '—' }}</dd></div>
          <div><dt>验证码</dt><dd>{{ status?.captcha_pending ? '等待人工处理' : '无待处理' }}</dd></div>
        </dl>
        <div class="runtime-actions">
          <el-button v-if="!status?.online" class="primary-button" type="primary" :loading="busy"
                     @click="submit('start-bot')">启动机器人</el-button>
          <el-button v-else type="danger" plain :loading="busy" @click="submit('stop-bot')">停止机器人</el-button>
          <el-button :loading="busy" @click="submit('reload-config')">重载配置</el-button>
        </div>
      </section>

      <section class="content-panel operation-panel">
        <div class="panel-heading"><div><h2>操作记录</h2><p>本次 Web 服务运行期间</p></div>
          <span class="panel-count">{{ activeOps.length }} 项运行中</span></div>
        <div v-if="visibleOps.length" class="operation-list">
          <div v-for="operation in visibleOps" :key="operation.operation_id" class="operation-row">
            <div><strong>{{ runtime.labelFor(operation.task) }}</strong>
              <small>{{ operation.submitted_by }} · {{ formatTime(operation.submitted_at) }}</small></div>
            <span class="operation-badge" :class="'op-' + operation.status">{{ operationStatus(operation.status) }}</span>
          </div>
        </div>
        <div v-else class="empty-state">暂无运行操作</div>
      </section>

      <section class="content-panel event-panel">
        <div class="panel-heading"><div><h2>最近事件</h2><p>机器人生命周期与运行记录</p></div></div>
        <div v-if="status?.recent_events?.length" class="event-list">
          <div v-for="event in status.recent_events.slice(0, 7)" :key="event.id" class="event-row">
            <time>{{ formatTime(event.created_at) }}</time><span>{{ event.summary }}</span>
          </div>
        </div>
        <div v-else-if="status?.recent_errors?.length" class="event-list">
          <div v-for="(item, index) in status.recent_errors.slice().reverse().slice(0, 7)" :key="index"
               class="event-row event-error"><time>{{ item.time }}</time><span>{{ item.message }}</span></div>
        </div>
        <div v-else class="empty-state">暂无事件</div>
      </section>
    </div>
  </section>
</template>
