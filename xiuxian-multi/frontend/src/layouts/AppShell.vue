<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api'
import { useAccounts } from '../stores/accounts'
import { useSession } from '../stores/session'
import { useRuntime } from '../stores/runtime'

const route = useRoute()
const router = useRouter()
const session = useSession()
const accounts = useAccounts()
const runtime = useRuntime()
const mobileOpen = ref(false)
const initials = computed(() => session.user?.username.charAt(0).toUpperCase())
const locked = computed(() => !!session.user?.must_change_password)
const isAdmin = computed(() => session.user?.role === 'admin')
const accountId = computed(() => session.user && !locked.value ? Number(route.params.accountId) || null : null)
const accountPrefix = computed(() => accountId.value ? `/accounts/${accountId.value}` : '')
const accountGroups = computed(() => [
  { label: '运行', links: [
    { label: '运行总览', path: accountPrefix.value },
    { label: '连接配置', path: `${accountPrefix.value}/config/connection` },
    { label: '挂机日志', path: `${accountPrefix.value}/logs` },
  ] },
  { label: '修行设置', links: [
    { label: '日常任务', path: `${accountPrefix.value}/config/tasks` },
    { label: '冷却与传功', path: `${accountPrefix.value}/config/cooldown` },
    { label: '秘境与秘域', path: `${accountPrefix.value}/config/realm` },
    { label: '坊市监控', path: `${accountPrefix.value}/config/market` },
    { label: '灵石赠送名单', path: `${accountPrefix.value}/lists/gift` },
    { label: '药材上架', path: `${accountPrefix.value}/herb` },
  ] },
  { label: '账号功能', links: [
    { label: '验证码与 AI', path: `${accountPrefix.value}/captcha` },
    { label: '双修名单', path: `${accountPrefix.value}/lists/dual` },
    { label: '自定义指令', path: `${accountPrefix.value}/lists/custom` },
    { label: '高级设置', path: `${accountPrefix.value}/config/advanced` },
  ] },
])
const adminGroups = [
  { label: '管理', links: [
    { label: '用户与挂机号', path: '/admin/users' },
    { label: '系统日志', path: '/admin/logs' },
    { label: '系统设置', path: '/admin/system' },
    { label: '审计记录', path: '/admin/audit' },
  ] },
]
const activeGroups = computed(() => accountId.value
  ? [...accountGroups.value, ...(isAdmin.value ? adminGroups : [])]
  : isAdmin.value ? adminGroups : [])
const title = computed(() => {
  const routes = activeGroups.value.flatMap(group => group.links)
  return routes.find(item => item.path === route.path)?.label ?? '个人中心'
})

watch(accountId, id => {
  accounts.select(id)
  runtime.setAccount(id)
}, { immediate: true })
watch(() => [session.user?.id, locked.value, accountId.value] as const,
  ([userId, passwordLocked, id], _previous, onCleanup) => {
    if (userId && !passwordLocked && id !== null) onCleanup(runtime.startPolling())
  }, { immediate: true })
watch(() => route.path, () => { mobileOpen.value = false })
onMounted(() => {
  if (session.user && !locked.value) void accounts.load().catch(error => ElMessage.error(errorMessage(error)))
})

function switchAccount(value: string | number | boolean) {
  const id = Number(value)
  if (Number.isSafeInteger(id) && id > 0) void router.push(`/accounts/${id}`)
}

async function logout() {
  try {
    await session.logout()
    runtime.reset()
    await router.replace('/login')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}
</script>

<template>
  <div class="console-frame" @keydown.esc="mobileOpen = false">
    <aside id="console-nav" class="sidebar" :class="{ 'is-open': mobileOpen }">
      <RouterLink class="brand" to="/">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        <span><strong>小小修仙</strong><small>修行控制台</small></span>
      </RouterLink>
      <nav v-if="!locked" class="side-nav" aria-label="主导航">
        <section v-if="accounts.items.length" class="account-nav-select">
          <label for="active-account">挂机账号</label>
          <el-select id="active-account" :model-value="accountId ?? undefined"
                     placeholder="选择账号" @change="switchAccount">
            <el-option v-for="account in accounts.items" :key="account.id"
                       :label="account.name + ' · ' + account.login_qq"
                       :value="account.id" />
          </el-select>
        </section>
        <section v-for="(group, index) in activeGroups" :key="index">
          <p v-if="group.label" class="nav-group">{{ group.label }}</p>
          <RouterLink v-for="item in group.links" :key="item.path" :to="item.path" class="nav-link">
            {{ item.label }}
          </RouterLink>
        </section>
      </nav>
    </aside>
    <button v-if="mobileOpen" class="nav-scrim" type="button" aria-label="收起导航" @click="mobileOpen = false"></button>
    <main class="main-column">
      <header class="topbar">
        <div class="breadcrumb">
          <button class="mobile-menu" type="button" aria-controls="console-nav" :aria-expanded="mobileOpen"
                  @click="mobileOpen = !mobileOpen">导航</button>
          <span>控制台</span><span aria-hidden="true">/</span><strong>{{ title }}</strong>
        </div>
        <el-dropdown trigger="click">
          <button class="account-button" type="button" aria-label="账号菜单">
            <span class="avatar">{{ initials }}</span>
            <span>{{ session.user?.username }}</span>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item @click="router.push('/profile')">个人中心</el-dropdown-item>
              <el-dropdown-item divided @click="logout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </header>
      <div class="view-host">
        <RouterView v-slot="{ Component }"><component :is="Component" :key="route.path" /></RouterView>
      </div>
    </main>
  </div>
</template>
