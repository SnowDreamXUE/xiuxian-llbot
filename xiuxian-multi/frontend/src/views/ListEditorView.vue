<script setup lang="ts">
import { ElTimePicker } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { ElDialog, ElForm, ElFormItem, ElTable, ElTableColumn } from 'element-plus'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage } from '../api'
import { useRuntime } from '../stores/runtime'

const props = defineProps<{ kind: 'gift' | 'dual' | 'custom'; accountId: string }>()
const runtime = useRuntime()
const accountPath = computed(() => `/api/accounts/${Number(props.accountId)}`)
const listKey = computed(() => ({ gift: 'gift-whitelist', dual: 'dual-partners',
  custom: 'custom-commands' })[props.kind])
const apiListKey = computed(() => ({ gift: 'gift_whitelist', dual: 'dual_partners',
  custom: 'custom_commands' })[props.kind])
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

const dialog = ref(false)
const editIndex = ref(-1)
// 各名单条目的业务名称：替换通用的「条目」措辞
const noun = computed(() => ({ gift: 'QQ', dual: '双修对象', custom: '指令' })[props.kind])
const panelTitle = computed(() => ({ gift: 'QQ 名单', dual: '双修对象', custom: '指令' })[props.kind])
const countText = computed(() => items.value.length
  + ({ gift: ' 个', dual: ' 位', custom: ' 条' })[props.kind])
const addLabel = computed(() => ({ gift: '添加 QQ', dual: '添加双修对象', custom: '添加指令' })[props.kind])
const emptyText = computed(() => ({ gift: '名单为空，添加第一个 QQ 号。',
  dual: '尚未添加双修对象。', custom: '尚未添加指令。' })[props.kind])
const dialogTitle = computed(() => (editIndex.value >= 0 ? '编辑' : '添加') + noun.value)
const giftForm = ref({ qq: '' })
const dualForm = ref({ dao_id: '', count: 1 })
const commandForm = ref({ time: '08:00', command: '', count: 1, interval: 0, enabled: true })

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  try {
    const configResult = await api<Record<string, any>>(`${accountPath.value}/config`)
    const listResult = await api<any[]>(`${accountPath.value}/lists/${apiListKey.value}`)
    version.value = Number(configResult.version ?? 0)
    mainVersion.value = version.value
    mainValues.value = configResult
    if (isGift.value) {
      items.value = listResult.map((value: any) => ({
        qq: typeof value === 'object' && value !== null
          ? String((value as any).qq ?? '') : String(value ?? ''),
      }))
    } else {
      items.value = listResult.map((value: any) => ({ ...value }))
    }
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function openCreate() {
  editIndex.value = -1
  if (isGift.value) giftForm.value = { qq: '' }
  else if (isDual.value) dualForm.value = { dao_id: '', count: 1 }
  else commandForm.value = { time: '08:00', command: '', count: 1, interval: 0, enabled: true }
  dialog.value = true
}

function openEdit(index: number) {
  editIndex.value = index
  const item = items.value[index]
  if (isGift.value) giftForm.value = { qq: String(item.qq ?? '') }
  else if (isDual.value) {
    dualForm.value = { dao_id: String(item.dao_id ?? ''), count: Number(item.count) || 1 }
  } else {
    commandForm.value = {
      time: item.time, command: item.command, count: item.count,
      interval: item.interval, enabled: !!item.enabled,
    }
  }
  dialog.value = true
}

function confirmDialog() {
  if (isGift.value) {
    const qq = giftForm.value.qq.trim()
    if (!/^\d{1,16}$/.test(qq)) {
      ElMessage.warning('QQ 号必须是 1-16 位数字')
      return
    }
    if (editIndex.value >= 0) items.value[editIndex.value].qq = qq
    else items.value.push({ qq })
  } else if (isDual.value) {
    const daoId = dualForm.value.dao_id.trim()
    if (!daoId) {
      ElMessage.warning('道号不能为空')
      return
    }
    if (editIndex.value >= 0) {
      items.value[editIndex.value].dao_id = daoId
      items.value[editIndex.value].count = dualForm.value.count
    } else {
      items.value.push({ dao_id: daoId, count: dualForm.value.count })
    }
  } else {
    const command = commandForm.value.command.trim()
    if (!command) {
      ElMessage.warning('指令不能为空')
      return
    }
    const record = { ...commandForm.value, command }
    if (editIndex.value >= 0) items.value[editIndex.value] = record
    else items.value.push(record)
  }
  dialog.value = false
}

function describeItem(item: Record<string, any>): string {
  if (isGift.value) return 'QQ ' + (item.qq || '（空）')
  if (isDual.value) return item.dao_id || '（空）'
  return item.time + ' · ' + (item.command || '（空）')
}

async function removeItem(index: number) {
  try {
    await ElMessageBox.confirm(
      '确定移除「' + describeItem(items.value[index]) + '」？移除后需保存名单才会生效。',
      '移除' + noun.value, { confirmButtonText: '移除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch { return }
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
  const clean = items.value
  try {
    await api(`${accountPath.value}/lists/${apiListKey.value}`, 'PUT', {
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
    await api(`${accountPath.value}/config`, 'PUT', {
      version: mainVersion.value, values,
    })
    ElMessage.success('配置已保存')
    await load()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function setRuntime(enabled: boolean) {
  try {
    const result = await runtime.submit('dual_cultivation', false, enabled)
    if (result.operation_id) {
      const operation = await runtime.waitFor(result.operation_id)
      if (operation.status !== 'success') throw new Error(operation.error ?? '双修开关未更新')
    }
    ElMessage.success(enabled ? '运行开关已开启' : '运行开关已关闭')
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
    <div v-if="isDual" class="notice">
      也可由管理员在目标群发送「/开启双修」或「/关闭双修」切换本次运行状态。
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
              <el-button size="small" :disabled="!runtime.status?.online" @click="setRuntime(true)">开启</el-button>
              <el-button size="small" :disabled="!runtime.status?.online" @click="setRuntime(false)">关闭</el-button>
          </div>
        </div>
      </div>
    </section>
    <section :id="listKey" class="content-panel table-panel" :aria-busy="busy">
      <div class="panel-heading"><div><h2>{{ panelTitle }}</h2><p>{{ countText }}</p></div>
        <el-button @click="openCreate">{{ addLabel }}</el-button></div>

      <div v-if="busy && !items.length" class="empty-state">正在读取名单…</div>
      <el-table v-else :data="items" stripe :empty-text="emptyText">
        <el-table-column label="#" width="60">
          <template #default="{ $index }">{{ $index + 1 }}</template>
        </el-table-column>

        <el-table-column v-if="isGift" label="QQ 号" min-width="180">
          <template #default="{ row }">{{ row.qq || '—' }}</template>
        </el-table-column>

        <template v-else-if="isDual">
          <el-table-column label="道号" min-width="160">
            <template #default="{ row }">{{ row.dao_id || '—' }}</template>
          </el-table-column>
          <el-table-column label="双修次数" width="110">
            <template #default="{ row }">{{ row.count }}</template>
          </el-table-column>
        </template>

        <template v-else>
          <el-table-column label="执行时间" width="100">
            <template #default="{ row }">{{ row.time }}</template>
          </el-table-column>
          <el-table-column label="指令" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">{{ row.command }}</template>
          </el-table-column>
          <el-table-column label="次数" width="80">
            <template #default="{ row }">{{ row.count }}</template>
          </el-table-column>
          <el-table-column label="间隔" width="90">
            <template #default="{ row }">{{ row.interval }} 秒</template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <span class="status-chip" :class="row.enabled ? 'is-calm' : 'is-warning'">
                <i></i>{{ row.enabled ? '已启用' : '已停用' }}</span>
            </template>
          </el-table-column>
        </template>

        <el-table-column label="操作" min-width="220">
          <template #default="{ $index }">
            <div class="table-actions">
              <el-button v-if="!isGift" link :disabled="$index === 0"
                         :aria-label="'上移第 ' + ($index + 1) + ' 条'" @click="moveItem($index, -1)">上移</el-button>
              <el-button v-if="!isGift" link :disabled="$index === items.length - 1"
                         :aria-label="'下移第 ' + ($index + 1) + ' 条'" @click="moveItem($index, 1)">下移</el-button>
              <el-button link @click="openEdit($index)">编辑</el-button>
              <el-button link type="danger" @click="removeItem($index)">移除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div class="panel-actions">
        <el-button class="primary-button" type="primary" :loading="busy" @click="saveList">保存名单</el-button>
        <span v-if="saved" class="save-note">{{ saved }}</span>
      </div>
    </section>

    <el-dialog v-model="dialog" :title="dialogTitle" width="min(480px, 92vw)">
      <el-form class="dialog-form-grid" label-position="top" @submit.prevent="confirmDialog">
        <template v-if="isGift">
          <el-form-item class="dialog-form-wide" label="QQ 号">
            <el-input v-model="giftForm.qq" inputmode="numeric" placeholder="输入 QQ 号" />
          </el-form-item>
        </template>
        <template v-else-if="isDual">
          <el-form-item label="道号">
            <el-input v-model="dualForm.dao_id" placeholder="道友道号" />
          </el-form-item>
          <el-form-item label="双修次数">
            <el-input-number v-model="dualForm.count" :min="1" :max="100" :controls="false" />
          </el-form-item>
        </template>
        <template v-else>
          <el-form-item label="执行时间">
            <el-time-picker v-model="commandForm.time" format="HH:mm" value-format="HH:mm" />
          </el-form-item>
          <el-form-item class="dialog-form-wide" label="指令">
            <el-input v-model="commandForm.command" placeholder="输入要发送的游戏指令" />
          </el-form-item>
          <el-form-item label="重复次数">
            <el-input-number v-model="commandForm.count" :min="1" :max="100" :controls="false" />
          </el-form-item>
          <el-form-item label="间隔秒数">
            <el-input-number v-model="commandForm.interval" :min="0" :max="3600" :controls="false" />
          </el-form-item>
          <el-form-item class="dialog-form-switch" label="启用">
            <el-switch v-model="commandForm.enabled" />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" @click="confirmDialog">{{ editIndex >= 0 ? '保存修改' : '添加' }}</el-button>
      </template>
    </el-dialog>
  </section>
</template>
