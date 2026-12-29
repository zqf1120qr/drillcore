<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import Chart from '../components/Chart.vue'
import { api } from '../api'

const level = ref('省')
const q = ref('')
const rows = ref([])
const loading = ref(false)
const error = ref('')
let controller = null

const fmt = (n) => Number(n || 0).toLocaleString('zh-CN')

async function load() {
  controller?.abort()
  controller = new AbortController()
  loading.value = true
  error.value = ''
  try {
    rows.value = await api.admin({ level: level.value, q: q.value.trim(), limit: 300 }, controller.signal)
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

const option = computed(() => {
  const list = rows.value.slice(0, 20).slice().reverse()
  return {
    grid: { left: 104, right: 66, top: 8, bottom: 8 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: fmt },
    xAxis: { type: 'value', axisLabel: { color: '#576c84', fontSize: 11 }, splitLine: { lineStyle: { color: '#e8f0f8' } } },
    yAxis: { type: 'category', data: list.map((x) => x.name), axisLabel: { color: '#576c84', fontSize: 11, width: 92, overflow: 'truncate' } },
    series: [{ type: 'bar', data: list.map((x) => x.total), barWidth: 12, itemStyle: { color: '#1f6fd0', borderRadius: [0, 2, 2, 0] } }],
  }
})

onMounted(load)
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div>
    <div class="toolbar">
      <el-radio-group v-model="level" @change="load">
        <el-radio-button value="省">省级</el-radio-button>
        <el-radio-button value="市">市级</el-radio-button>
        <el-radio-button value="县">县级</el-radio-button>
      </el-radio-group>
      <el-input v-model="q" placeholder="名称筛选" clearable @keyup.enter="load" @clear="load" />
      <el-button type="primary" @click="load">查询</el-button>
      <span class="grow"></span>
      <span class="count">{{ fmt(rows.length) }} 条</span>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon style="margin-bottom:10px" />
    <div class="grid-2">
      <section class="panel" v-loading="loading">
        <h2 class="panel-title">{{ level }}级钻孔数量 Top 20</h2>
        <Chart :option="option" height="560px" />
      </section>
      <div class="panel table-panel">
        <el-table :data="rows" height="600" size="small">
          <el-table-column type="index" label="#" width="52" />
          <el-table-column prop="name" :label="level + '级名称'" min-width="150" />
          <el-table-column prop="total" label="钻孔数" width="100" align="right">
            <template #default="{ row }">{{ fmt(row.total) }}</template>
          </el-table-column>
          <el-table-column prop="abbr" label="简称" width="90" />
        </el-table>
      </div>
    </div>
  </div>
</template>
