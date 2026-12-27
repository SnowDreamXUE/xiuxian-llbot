<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { handleSessionIssues } from './api'
import { useSession } from './stores/session'
import { useRuntime } from './stores/runtime'

const router = useRouter()
const session = useSession()
const runtime = useRuntime()
handleSessionIssues(issue => {
  if (issue === 'password' && session.user) {
    session.user.must_change_password = true
    void router.replace('/profile')
    return
  }
  if (!session.user) return
  session.clear()
  runtime.reset()
  ElMessage.warning('登录已过期，请重新登录')
  void router.replace('/login')
})

onBeforeUnmount(() => handleSessionIssues(() => {}))
</script>

<template>
  <RouterView />
</template>
