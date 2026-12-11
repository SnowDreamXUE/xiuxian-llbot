<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api'
import { useSession } from '../stores/session'

const session = useSession()
const router = useRouter()
const route = useRoute()
const username = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')

async function login() {
  busy.value = true
  error.value = ''
  try {
    await session.login(username.value, password.value)
    const next = route.query.next
    const target = typeof next === 'string' && /^\/(?![\/\\])/.test(next)
      && router.resolve(next).path !== '/login' ? next : '/'
    await router.replace(session.user?.must_change_password ? '/profile' : target)
  } catch (cause) {
    error.value = errorMessage(cause)
    ElMessage.error(error.value)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <section class="login-ornament" aria-hidden="true">
      <div class="moon-orbit orbit-one"></div><div class="moon-orbit orbit-two"></div>
      <div class="moon-core"></div><span class="orbit-point point-one"></span><span class="orbit-point point-two"></span>
      <p>山中无甲子<br>修行有归期</p>
    </section>
    <section class="login-panel">
      <RouterLink class="brand" to="/">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        <span><strong>小小修仙</strong><small>修行控制台</small></span>
      </RouterLink>
      <div class="login-copy"><h1>道友，请入阵。</h1><p>登录后管理机器人与日常任务</p></div>
      <form class="login-form" @submit.prevent="login">
        <label for="username">账号</label>
        <el-input id="username" v-model="username" autocomplete="username" size="large" required />
        <label for="password">密码</label>
        <el-input id="password" v-model="password" type="password" show-password
                  autocomplete="current-password" size="large" required />
        <p v-if="error" class="form-error" role="alert">{{ error }}</p>
        <el-button class="primary-button login-submit" type="primary" native-type="submit"
                   size="large" :loading="busy">进入控制台</el-button>
      </form>
      <p class="login-foot">会话使用安全 Cookie 保存</p>
    </section>
  </main>
</template>
