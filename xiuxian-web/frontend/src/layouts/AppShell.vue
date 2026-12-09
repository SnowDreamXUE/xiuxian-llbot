<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { errorMessage } from '../api'
import { useSession } from '../stores/session'
import { useRuntime } from '../stores/runtime'

const route = useRoute()
const router = useRouter()
const session = useSession()
const runtime = useRuntime()
const mobileOpen = ref(false)
const initials = computed(() => session.user?.username.charAt(0).toUpperCase())
const locked = computed(() => !!session.user?.must_change_password)
const isAdmin = computed(() => session.user?.role === 'admin')

const groups = [
  { label: '', links: [{ label: '总览', path: '/' }] },
  { label: '日常功能', links: [
    { label: '控制日常', path: '/daily/tasks' },
    { label: '冷却与传功', path: '/daily/cooldown' },
    { label: '秘境与秘域', path: '/daily/realm' },
  ] },
  { label: '拓展功能', links: [
    { label: '坊市监控', path: '/extend/market' },
    { label: '灵石赠送', path: '/extend/gift' },
    { label: '药材上架', path: '/extend/herb' },
  ] },
  { label: '', links: [
    { label: '验证码', path: '/captcha' },
    { label: '自定义指令', path: '/custom-commands' },
    { label: '双修', path: '/dual' },
    { label: '用户管理', path: '/users' },
    { label: '审计日志', path: '/audit' },
  ] },
  { label: '系统设置', links: [
    { label: '连接配置', path: '/system/connection' },
    { label: '高级设置', path: '/system/advanced' },
  ] },
]
const title = computed(() => groups.flatMap(group => group.links)
  .find(item => item.path === route.path)?.label ?? '个人中心')

watch(() => !!session.user && !locked.value && route.path !== '/profile',
  (poll, _previous, onCleanup) => {
    if (poll) onCleanup(runtime.startPolling())
  }, { immediate: true })
watch(() => route.path, () => { mobileOpen.value = false })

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
        <section v-for="(group, index) in isAdmin ? groups : groups.slice(0, 1)" :key="index">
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
