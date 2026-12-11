<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { errorMessage } from '../api'
import { formatTime } from '../format'
import { useAccounts } from '../stores/accounts'
import { featureState, useRuntime } from '../stores/runtime'

const runtime = useRuntime()
const accounts = useAccounts()
const busy = ref(false)
const cancelling = ref('')
const status = computed(() => runtime.status)
const panel = computed(() => status.value?.daily_panel)
const features = computed(() => Object.entries(panel.value?.features ?? {}))
const recentOperations = computed(() => runtime.operations.slice(0, 12))
const recentErrors = computed(() => [...(status.value?.recent_errors ?? [])].reverse())
const featureLabels: Record<string, string> = {
  checkin: '修仙签到', pill: '宗门丹药领取', sect: '宗门任务', bounty: '悬赏令',
  realm: '秘境与秘域', youlai: '游历感悟', farm: '灵田收取',
  beichuangong: '被传功提醒',
}
const stateLabels: Record<string, string> = {
  online: '已连接', verifying: '身份校验中', connecting: '连接中',
  error: '连接异常', stopped: '已停止', stopping: '停止中',
}
const operationLabels: Record<string, string> = {
  running: '进行中', success: '已完成', failed: '失败', cancelled: '已取消',
  skipped: '已跳过', pending: '待确认',
}
const currentAccount = computed(() => accounts.active)

async function run(action: string, feature = false, enabled?: boolean) {
  if (action === 'stop') {
    try {
      await ElMessageBox.confirm('停止后该挂机号会暂停所有自动任务。', '停止挂机号', {
        confirmButtonText: '停止', cancelButtonText: '返回', type: 'warning',
      })
    } catch { return }
  }
  busy.value = true
  try {
    const accepted = await runtime.submit(action, feature, enabled)
    if (accepted.operation_id) {
      const result = await runtime.waitFor(accepted.operation_id)
      if (result.status === 'success') ElMessage.success(result.result || `${runtime.labelFor(result.task)}已完成`)
      else if (result.status !== 'cancelled') {
        ElMessage.warning(result.result || operationLabels[result.status] || '操作未完成')
      }
    } else if (action === 'start' && accepted.completed === false) {
      ElMessage.warning(accepted.message || '连接尚未就绪，系统会继续重试')
    } else if (action === 'start') {
      ElMessage.success('挂机号已启动')
    } else if (action === 'stop') {
      ElMessage.success('挂机号已停止')
    } else if (action === 'reload') {
      if (accepted.applied) ElMessage.success('配置已重载')
      else ElMessage.warning(accepted.reason ?? '配置尚未应用')
    } else {
      ElMessage.success('设置已更新')
    }
    await runtime.refresh()
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'AbortError') return
    ElMessage.error(errorMessage(cause))
  } finally {
    busy.value = false
  }
}

async function cancelOperation(operationId: string) {
  cancelling.value = operationId
  try {
    const result = await runtime.cancelOperation(operationId)
    if (result.status === 'cancelled') ElMessage.success('操作已取消')
    else ElMessage.info('操作已结束，请查看结果')
  } catch (cause) {
    if (!(cause instanceof DOMException && cause.name === 'AbortError')) {
      ElMessage.error(errorMessage(cause))
    }
  } finally {
    cancelling.value = ''
  }
}
</script>

<template>
  <section class="page-stack dashboard-page">
    <div class="account-hero">
      <div>
        <h1>{{ currentAccount?.name ?? status?.name ?? '挂机账号' }}</h1>
        <p class="account-identity">QQ {{ currentAccount?.login_qq ?? status?.self_qq ?? '—' }}
          <span v-if="status?.group_id">目标群 {{ status.group_id }}</span>
        </p>
      </div>
      <div class="account-hero-state" :class="status?.online ? 'online' : 'offline'">
        <span class="connection-dot"></span>
        {{ stateLabels[status?.state ?? ''] ?? (status?.enabled === false ? '已禁用' : '等待状态') }}
      </div>
    </div>

    <div v-if="runtime.lastError" class="notice notice-error" role="alert">
      {{ runtime.lastError }}
      <el-button link @click="runtime.refresh()">重试</el-button>
    </div>
    <div v-if="status?.connection_error" class="notice notice-error" role="alert">
      {{ status.connection_error }}
    </div>
    <div v-if="currentAccount?.enabled === false" class="notice notice-warning">
      此挂机号已由管理员停用。启用后才能启动。
    </div>

    <section class="content-panel runtime-control-panel">
      <div class="panel-heading">
        <div><h2>连接控制</h2><p>{{ status?.ws_url || '连接地址尚未配置' }}</p></div>
        <div class="runtime-controls">
          <el-button v-if="status?.online || ['connecting', 'verifying', 'error', 'stopping'].includes(status?.state ?? '')"
                     type="danger" plain :loading="busy" :disabled="status?.state === 'stopping'" @click="run('stop')">停止</el-button>
          <el-button v-else type="primary" :loading="busy"
                     :disabled="currentAccount?.enabled === false" @click="run('start')">启动</el-button>
          <el-button :loading="busy" @click="run('reload')">重载配置</el-button>
        </div>
      </div>
      <dl class="runtime-details">
        <div><dt>登录 QQ</dt><dd>{{ status?.self_qq ?? currentAccount?.login_qq ?? '—' }}</dd></div>
        <div><dt>连接传输</dt><dd>{{ status?.transport_connected ? '已建立' : '未建立' }}</dd></div>
        <div><dt>验证码</dt><dd>{{ status?.captcha_pending ? '等待处理' : '无待处理' }}</dd></div>
        <div><dt>AI 识别</dt><dd>{{ status?.captcha_ai_enabled ? (status.captcha_provider_available ? '已启用' : '服务不可用') : '关闭' }}</dd></div>
      </dl>
      <div v-if="status?.captcha_pending" class="notice notice-warning captcha-inline">
        验证码正在等待处理。请到 QQ 群完成验证，机器人通过后会继续运行。
      </div>
      <p v-if="status?.secret_realm_active || status?.herb_listing_active" class="runtime-activity">
        {{ [status.secret_realm_active && '秘域探索进行中', status.herb_listing_active && '药材上架进行中'].filter(Boolean).join(' · ') }}
      </p>
    </section>

    <div class="dashboard-columns">
      <section class="content-panel dashboard-feature-panel">
        <div class="panel-heading">
          <div><h2>今日任务</h2>
            <p>{{ panel?.business_date ?? '等待读取日常面板' }}<span v-if="panel?.character_state"> · {{ panel.character_state }}</span></p>
          </div>
          <span class="status-chip" :class="panel?.state === 'fresh' ? 'is-calm' : 'is-warning'">
            <i></i>{{ panel?.state === 'fresh' ? '面板已更新' : panel?.state === 'stale' ? '面板已过期' : '暂不可用' }}
          </span>
        </div>
        <p v-if="panel?.error" class="muted">{{ panel.error }}</p>
        <div v-if="features.length" class="feature-list">
          <div v-for="[key, feature] in features" :key="key" class="feature-line is-actionable dashboard-feature-line">
            <span class="feature-status-mark" :class="'state-' + feature.state"></span>
            <span class="feature-name">{{ featureLabels[key] ?? key }}</span>
            <small>{{ featureState(feature) }}<template v-if="feature.remaining !== null"> · 剩余 {{ feature.remaining }}</template>
              <template v-if="feature.cooldown_until"> · {{ feature.cooldown_until.replace('T', ' ').slice(0, 16) }} 可用</template>
            </small>
            <el-button class="feature-run-button" size="small" :disabled="!status?.online || busy"
                       @click="run(key, true)">执行</el-button>
          </div>
        </div>
        <div v-else class="empty-state">连接并读取日常面板后会显示任务状态。</div>
        <div class="flow-actions">
          <el-button type="primary" :disabled="!status?.online" :loading="busy" @click="run('daily')">运行每日流程</el-button>
          <el-button :disabled="!status?.online" :loading="busy" @click="run('nightly')">晚间查漏</el-button>
          <el-button :disabled="!status?.online" :loading="busy" @click="run('explore')">开始探索</el-button>
          <el-button :disabled="!status?.online" :loading="busy" @click="run('herb')">药材上架</el-button>
        </div>
      </section>

      <div class="dashboard-side-stack">
        <section class="content-panel dashboard-switch-panel">
          <div class="panel-heading"><div><h2>运行开关</h2><p>只影响当前挂机号。</p></div></div>
          <div class="runtime-toggle-row" v-for="item in [
            { key: 'market_monitor', label: '坊市监控' },
            { key: 'dual_cultivation', label: '双修' },
            { key: 'beichuangong', label: '被传功提醒' },
          ]" :key="item.key">
            <span>{{ item.label }}</span>
            <el-switch :model-value="!!status?.runtime_switches?.[item.key]"
                       :disabled="!status?.online || busy"
                       @change="run(item.key, false, !!$event)" />
          </div>
        </section>
        <section class="content-panel dashboard-events-panel">
          <div class="panel-heading"><div><h2>近期动态</h2><p>此列表只属于当前挂机号。</p></div></div>
          <ol v-if="runtime.events.length" class="event-list">
            <li v-for="event in runtime.events.slice(0, 8)" :key="event.id">
              <span class="event-kind">{{ event.kind }}</span>
              <div><strong>{{ event.summary }}</strong><time>{{ event.created_at.replace('T', ' ').slice(0, 19) }}</time></div>
            </li>
          </ol>
          <div v-else class="empty-state">暂无运行事件。</div>
        </section>
      </div>
    </div>

    <section v-if="recentOperations.length" class="content-panel active-operation-panel">
      <div class="panel-heading"><div><h2>近期操作</h2><p>当前挂机号最近执行的流程与功能。</p></div></div>
      <div v-for="operation in recentOperations" :key="operation.operation_id" class="active-operation-row">
        <span>{{ runtime.labelFor(operation.task) }}</span>
        <span class="status-chip" :class="operation.status === 'running' ? 'is-calm' : operation.status === 'success' ? 'is-calm' : 'is-warning'">
          <i></i>{{ operationLabels[operation.status] ?? operation.status }}
        </span>
        <small v-if="operation.error || operation.result" class="operation-summary">
          {{ operation.result }}
        </small>
        <el-button v-if="operation.status === 'running'" link type="danger"
                   :loading="cancelling === operation.operation_id" :disabled="!!cancelling"
                   @click="cancelOperation(operation.operation_id)">取消操作</el-button>
      </div>
    </section>
    <section v-if="recentErrors.length" class="content-panel">
      <div class="panel-heading"><h2>近期错误</h2></div>
      <ol class="event-list">
        <li v-for="(item, index) in recentErrors" :key="index" class="event-row event-error">
          <time>{{ formatTime(item.time) }}</time><span>{{ item.message }}</span>
        </li>
      </ol>
    </section>
  </section>
</template>
