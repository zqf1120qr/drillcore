<script setup>
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const overviewLink = computed(() => route.name === 'detail' && typeof route.query.back === 'string'
  && (route.query.back === '/' || route.query.back.startsWith('/?')) ? route.query.back : { name: 'overview' })
</script>

<template>
  <el-config-provider :locale="zhCn">
    <header class="topbar">
      <RouterLink :to="overviewLink" class="brand" aria-label="数字岩心平台，返回钻孔总览">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        <span>数字岩心平台</span>
      </RouterLink>
      <nav aria-label="主导航">
        <RouterLink :to="overviewLink" :class="{ 'nav-current': route.name !== 'analysis' }">钻孔总览</RouterLink>
        <RouterLink :to="{ name: 'analysis' }" :class="{ 'nav-current': route.name === 'analysis' }">数据分析</RouterLink>
        <button disabled title="后续阶段开放">智能查询</button>
      </nav>
    </header>
    <main class="page"><RouterView /></main>
  </el-config-provider>
</template>

