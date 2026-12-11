<script setup lang="ts">
import { useAccounts } from '../stores/accounts'

const accounts = useAccounts()
</script>

<template>
  <section class="page-stack">
    <div class="page-heading"><div><h1>无法访问此页面</h1></div></div>
    <section class="content-panel">
      <p>请检查档案是否存在、当前登录用户是否有权限，或稍后重试。</p>
      <RouterLink v-if="accounts.items.length === 1" :to="`/accounts/${accounts.items[0].id}`">打开我的挂机档案</RouterLink>
      <RouterLink v-else to="/profile">返回个人中心</RouterLink>
    </section>
  </section>
</template>
