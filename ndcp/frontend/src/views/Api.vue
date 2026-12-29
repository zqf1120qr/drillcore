<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'

const ENDPOINTS = [
  ['POST', '/SWZX/onemap/prod-api/map/left/panel/loadMapDatagrid', '地图检索：关键词 / 高级 / 数据类型 / 空间范围', '匿名'],
  ['GET', '/SWZX/onemap/prod-api/map/queryDrillByDataId/{dataId}', '钻孔详情 JSON（70+ 字段）', '匿名'],
  ['POST', '/SWZX/onemap/prod-api/map/queryDataTypeShengDrillTotal', '省级钻孔统计', '匿名'],
  ['POST', '/SWZX/onemap/prod-api/map/queryDataTypeShiDrillTotal', '市级钻孔统计', '匿名'],
  ['POST', '/SWZX/onemap/prod-api/map/queryDataTypeXianDrillTotal', '县级钻孔统计', '匿名'],
  ['POST', '/SWZX/onemap/prod-api/map/queryYanxinDrill', '岩心钻孔空间点', '匿名'],
  ['POST', '/SWZX/onemap/prod-api/map/queryChuanZangSpecimen', '青藏高原专题标本', '匿名'],
  ['POST', '/SWZX/onemap/prod-api/map/queryChuanZangProfile', '青藏高原专题剖面', '匿名'],
  ['GET', '/SWZX/api/zhuanti/chuanzang/profileDetail?dataId=', '专题剖面详情', '匿名'],
  ['GET', '/SWZX/front/zkzzt?dataId=', '钻孔综合柱状图页面', '需登录'],
  ['GET', '/SWZX/zyml/info/ajInfo?type=钻孔&zkid=', '实物资料目录', '需登录'],
  ['GET', '/SWZX/content/spectraDbl/spectra.jsp?zkId=', '光谱曲线页', '需登录'],
]
const LOCAL = [
  ['/api/ndcp/summary', '数据总量与采集元信息'],
  ['/api/ndcp/charts', '总览聚合图表数据'],
  ['/api/ndcp/catalog?q=上杭&limit=20', '钻孔目录关键词检索'],
  ['/api/ndcp/catalog?sheng=四川省&limit=20', '钻孔目录按省筛选'],
  ['/api/ndcp/catalog/0F6DC67874BB4F36B6E38A0AB38654B3', '单孔完整 JSON'],
  ['/api/ndcp/core?sheng=四川省&limit=20', '数字化岩心列表'],
  ['/api/ndcp/admin?level=市&limit=20', '行政统计'],
  ['/api/ndcp/logs?limit=50', '采集调用日志'],
]
const RAW = [
  ['prov_stat', '省级统计原始响应'], ['shi_stat', '市级统计原始响应'],
  ['specimen', '青藏高原标本'], ['profile', '青藏高原剖面'],
]
const rawName = ref('prov_stat')
const rawText = ref('点击按钮查看平台原始响应')
const logs = ref([])
const logSummary = ref([])

function showRaw(name) {
  rawName.value = name
  api.raw(name).then((d) => { rawText.value = JSON.stringify(d, null, 2) }).catch((e) => { rawText.value = e.message })
}

onMounted(async () => {
  try {
    const [rows, charts] = await Promise.all([api.logs({ limit: 200 }), api.charts()])
    logs.value = rows
    logSummary.value = charts.log_summary ?? []
  } catch { /* ignore */ }
})
</script>

<template>
  <div class="stack">
    <section class="panel">
      <h2 class="panel-title">平台接口</h2>
      <el-table :data="ENDPOINTS.map(([method, path, use, auth]) => ({ method, path, use, auth }))" size="small">
        <el-table-column prop="method" label="方式" width="70" />
        <el-table-column prop="path" label="路径" min-width="360">
          <template #default="{ row }"><code>{{ row.path }}</code></template>
        </el-table-column>
        <el-table-column prop="use" label="用途" min-width="220" />
        <el-table-column prop="auth" label="权限" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.auth === '匿名' ? 'success' : 'danger'" effect="plain">{{ row.auth }}</el-tag>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <div class="grid-2">
      <section class="panel">
        <h2 class="panel-title">本地接口</h2>
        <el-table :data="LOCAL.map(([url, desc]) => ({ url, desc }))" size="small">
          <el-table-column label="GET" min-width="300">
            <template #default="{ row }"><a :href="row.url" target="_blank">{{ row.url }}</a></template>
          </el-table-column>
          <el-table-column prop="desc" label="说明" min-width="180" />
        </el-table>
      </section>
      <section class="panel">
        <h2 class="panel-title">采集调用统计</h2>
        <el-table :data="logSummary.slice(0, 14)" size="small" height="330">
          <el-table-column prop="name" label="接口组" min-width="140" />
          <el-table-column prop="calls" label="调用" width="80" align="right" />
          <el-table-column prop="rows" label="行数" width="100" align="right" />
          <el-table-column prop="avg_ms" label="均耗时 ms" width="96" align="right" />
        </el-table>
      </section>
    </div>

    <section class="panel">
      <h2 class="panel-title">原始响应</h2>
      <div style="display:flex;gap:8px;margin-bottom:8px;flex-wrap:wrap">
        <el-button v-for="[name, label] in RAW" :key="name" size="small" :type="rawName === name ? 'primary' : 'default'" @click="showRaw(name)">{{ label }}</el-button>
      </div>
      <pre class="json" style="max-height:300px">{{ rawText }}</pre>
    </section>

    <section class="panel">
      <h2 class="panel-title">采集调用日志</h2>
      <el-table :data="logs" size="small" height="360">
        <el-table-column prop="name" label="接口" min-width="160" />
        <el-table-column prop="method" label="方式" width="70" />
        <el-table-column prop="status" label="状态" width="80">
          <template #default="{ row }"><el-tag size="small" :type="row.status === 'ok' ? 'success' : 'danger'" effect="plain">{{ row.status }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="rows" label="行数" width="90" align="right" />
        <el-table-column prop="ms" label="耗时 ms" width="90" align="right" />
        <el-table-column prop="at" label="时间" width="170" />
      </el-table>
    </section>
  </div>
</template>
