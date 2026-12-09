<script setup lang="ts">
import { ElTimePicker } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorMessage } from '../api'
import { useRuntime } from '../stores/runtime'

const props = defineProps<{ kind: 'gift' | 'dual' | 'custom' }>()
const runtime = useRuntime()
const listKey = computed(() => ({ gift: 'gift-whitelist', dual: 'dual-partners',
  custom: 'custom-commands' })[props.kind])
const titles = { gift: '灵石赠送', dual: '双修名单', custom: '自定义指令' }
const descriptions = {
  gift: '名单玩家向挂机号发送接收码后，机器人按此名单处理灵石赠送。',
  dual: '按名单顺序执行双修，并在每日设定时间触发。',
  custom: '按设定的每日时刻执行指令；列表顺序就是执行顺序。',
}
const items = ref<Array<Record<string, any>>>([])
const version = ref(0)
const mainVersion = ref(0)
const mainValues = ref<Record<string, any>>({})
const error = ref('')
const busy = ref(false)
const saved = ref('')
const isGift = computed(() => props.kind === 'gift')
const isDual = computed(() => props.kind === 'dual')
const isCustom = computed(() => props.kind === 'custom')

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  try {
    const [listResult, configResult] = await Promise.all([
      api<{ version: number; items: any[] }>('/api/config/lists/' + listKey.value),
      api<{ version: number; values: Record<string, any> }>('/api/config/main'),
    ])
    version.value = listResult.version
    mainVersion.value = configResult.version
    mainValues.value = configResult.values
    if (isGift.value) items.value = listResult.items.map(value => ({ qq: value }))
    else items.value = listResult.items.map(value => ({ ...value }))
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function addItem() {
  if (isGift.value) items.value.push({ qq: '' })
  else if (isDual.value) items.value.push({ dao_id: '', count: 1 })
  else items.value.push({ time: '08:00', command: '', count: 1, interval: 0, enabled: true })
}

function removeItem(index: number) {
  items.value.splice(index, 1)
}

function moveItem(index: number, offset: number) {
  const next = index + offset
  if (next < 0 || next >= items.value.length) return
  const [item] = items.value.splice(index, 1)
  items.value.splice(next, 0, item)
}

async function saveList() {
  busy.value = true
  error.value = ''
  saved.value = ''
  const clean = isGift.value ? items.value.map(item => item.qq) : items.value
  try {
    await api('/api/config/lists/' + listKey.value, 'PUT', {
      version: version.value, items: clean,
    })
    saved.value = '名单已保存'
    await load()
    ElMessage.success(saved.value)
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function saveMain(values: Record<string, unknown>) {
  busy.value = true
  error.value = ''
  try {
    await api('/api/config/main', 'PUT', { version: mainVersion.value, values })
    ElMessage.success('配置已保存')
    await load()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function setRuntime(action: string) {
  try {
    await runtime.submit(action)
    await runtime.refresh()
    ElMessage.success(action.endsWith('on') ? '运行开关已开启' : '运行开关已关闭')
  } catch (cause) {
    error.value = errorMessage(cause)
  }
}

function setAutoGift(value: boolean) {
  void saveMain({ auto_gift_enabled: value })
}

function setDualDefault(value: boolean) {
  void saveMain({ dual_cultivation: value })
}

function setDualTime(value: string | null) {
  if (value) void saveMain({ dual_time: value })
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading">
      <div><p class="page-kicker">名单与计划</p><h1>{{ titles[kind] }}</h1><p>{{ descriptions[kind] }}</p></div>
    </div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <section v-if="isGift" class="content-panel toggle-panel">
      <div class="field-row">
        <div class="field-copy"><label>自动赠送灵石</label><small>只对名单内玩家的接收码生效。</small></div>
        <el-switch :model-value="mainValues.auto_gift_enabled"
                   @change="setAutoGift" />
      </div>
    </section>
    <section v-if="isDual" class="content-panel toggle-panel">
      <div class="field-grid">
        <div class="field-row"><div class="field-copy"><label>启动时默认双修</label><small>保存默认值不会切换当前运行值。</small></div>
          <el-switch :model-value="mainValues.dual_cultivation"
                     @change="setDualDefault" /></div>
        <div class="field-row"><div class="field-copy"><label for="dual-time">双修时间</label><small>使用业务时区，保存后更新尚未触发的计划。</small></div>
          <el-time-picker id="dual-time" v-model="mainValues.dual_time" format="HH:mm"
                          value-format="HH:mm" @change="setDualTime" /></div>
        <div class="field-row"><div class="field-copy"><label>当前运行状态</label><small>切换仅对本次机器人运行生效。</small></div>
          <div class="runtime-switches">
            <span class="status-chip" :class="runtime.status?.runtime_switches.dual_cultivation ? 'is-calm' : 'is-warning'">
              <i></i>{{ runtime.status?.runtime_switches.dual_cultivation ? '已开启' : '已关闭' }}
            </span>
            <el-button size="small" @click="setRuntime('dual-on')">开启</el-button>
            <el-button size="small" @click="setRuntime('dual-off')">关闭</el-button>
          </div>
        </div>
      </div>
    </section>
    <section :id="listKey" class="content-panel list-panel" :aria-busy="busy">
      <div class="panel-heading"><div><h2>条目</h2><p>{{ items.length }} 项</p></div>
        <el-button @click="addItem">添加条目</el-button></div>

      <div v-if="busy && !items.length" class="empty-state">正在读取名单…</div>
      <div v-else-if="!items.length" class="empty-state">列表为空，添加第一项开始配置。</div>

      <div v-else-if="isGift" class="editor-list">
        <div v-for="(item, index) in items" :key="index" class="editor-row gift-row">
          <span class="row-grip" aria-hidden="true">⋮⋮</span>
          <el-input v-model="item.qq" :aria-label="'QQ 号 ' + (index + 1)" inputmode="numeric" placeholder="输入 QQ 号" />
          <el-button link type="danger" @click="removeItem(index)">移除</el-button>
        </div>
      </div>

      <div v-else-if="isDual" class="editor-list">
        <div v-for="(item, index) in items" :key="index" class="editor-row dual-row">
          <span class="row-grip" aria-hidden="true">⋮⋮</span>
          <el-input v-model="item.dao_id" :aria-label="'道号 ' + (index + 1)" placeholder="道友道号" />
          <el-input-number v-model="item.count" :min="1" :max="100" aria-label="双修次数" />
          <el-button link type="danger" @click="removeItem(index)">移除</el-button>
        </div>
      </div>

      <div v-else class="editor-list command-list">
        <article v-for="(item, index) in items" :key="index" class="command-row">
          <div class="row-order">
            <el-button link :disabled="index === 0" :aria-label="'上移第 ' + (index + 1) + ' 条'"
                       @click="moveItem(index, -1)">↑</el-button>
            <el-button link :disabled="index === items.length - 1" :aria-label="'下移第 ' + (index + 1) + ' 条'"
                       @click="moveItem(index, 1)">↓</el-button>
          </div>
          <el-time-picker v-model="item.time" format="HH:mm" value-format="HH:mm" aria-label="执行时间" />
          <el-input v-model="item.command" aria-label="指令" placeholder="输入要发送的游戏指令" />
          <el-input-number v-model="item.count" :min="1" :max="100" aria-label="重复次数" />
          <el-input-number v-model="item.interval" :min="0" :max="3600" aria-label="间隔秒数" />
          <el-switch v-model="item.enabled" aria-label="启用指令" />
          <el-button link type="danger" @click="removeItem(index)">移除</el-button>
        </article>
      </div>

      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :loading="busy" @click="saveList">保存名单</el-button>
        <span v-if="saved" class="save-note">{{ saved }}</span>
      </div>
    </section>
  </section>
</template>
