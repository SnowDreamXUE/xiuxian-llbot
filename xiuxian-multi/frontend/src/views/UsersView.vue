<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage } from '../api'
import { formatTime } from '../format'
import { useAccounts } from '../stores/accounts'

interface UserRow {
  id: number
  username: string
  role: 'admin' | 'owner'
  is_active: boolean
  must_change_password: boolean
  created_at: string | null
  account: {
    id: number
    name: string
    login_qq: string
    enabled: boolean
    auto_start: boolean
  } | null
}

const router = useRouter()
const accounts = useAccounts()
const users = ref<UserRow[]>([])
const busy = ref(false)
const error = ref('')
const dialog = ref(false)
const formError = ref('')
const form = reactive({
  username: '', password: '', role: 'owner' as 'admin' | 'owner',
  bot_name: '', login_qq: '', ws_url: '', access_token: '', group_id: '',
})
const ownerForm = computed(() => form.role === 'owner')

onMounted(load)

async function load() {
  busy.value = true
  error.value = ''
  try {
    users.value = await api<UserRow[]>('/api/admin/users')
    await accounts.load()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

function resetForm() {
  formError.value = ''
  Object.assign(form, {
    username: '', password: '', role: 'owner', bot_name: '', login_qq: '',
    ws_url: '', access_token: '', group_id: '',
  })
}

async function create() {
  if (busy.value) return
  formError.value = ''
  if (!form.username.trim() || form.password.length < 8
      || (ownerForm.value && (!form.bot_name.trim() || !form.login_qq.trim()
        || !form.ws_url.trim() || !form.group_id.trim()))) {
    formError.value = '请填写必填项目，临时密码至少 8 位。'
    return
  }
  busy.value = true
  error.value = ''
  const creatingOwner = ownerForm.value
  try {
    const body: Record<string, unknown> = {
      username: form.username.trim(), password: form.password, role: form.role,
    }
    if (ownerForm.value) {
      body.bot_name = form.bot_name.trim()
      body.login_qq = form.login_qq.trim()
      body.initial_config = {
        ws_url: form.ws_url.trim(), group_id: form.group_id.trim(),
        ...(form.access_token ? { access_token: form.access_token } : {}),
      }
    }
    const result = await api<{ user: UserRow; account: UserRow['account'] }>(
      '/api/admin/users', 'POST', body)
    dialog.value = false
    resetForm()
    ElMessage.success(creatingOwner ? 'Owner 与挂机档案已创建' : '管理员已创建')
    await load()
    if (result.account) await router.push(`/accounts/${result.account.id}`)
  } catch (cause) {
    formError.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}

async function setUserActive(user: UserRow) {
  const active = !user.is_active
  if (!active) {
    try {
      await ElMessageBox.confirm('停用后该用户的现有 Web 会话会被撤销。', '停用用户', {
        confirmButtonText: '停用', cancelButtonText: '返回', type: 'warning',
      })
    } catch { return }
  }
  await runAction(() => api(`/api/admin/users/${user.id}/active`, 'POST', { active }),
    active ? '用户已启用' : '用户已停用')
}

async function resetPassword(user: UserRow) {
  try {
    const result = await ElMessageBox.prompt('输入至少 8 位临时密码', '重置密码', {
      inputType: 'password', inputPattern: /^.{8,}$/, inputErrorMessage: '密码至少 8 位',
    })
    await runAction(() => api(`/api/admin/users/${user.id}/password`, 'POST', {
      password: result.value,
    }), '临时密码已重置')
  } catch (cause) {
    if (cause !== 'cancel' && cause !== 'close') error.value = errorMessage(cause)
  }
}

async function revokeSessions(user: UserRow) {
  await runAction(() => api(`/api/admin/users/${user.id}/revoke-sessions`, 'POST'),
    '用户会话已撤销')
}

async function setAccountEnabled(user: UserRow) {
  const account = user.account
  if (!account) return
  const enabled = !account.enabled
  if (!enabled) {
    try {
      await ElMessageBox.confirm('禁用前会先尝试停止该挂机号。', '禁用挂机号', {
        confirmButtonText: '禁用', cancelButtonText: '返回', type: 'warning',
      })
    } catch { return }
  }
  await runAction(() => api(`/api/accounts/${account.id}`, 'PATCH', {
    enabled,
  }), enabled ? '挂机号已启用' : '挂机号已禁用')
}

async function renameAccount(user: UserRow) {
  if (!user.account) return
  try {
    const result = await ElMessageBox.prompt('设置列表和控制台中显示的档案名称。', '修改档案名称', {
      inputValue: user.account.name,
      inputPattern: /^.{1,100}$/,
      inputErrorMessage: '名称需为 1 到 100 个字符',
      confirmButtonText: '保存', cancelButtonText: '返回',
    })
    await runAction(() => api(`/api/accounts/${user.account!.id}`, 'PATCH', {
      name: result.value.trim(),
    }), '档案名称已更新')
  } catch (cause) {
    if (cause !== 'cancel' && cause !== 'close') error.value = errorMessage(cause)
  }
}

async function setAutoStart(user: UserRow, value: string | number | boolean) {
  if (!user.account) return
  await runAction(() => api(`/api/accounts/${user.account!.id}`, 'PATCH', {
    auto_start: Boolean(value),
  }), Boolean(value) ? '已设为 Web 启动时自动运行' : '已关闭自动运行')
}

async function deleteAccount(user: UserRow) {
  const account = user.account
  if (!account) return
  try {
    await ElMessageBox.confirm(
      `删除「${account.name}」会停止该挂机号并停用其 Owner，历史日志和审计记录会保留。`,
      '删除挂机档案', { confirmButtonText: '删除档案', cancelButtonText: '返回', type: 'warning' },
    )
  } catch { return }
  await runAction(async () => {
    await api(`/api/accounts/${account.id}`, 'DELETE')
    accounts.remove(account.id)
  }, '挂机档案已删除')
}

async function runAction(action: () => Promise<unknown>, successMessage: string) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
    ElMessage.success(successMessage)
    await load()
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading">
      <div><p class="page-kicker">管理员</p><h1>用户与挂机号</h1>
        <p>Owner 与挂机 QQ 建档时绑定，QQ 不可更改。</p></div>
      <el-button class="primary-button" type="primary" @click="dialog = true">创建用户</el-button>
    </div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <section class="content-panel table-panel" :aria-busy="busy">
      <el-table :data="users" stripe empty-text="还没有其他用户">
        <el-table-column prop="username" label="用户" min-width="145" />
        <el-table-column label="角色" width="115">
          <template #default="{ row }">{{ row.role === 'admin' ? '管理员' : 'Owner' }}</template>
        </el-table-column>
        <el-table-column label="挂机档案" min-width="220">
          <template #default="{ row }">
            <div v-if="row.account" class="user-account-cell">
              <RouterLink :to="`/accounts/${row.account.id}`">{{ row.account.name }}</RouterLink>
              <small>QQ {{ row.account.login_qq }}</small>
              <el-switch :model-value="row.account.auto_start" inline-prompt
                         active-text="自动启动" inactive-text="手动启动"
                         @change="setAutoStart(row, $event)" />
            </div>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="145">
          <template #default="{ row }">
            <span class="status-chip" :class="row.is_active ? 'is-calm' : 'is-warning'">
              <i></i>{{ row.is_active ? '用户启用' : '用户停用' }}
            </span>
            <small v-if="row.account" class="account-enabled-note">
              挂机号{{ row.account.enabled ? '启用' : '停用' }}
            </small>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" min-width="155">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" min-width="270">
          <template #default="{ row }">
            <div class="table-actions">
              <el-button link @click="setUserActive(row)">{{ row.is_active ? '停用用户' : '启用用户' }}</el-button>
              <el-button link @click="resetPassword(row)">重置密码</el-button>
              <el-button link @click="revokeSessions(row)">撤销会话</el-button>
              <template v-if="row.account">
                <el-button link @click="renameAccount(row)">改档案名</el-button>
                <el-button link @click="setAccountEnabled(row)">
                  {{ row.account.enabled ? '停用挂机号' : '启用挂机号' }}
                </el-button>
                <el-button link type="danger" @click="deleteAccount(row)">删除档案</el-button>
              </template>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <el-dialog v-model="dialog" title="创建用户" width="min(580px, 94vw)" @closed="resetForm">
      <p v-if="formError" class="notice notice-error" role="alert">{{ formError }}</p>
      <el-form class="dialog-form-grid" label-position="top" @submit.prevent="create">
        <el-form-item label="角色">
          <el-select v-model="form.role">
            <el-option label="Owner 与挂机号" value="owner" />
            <el-option label="管理员" value="admin" />
          </el-select>
        </el-form-item>
        <el-form-item label="Web 用户名">
          <el-input v-model="form.username" autocomplete="off" />
        </el-form-item>
        <el-form-item label="临时密码">
          <el-input v-model="form.password" type="password" show-password autocomplete="new-password" />
        </el-form-item>
        <template v-if="ownerForm">
          <el-form-item label="挂机号名称">
            <el-input v-model="form.bot_name" />
          </el-form-item>
          <el-form-item label="绑定 QQ">
            <el-input v-model="form.login_qq" inputmode="numeric" />
          </el-form-item>
          <el-form-item label="OneBot WebSocket 地址">
            <el-input v-model="form.ws_url" placeholder="ws://127.0.0.1:6700" />
          </el-form-item>
          <el-form-item label="OneBot Token（可选）">
            <el-input v-model="form.access_token" type="password" show-password autocomplete="new-password" />
          </el-form-item>
          <el-form-item label="目标群号">
            <el-input v-model="form.group_id" inputmode="numeric" />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="busy" @click="create">创建并要求首次改密</el-button>
      </template>
    </el-dialog>
  </section>
</template>
