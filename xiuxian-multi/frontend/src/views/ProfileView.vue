<script setup lang="ts">
import { ElForm, ElFormItem } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorMessage } from '../api'
import { useSession } from '../stores/session'

const router = useRouter()
const session = useSession()
const busy = ref(false)
const error = ref('')
const form = reactive({ old_password: '', new_password: '', confirm_password: '' })
const forced = ref(!!session.user?.must_change_password)

async function changePassword() {
  error.value = ''
  if (form.new_password !== form.confirm_password) {
    error.value = '两次输入的新密码不一致'
    return
  }
  busy.value = true
  try {
    await api('/api/auth/password', 'POST', form)
    if (session.user) session.user.must_change_password = false
    forced.value = false
    form.old_password = ''
    form.new_password = ''
    form.confirm_password = ''
    ElMessage.success('密码已修改')
    await router.replace('/')
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="page-stack">
    <div class="page-heading"><div><p class="page-kicker">账号安全</p><h1>个人中心</h1>
      <p>修改当前账号的登录密码。</p></div></div>
    <div v-if="forced" class="notice notice-warning">首次登录需要先修改临时密码。</div>
    <div v-if="error" class="notice notice-error" role="alert">{{ error }}</div>
    <section class="content-panel profile-panel">
      <div class="profile-identity"><span class="avatar avatar-large">{{ session.user?.username.charAt(0).toUpperCase() }}</span>
        <div><strong>{{ session.user?.username }}</strong><small>{{ session.user?.role === 'admin' ? '管理员' : 'Bot 所有者' }}</small></div>
      </div>
      <el-form class="password-form" label-position="top" @submit.prevent="changePassword">
        <el-form-item label="当前密码"><el-input v-model="form.old_password" type="password" show-password autocomplete="current-password" /></el-form-item>
        <el-form-item label="新密码"><el-input v-model="form.new_password" type="password" show-password autocomplete="new-password" /></el-form-item>
        <el-form-item label="再次输入新密码"><el-input v-model="form.confirm_password" type="password" show-password autocomplete="new-password" /></el-form-item>
        <el-button class="primary-button" type="primary" :loading="busy" @click="changePassword">保存新密码</el-button>
      </el-form>
    </section>
  </section>
</template>
