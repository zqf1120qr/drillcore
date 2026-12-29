<script setup>
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <el-config-provider :locale="zhCn">
    <header class="topbar">
      <RouterLink to="/" class="brand">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span>
        <span>全国数字岩心数据</span>
      </RouterLink>
      <nav aria-label="主导航">
        <RouterLink to="/" :class="{ 'nav-current': route.name === 'overview' }">数据总览</RouterLink>
        <RouterLink to="/catalog" :class="{ 'nav-current': route.name === 'catalog' }">钻孔目录</RouterLink>
        <RouterLink to="/core" :class="{ 'nav-current': route.name === 'core' }">数字化岩心</RouterLink>
        <RouterLink to="/admin" :class="{ 'nav-current': route.name === 'admin' }">行政统计</RouterLink>
        <RouterLink to="/endpoints" :class="{ 'nav-current': route.name === 'api' }">接口说明</RouterLink>
      </nav>
    </header>
    <main class="page"><RouterView /></main>
  </el-config-provider>
</template>
