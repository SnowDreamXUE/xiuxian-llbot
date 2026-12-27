<script setup lang="ts">
import { ElDialog, ElForm, ElFormItem, ElTable, ElTableColumn } from 'element-plus'
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorMessage } from '../api'
import { formatTime } from '../format'

interface UserRow {
  id: number
  username: string
  role: string
  is_active: boolean
  must_change_password: boolean
  created_at?: string
  last_login_at?: string
}
const users = ref<UserRow[]>([])
const busy = ref(false)
const error = ref('')
const dialog = ref(false)
const form = ref({ username: '', password: '', role: 'viewer' })

onMounted(load)

async function load() {
  busy.value = true
  try {
    const result = await api<{ items: UserRow[] }>('/api/users')
    users.value = result.items
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}

async function create() {
  busy.value = true
  error.value = ''
  try {
    await api('/api/users/create', 'POST', form.value)
    dialog.value = false
    form.value = { username: '', password: '', role: 'viewer' }
    ElMessage.success('用户已创建，首次登录需要修改密码')
    await load()
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}

async function action(user: UserRow, name: string) {
  let payload: Record<string, unknown> = {}
  if (name === 'disable') {
    try { await ElMessageBox.confirm('该用户的现有会话会立即撤销。', '禁用用户') }
    catch { return }
  }
  if (name === 'role') {
    try {
      const role = await ElMessageBox.prompt('输入 admin 或 viewer', '更改角色', {
        inputValue: user.role, inputPattern: /^(admin|viewer)$/, inputErrorMessage: '角色只能是 admin 或 viewer',
      })
      payload = { role: role.value }
    } catch { return }
  }
  if (name === 'reset-password') {
    try {
      const result = await ElMessageBox.prompt('设置至少 8 位的临时密码', '重置密码', {
        inputType: 'password', inputPattern: /^.{8,}$/, inputErrorMessage: '密码至少 8 位',
      })
      payload = { password: result.value }
    } catch { return }
  }
  busy.value = true
  try {
    await api('/api/users/' + user.id + '/' + name, 'POST', payload)
    ElMessage.success('用户已更新')
    await load()
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading">
      <div><p class="page-kicker">账号与权限</p><h1>用户管理</h1><p>停用账户会撤销其现有会话。</p></div>
      <el-button class="primary-button" type="primary" @click="dialog = true">创建用户</el-button>
    </div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <section class="content-panel table-panel" :aria-busy="busy">
      <el-table :data="users" stripe empty-text="暂无用户">
        <el-table-column prop="username" label="账号" min-width="150" />
        <el-table-column label="角色" width="120"><template #default="{ row }">{{ row.role === 'admin' ? '管理员' : '只读用户' }}</template></el-table-column>
        <el-table-column label="状态" width="125"><template #default="{ row }">
          <span class="status-chip" :class="row.is_active ? 'is-calm' : 'is-warning'"><i></i>{{ row.is_active ? '启用' : '已停用' }}</span>
        </template></el-table-column>
        <el-table-column label="首次改密" width="115"><template #default="{ row }">{{ row.must_change_password ? '需要' : '否' }}</template></el-table-column>
        <el-table-column label="最近登录" min-width="160"><template #default="{ row }">{{ formatTime(row.last_login_at) }}</template></el-table-column>
        <el-table-column label="操作" min-width="290"><template #default="{ row }">
          <div class="table-actions">
            <el-button link @click="action(row, row.is_active ? 'disable' : 'enable')">{{ row.is_active ? '停用' : '启用' }}</el-button>
            <el-button link @click="action(row, 'role')">改角色</el-button>
            <el-button link @click="action(row, 'reset-password')">重置密码</el-button>
            <el-button link @click="action(row, 'revoke-sessions')">撤销会话</el-button>
          </div>
        </template></el-table-column>
      </el-table>
    </section>

    <el-dialog v-model="dialog" title="创建用户" width="min(440px, 92vw)">
      <el-form class="dialog-form-grid" label-position="top" @submit.prevent="create">
        <el-form-item label="账号"><el-input v-model="form.username" autocomplete="off" /></el-form-item>
        <el-form-item label="临时密码"><el-input v-model="form.password" type="password" show-password autocomplete="new-password" /></el-form-item>
        <el-form-item label="角色"><el-select v-model="form.role"><el-option label="只读用户" value="viewer" /><el-option label="管理员" value="admin" /></el-select></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" :loading="busy" @click="create">创建并要求改密</el-button></template>
    </el-dialog>
  </section>
</template>
