<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import Chart from '../components/Chart.vue'
import { api } from '../api'

const summary = ref(null)
const charts = ref(null)
const error = ref('')
const layer = ref('grid')
const initial = new AbortController()

const axis = { axisLine: { lineStyle: { color: '#c9d8e8' } }, axisLabel: { color: '#576c84', fontSize: 11 } }
const split = { splitLine: { lineStyle: { color: '#e8f0f8' } } }
const blue = '#1f6fd0'

onMounted(async () => {
  try {
    ;[summary.value, charts.value] = await Promise.all([api.summary(initial.signal), api.charts(initial.signal)])
  } catch (e) {
    if (!initial.signal.aborted) error.value = e.message
  }
})
onBeforeUnmount(() => initial.abort())

const counts = computed(() => summary.value?.counts ?? {})
const strip = computed(() => [
  [counts.value.ndcp_catalog ?? 0, '全国钻孔目录', '个'],
  [counts.value.ndcp_core ?? 0, '数字化岩心', '孔'],
  [counts.value.ndcp_core_detail ?? 0, '详情 JSON', '条'],
  [counts.value.ndcp_yanxin ?? 0, '岩心空间点', '个'],
])

const fmt = (n) => Number(n || 0).toLocaleString('zh-CN')
const mapX = (lon) => ((lon - 73) / 62 * 780 + 20).toFixed(1)
const mapY = (lat) => ((54 - lat) / 36 * 360 + 20).toFixed(1)

const mapPoints = computed(() => {
  const d = charts.value
  if (!d) return []
  if (layer.value === 'grid') {
    const max = Math.max(...(d.grid_bins ?? []).map((p) => p.total), 1)
    return (d.grid_bins ?? []).map((p) => ({
      key: `${p.lon},${p.lat}`, cx: mapX(p.lon), cy: mapY(p.lat),
      r: (2 + Math.sqrt(p.total / max) * 11).toFixed(1), fill: '#1b7268', opacity: 0.35,
      title: `${p.lon}, ${p.lat} · ${fmt(p.total)} 孔`,
    }))
  }
  const src = layer.value === 'yanxin' ? d.yanxin ?? [] : d.core_pts ?? []
  return src.map((p, i) => ({
    key: i, cx: mapX(p.lon), cy: mapY(p.lat), r: 2.3, fill: '#1f6fd0', opacity: 0.55,
    title: `${p.zkbh || ''} ${p.zkmc || p.xmmc || ''}`,
  }))
})

const provinceOption = computed(() => {
  const list = (charts.value?.provinces ?? []).slice(0, 18).slice().reverse()
  return {
    grid: { left: 92, right: 52, top: 8, bottom: 8 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: fmt },
    xAxis: { type: 'value', ...axis, ...split, axisLabel: { ...axis.axisLabel, formatter: (v) => (v >= 10000 ? `${v / 10000}万` : v) } },
    yAxis: { type: 'category', data: list.map((p) => p.name.replace(/省|市|自治区|特别行政区|壮族|回族|维吾尔/g, '')), ...axis },
    series: [{ type: 'bar', data: list.map((p) => p.total), barWidth: 11, itemStyle: { color: blue, borderRadius: [0, 2, 2, 0] } }],
  }
})

const depthOption = computed(() => {
  const d = charts.value
  if (!d) return {}
  return {
    grid: { left: 52, right: 14, top: 16, bottom: 44 },
    tooltip: { trigger: 'axis', valueFormatter: fmt },
    xAxis: { type: 'category', data: d.depth_labels, ...axis, axisLabel: { ...axis.axisLabel, rotate: 30 } },
    yAxis: { type: 'value', ...axis, ...split },
    series: [{ type: 'bar', data: d.depth_hist, barWidth: '58%', itemStyle: { color: blue, borderRadius: [2, 2, 0, 0] } }],
  }
})

const typeOption = computed(() => {
  const list = (charts.value?.zklx ?? []).slice().reverse()
  return {
    grid: { left: 88, right: 48, top: 8, bottom: 8 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: fmt },
    xAxis: { type: 'value', ...axis, ...split },
    yAxis: { type: 'category', data: list.map((x) => x.name), ...axis, axisLabel: { ...axis.axisLabel, width: 80, overflow: 'truncate' } },
    series: [{ type: 'bar', data: list.map((x) => x.total), barWidth: 11, itemStyle: { color: '#2a8c82', borderRadius: [0, 2, 2, 0] } }],
  }
})

const yearOption = computed(() => {
  const list = (charts.value?.years ?? []).filter((x) => x.year >= 1980)
  return {
    grid: { left: 52, right: 16, top: 16, bottom: 30 },
    tooltip: { trigger: 'axis', valueFormatter: fmt },
    xAxis: { type: 'category', data: list.map((x) => x.year), ...axis, axisLabel: { ...axis.axisLabel, interval: 4 } },
    yAxis: { type: 'value', ...axis, ...split },
    series: [{ type: 'line', smooth: true, symbol: 'none', data: list.map((x) => x.total), lineStyle: { color: blue, width: 2 }, areaStyle: { color: 'rgba(31,111,208,.12)' } }],
  }
})

const classes = computed(() => charts.value?.zklb ?? [])
</script>

<template>
  <div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon style="margin-bottom:12px" />
    <div class="summary-strip">
      <div v-for="[value, label, unit] in strip" :key="label" class="summary-item">
        {{ label }}<div><strong>{{ fmt(value) }}</strong><small>{{ unit }}</small></div>
      </div>
    </div>

    <div class="grid-2" style="margin-bottom:14px">
      <section class="panel">
        <h2 class="panel-title">钻孔空间分布</h2>
        <el-radio-group v-model="layer" size="small" style="margin-bottom:8px">
          <el-radio-button value="grid">全部钻孔</el-radio-button>
          <el-radio-button value="yanxin">岩心点</el-radio-button>
          <el-radio-button value="core">数字化岩心</el-radio-button>
        </el-radio-group>
        <svg class="map-svg" viewBox="0 0 820 390" aria-label="钻孔空间分布">
          <line x1="20" y1="380" x2="800" y2="380" stroke="#cfdbe8" />
          <circle v-for="p in mapPoints" :key="p.key" :cx="p.cx" :cy="p.cy" :r="p.r" :fill="p.fill" :fill-opacity="p.opacity">
            <title>{{ p.title }}</title>
          </circle>
        </svg>
      </section>
      <section class="panel">
        <h2 class="panel-title">省级钻孔数量</h2>
        <Chart :option="provinceOption" height="370px" />
      </section>
    </div>

    <div class="grid-3" style="margin-bottom:14px">
      <section class="panel"><h2 class="panel-title">钻孔深度分布（m）</h2><Chart :option="depthOption" height="280px" /></section>
      <section class="panel"><h2 class="panel-title">数字化岩心类型</h2><Chart :option="typeOption" height="280px" /></section>
      <section class="panel"><h2 class="panel-title">开孔年份（数字化岩心）</h2><Chart :option="yearOption" height="280px" /></section>
    </div>

    <section class="panel">
      <h2 class="panel-title">岩心类别</h2>
      <div style="display:flex;gap:26px;flex-wrap:wrap">
        <div v-for="c in classes" :key="c.name" style="display:flex;align-items:baseline;gap:8px">
          <el-tag size="small" effect="plain">{{ c.name }}</el-tag>
          <strong style="font-size:19px;color:#0753b4">{{ fmt(c.total) }}</strong>
        </div>
      </div>
    </section>
  </div>
</template>
