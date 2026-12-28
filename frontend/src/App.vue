<script setup>
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()
const fromAnalysis = computed(() => route.name === 'detail' && typeof route.query.back === 'string'
  && (route.query.back === '/analysis' || route.query.back.startsWith('/analysis?')))
const overviewLink = computed(() => route.name === 'detail' && typeof route.query.back === 'string'
  && (route.query.back === '/' || route.query.back.startsWith('/?')) ? route.query.back : { name: 'overview' })
const analysisLink = computed(() => {
  if (fromAnalysis.value) return route.query.back
  if (route.name === 'analysis') return route.fullPath
  if ((route.name === 'query' || route.query.from === 'query') && typeof route.query.session === 'string') {
    return { name: 'analysis', query: { from: 'query', session: route.query.session } }
  }
  return { name: 'analysis' }
})
const queryLink = computed(() => {
  const origin = fromAnalysis.value ? router.resolve(route.query.back).query : route.query
  return (route.name === 'query' || origin.from === 'query') && typeof origin.session === 'string'
    ? { name: 'query', query: { session: origin.session } } : { name: 'query' }
})
</script>

<template>
  <el-config-provider :locale="zhCn">
    <header class="topbar">
      <RouterLink :to="overviewLink" class="brand" aria-label="数字岩心平台，返回钻孔总览">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        <span>数字岩心平台</span>
      </RouterLink>
      <nav aria-label="主导航">
        <RouterLink :to="overviewLink" :class="{ 'nav-current': route.name !== 'query' && route.name !== 'analysis' && !fromAnalysis && !(route.name === 'detail' && route.query.from === 'query') }">钻孔总览</RouterLink>
        <RouterLink :to="analysisLink" :class="{ 'nav-current': route.name === 'analysis' || fromAnalysis }">数据分析</RouterLink>
        <RouterLink :to="queryLink" :class="{ 'nav-current': route.name === 'query' || route.name === 'detail' && route.query.from === 'query' }">智能查询</RouterLink>
      </nav>
    </header>
    <main class="page"><RouterView /></main>
  </el-config-provider>
</template>

