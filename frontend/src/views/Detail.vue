<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, ArrowRight, Check, CopyDocument, Expand, Filter, Fold } from '@element-plus/icons-vue'
import { api, decodeMatrix } from '../api'
import { filterLabels, filtersFrom, formatBytes, interval, number, percent, rgb } from '../format'
import Filters from '../components/Filters.vue'
import RasterViewer from '../components/RasterViewer.vue'
import Profile from '../components/Profile.vue'

const Chart = defineAsyncComponent(() => import('../components/Chart.vue'))

const route = useRoute()
const router = useRouter()
const boreholeId = computed(() => Number(route.params.id))
const filters = computed(() => filtersFrom(route.query))
const fromAnalysis = computed(() => typeof route.query.back === 'string' &&
  (route.query.back === '/analysis' || route.query.back.startsWith('/analysis?')))
const returnLink = computed(() => typeof route.query.back === 'string' &&
  (fromAnalysis.value || route.query.back === '/' || route.query.back.startsWith('/?')) ? route.query.back : '/')
const borehole = ref(null)
const minerals = ref([])
const records = ref(null)
const selected = ref(null)
const showFilters = ref(false)
const sidebarCollapsed = ref(false)
const recordPage = ref(1)
const pageSize = 12
const listError = ref('')
const infoError = ref('')
const listLoading = ref(false)
const detailLoading = ref(false)
const selection = ref(null)
const roiRegion = ref(null)
watch(selected, () => { roiRegion.value = null; profileHoverRow.value = null }, { flush: 'sync' })
const roiStats = ref(null)
const roiLoading = ref(false)
const roiError = ref('')

watch([selected, roiRegion], async ([id, region], _, cleanup) => {
  roiStats.value = null
  roiError.value = ''
  roiLoading.value = Boolean(id && region)
  if (!id || !region) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  try {
    const result = await api.roi(id, region, controller.signal)
    if (!controller.signal.aborted && id === selected.value && region === roiRegion.value) roiStats.value = result
  } catch (err) {
    if (!controller.signal.aborted) roiError.value = err.message
  } finally {
    if (!controller.signal.aborted) roiLoading.value = false
  }
})

const rasterState = ref(null)
const profile = ref(null)
const profileHoverRow = ref(null)
const profileError = ref('')
const profileLoading = ref(false)
const rasterError = ref('')
const error = ref('')
const tab = ref('stats')
const statsView = ref('list')
const includeZeros = ref(false)
const showPixelCounts = ref(false)
const highlight = ref(null)
const pixel = ref(null)
const copiedHash = ref('')
let copyTimer = null
const initial = new AbortController()
const colorMap = computed(() => new Map((rasterState.value?.meta.classes ?? []).map((entry) => [entry.code, entry])))
const mineralMap = computed(() => new Map(minerals.value.map((item) => [String(item.mineral_id), item.mineral_name])))
let listRequest

watch(tab, (name) => {
  if (name !== 'profile') profileHoverRow.value = null
})

const activeFilterEntries = computed(() => Object.entries(filters.value).map(([key, value]) => {
  let display = value
  if (key === 'mineral_id') display = mineralMap.value.get(value) ?? value
  else if (key === 'min_area_pct') display = `≥ ${value}%`
  else if (key === 'depth_from' || key === 'depth_to') display = `${value} m`
  return { key, label: filterLabels[key] ?? key, value: display }
}))

function removeFilter(key) {
  const next = { ...filters.value }
  delete next[key]
  if (key === 'mineral_id') delete next.min_area_pct
  apply(next)
}

const currentIndex = computed(() => (records.value?.items ?? []).findIndex((row) => row.analysis_id === selected.value))
const canStepPrev = computed(() => {
  if (!records.value || listLoading.value || currentIndex.value < 0) return false
  return currentIndex.value > 0 || recordPage.value > 1
})
const canStepNext = computed(() => {
  if (!records.value || listLoading.value || currentIndex.value < 0) return false
  const totalPages = Math.ceil((records.value.match_count ?? 0) / pageSize)
  return currentIndex.value < records.value.items.length - 1 || recordPage.value < totalPages
})

async function stepRecord(delta) {
  if (!records.value || listLoading.value || currentIndex.value < 0) return
  const targetIndex = currentIndex.value + delta
  if (targetIndex >= 0 && targetIndex < records.value.items.length) {
    selectRecord(records.value.items[targetIndex].analysis_id)
    return
  }
  const totalPages = Math.ceil((records.value.match_count ?? 0) / pageSize)
  const nextPage = recordPage.value + delta
  if (nextPage < 1 || nextPage > totalPages) return
  await loadRecords(nextPage, undefined, { preserveSelection: true, selectEdge: delta > 0 ? 'first' : 'last' })
}

function handleGlobalKeydown(event) {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const tag = event.target?.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || event.target?.isContentEditable) return
  if (event.key === 'ArrowUp' && canStepPrev.value) {
    event.preventDefault()
    stepRecord(-1)
  } else if (event.key === 'ArrowDown' && canStepNext.value) {
    event.preventDefault()
    stepRecord(1)
  }
}

onMounted(async () => {
  document.addEventListener('keydown', handleGlobalKeydown)
  try { minerals.value = await api.minerals(initial.signal) }
  catch (e) { if (!initial.signal.aborted) infoError.value = e.message }
})
onUnmounted(() => {
  document.removeEventListener('keydown', handleGlobalKeydown)
  initial.abort()
  listRequest?.abort()
  clearTimeout(copyTimer)
})

watch(boreholeId, async (id, _, cleanup) => {
  if (!id) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  borehole.value = null
  infoError.value = ''
  try { borehole.value = await api.hole(id, controller.signal) }
  catch (e) { if (!controller.signal.aborted) infoError.value = e.message }
}, { immediate: true })

async function loadRecords(page, locate, { preserveSelection = false, selectEdge = null } = {}) {
  if (!boreholeId.value) return
  listRequest?.abort()
  const controller = new AbortController()
  listRequest = controller
  if (!preserveSelection) {
    records.value = null
    selected.value = null
  }
  listError.value = ''
  listLoading.value = true
  try {
    const result = await api.records(boreholeId.value, {
      ...filters.value, offset: (page - 1) * pageSize, limit: pageSize, locate_id: locate,
    }, controller.signal)
    if (controller.signal.aborted) return
    records.value = result
    recordPage.value = Math.floor(result.offset / pageSize) + 1
    if (selectEdge === 'first' && result.items.length) {
      selectRecord(result.items[0].analysis_id)
    } else if (selectEdge === 'last' && result.items.length) {
      selectRecord(result.items[result.items.length - 1].analysis_id)
    } else if (!preserveSelection) {
      selected.value = result.items.find((row) => row.analysis_id === locate)?.analysis_id
        ?? result.items[0]?.analysis_id ?? null
    } else if (result.match_count === 0) {
      selected.value = null
    }
  } catch (e) {
    if (!controller.signal.aborted) listError.value = e.message
  } finally {
    if (!controller.signal.aborted) listLoading.value = false
  }
}

watch([boreholeId, () => JSON.stringify(filters.value)], () => {
  const locate = Number(route.query.analysis)
  loadRecords(1, locate > 0 ? locate : undefined)
}, { immediate: true })

function selectRecord(id) {
  selected.value = id
  router.replace({ name: 'detail', params: route.params, query: { ...route.query, analysis: id } })
}

function apply(values) {
  showFilters.value = false
  if (JSON.stringify(values) === JSON.stringify(filters.value)) return
  router.replace({ name: 'detail', params: route.params, query: { ...values, back: route.query.back } })
}

watch(selected, async (id, _, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  selection.value = null
  rasterState.value = null
  profile.value = null
  rasterError.value = ''
  profileError.value = ''
  error.value = ''
  highlight.value = null
  pixel.value = null
  detailLoading.value = Boolean(id)
  if (!id) return
  // 独立处理图像资源异常，使仍可用的统计和文件索引继续展示。
  const signal = controller.signal
  const tasks = [
    Promise.all([api.analysis(id, signal), api.statistics(id, signal), api.files(id, signal)])
      .then(([analysis, statistics, files]) => {
        if (!signal.aborted) selection.value = { analysis, statistics, files }
      }).catch((e) => { if (!signal.aborted) error.value = e.message }),
    Promise.all([api.raster(id, signal), api.matrix(id, signal)])
      .then(([meta, bytes]) => {
        if (!signal.aborted) rasterState.value = { meta, matrix: decodeMatrix(bytes, meta) }
      }).catch((e) => { if (!signal.aborted) rasterError.value = e.message }),
  ]
  await Promise.all(tasks)
  if (!signal.aborted) detailLoading.value = false
})

watch([selected, tab], async ([id, name], _, cleanup) => {
  if (!id || name !== 'profile' || profile.value) {
    profileLoading.value = false
    return
  }
  const controller = new AbortController()
  cleanup(() => controller.abort())
  profileLoading.value = true
  profileError.value = ''
  try { profile.value = await api.profile(id, controller.signal) }
  catch (e) { if (!controller.signal.aborted) profileError.value = e.message }
  finally { if (!controller.signal.aborted) profileLoading.value = false }
})

const displayedStats = computed(() => {
  if (!selection.value || (roiRegion.value && (!roiStats.value || !roiStats.value.core_pixels))) return []
  if (roiStats.value) return roiStats.value.statistics
    .filter((row) => row.role === 'mineral' && (includeZeros.value || row.pixel_count > 0))
    .sort((a, b) => (b.area_pct ?? 0) - (a.area_pct ?? 0) || a.class_code - b.class_code)
  const rows = [...selection.value.statistics]
  return rows.filter((row) => includeZeros.value || row.pixel_count > 0)
    .sort((a, b) => b.area_pct - a.area_pct || a.class_code - b.class_code)
})

const maxAreaPct = computed(() => Math.max(0, ...displayedStats.value.map((row) => Number(row.area_pct) || 0)))

const absent = computed(() => {
  const targetIds = new Set(selection.value?.statistics.map((row) => row.mineral_id))
  return minerals.value.filter((item) => !targetIds.has(item.mineral_id))
})

const chartOption = computed(() => ({
  animation: false,
  grid: { top: 8, bottom: 32, left: 76, right: 55 },
  tooltip: {
    trigger: 'item',
    formatter: (entry) => {
      const pct = percent(entry.value)
      if (!showPixelCounts.value) return `${entry.name}：${pct}`
      return `${entry.name}：${pct}<br/>像元数：${number(entry.data?.pixels)}`
    },
  },
  xAxis: { type: 'value', splitNumber: 4, axisLabel: { formatter: '{value}%' }, splitLine: { lineStyle: { color: '#e4ecf4' } } },
  yAxis: { type: 'category', inverse: true, data: displayedStats.value.map((row) => row.mineral_name) },
  series: [{
    type: 'bar', barMaxWidth: 19,
    label: { show: true, position: 'right', formatter: (entry) => percent(entry.value), color: '#304860' },
    data: displayedStats.value.map((row) => ({
      code: row.class_code, value: row.area_pct, pixels: row.pixel_count,
      itemStyle: { color: colorMap.value.has(row.class_code) ? rgb(colorMap.value.get(row.class_code).rgb) : '#347ac1',
        opacity: highlight.value == null || highlight.value === row.class_code ? 1 : 0.38 },
    })),
  }],
}))

const labels = {
  'file type': '文件类型', samples: '列数', lines: '行数', bands: '分类波段数',
  'data type': 'ENVI 数据类型码', interleave: '存储方式', 'byte order': '字节顺序码',
  'header offset': '数据偏移（字节）', classes: '类别数', 'data ignore value': '忽略值',
}

function choose(code) { highlight.value = highlight.value === code ? null : code }

async function copyHash(hash) {
  if (!hash) return
  try {
    await navigator.clipboard.writeText(hash)
  } catch {
    const area = document.createElement('textarea')
    area.value = hash
    area.setAttribute('readonly', '')
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    document.execCommand('copy')
    document.body.removeChild(area)
  }
  copiedHash.value = hash
  clearTimeout(copyTimer)
  copyTimer = setTimeout(() => { copiedHash.value = '' }, 1600)
}
</script>

<template>
  <el-alert v-if="infoError" :title="infoError" type="error" :closable="false" class="top-alert" />
  <header class="surface hole-header">
    <div class="header-main">
      <RouterLink :to="returnLink" class="back-link">
        <el-icon><ArrowLeft /></el-icon>
        <span>{{ fromAnalysis ? '数据分析' : '钻孔总览' }}</span>
      </RouterLink>
      <h1 class="section-title">{{ borehole?.borehole_name ?? '钻孔详情' }}</h1>
      <span v-if="borehole?.borehole_code" class="hole-code">{{ borehole.borehole_code }}</span>
      <span v-if="selection" class="current-box-badge">
        {{ selection.analysis.box_code }} 箱 · {{ interval(selection.analysis.depth_from, selection.analysis.depth_to) }}
      </span>
    </div>
    <div class="header-actions">
      <div class="nav-step-group" role="group" aria-label="切换岩心箱">
        <el-button size="small" :icon="ArrowLeft" :disabled="!canStepPrev" title="上一箱（键盘 ↑）"
          @click="stepRecord(-1)">上一箱</el-button>
        <el-button size="small" :disabled="!canStepNext" title="下一箱（键盘 ↓）"
          @click="stepRecord(1)">下一箱<el-icon class="el-icon--right"><ArrowRight /></el-icon></el-button>
      </div>
      <div class="header-links">
        <RouterLink class="action-pill" :to="{ name: 'analysis', query: { tab: 'longitudinal', hole: boreholeId, segment: selected } }">纵向分布</RouterLink>
        <RouterLink v-if="selected" class="action-pill" :to="{ name: 'analysis', query: { tab: 'compare', add: selected } }">对比当前箱</RouterLink>
        <RouterLink v-if="selected" class="action-pill" :to="{ name: 'analysis', query: { tab: 'similar', reference: selected } }">查找相似</RouterLink>
      </div>
    </div>
  </header>

  <div class="detail-grid" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <aside class="surface records-panel" :class="{ collapsed: sidebarCollapsed }" aria-label="解译记录">
      <button v-if="sidebarCollapsed" type="button" class="sidebar-rail" title="展开解译记录"
        aria-label="展开解译记录" @click="sidebarCollapsed = false">
        <el-icon><Expand /></el-icon>
        <span class="rail-label">解译记录</span>
        <span v-if="records" class="rail-count">{{ number(records.match_count) }}</span>
      </button>
      <template v-else>
        <div class="panel-header">
          <h2>解译记录</h2>
          <div class="panel-header-tools">
            <el-button size="small" :type="activeFilterEntries.length ? 'primary' : 'default'"
              :plain="Boolean(activeFilterEntries.length)" :icon="Filter" :aria-expanded="showFilters"
              @click="showFilters = !showFilters">
              筛选<template v-if="activeFilterEntries.length"> ({{ activeFilterEntries.length }})</template>
            </el-button>
            <el-button size="small" text :icon="Fold" title="收起解译记录" aria-label="收起解译记录"
              @click="sidebarCollapsed = true" />
          </div>
        </div>
        <Filters v-if="showFilters" compact :filters="filters" :minerals="minerals" @apply="apply" />
        <div v-else-if="activeFilterEntries.length" class="active-filter-tags">
          <el-tag v-for="entry in activeFilterEntries" :key="entry.key" size="small" closable
            @close="removeFilter(entry.key)">{{ entry.label }}: {{ entry.value }}</el-tag>
        </div>
        <p class="record-count">
          <template v-if="activeFilterEntries.length">匹配 {{ number(records?.match_count) }} / {{ number(records?.analysis_count) }} 条</template>
          <template v-else>共 {{ number(records?.analysis_count) }} 条</template>
        </p>
        <div v-loading="listLoading" class="record-list">
          <el-alert v-if="listError" :title="listError" type="error" :closable="false" />
          <button v-for="record in records?.items" :key="record.analysis_id" class="record-button"
            :class="{ active: record.analysis_id === selected }" :aria-current="record.analysis_id === selected ? 'true' : undefined"
            @click="selectRecord(record.analysis_id)">
            <span>
              <strong>{{ record.box_code }} 箱</strong>
              <span>{{ interval(record.depth_from, record.depth_to) }}</span>
              <small>{{ record.analysis_version }}</small>
              <em v-if="filters.mineral_id && record.area_pct != null" class="record-mineral-pct">
                {{ record.mineral_name }} {{ percent(record.area_pct) }}
              </em>
            </span>
            <el-icon><ArrowRight /></el-icon>
          </button>
          <p v-if="!listLoading && records?.items.length === 0" class="muted">没有匹配的解译记录</p>
        </div>
        <el-pagination v-if="records?.match_count > pageSize" :current-page="recordPage" :page-size="pageSize"
          :total="records.match_count" small layout="prev, pager, next"
          @update:current-page="page => loadRecords(page, undefined, { preserveSelection: true })" />
      </template>
    </aside>

    <div class="viewer-column">
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <RasterViewer v-if="rasterState" :key="selected" :meta="rasterState.meta"
        :matrix="rasterState.matrix" :highlight="highlight" :region="roiRegion"
        :external-row="profileHoverRow"
        @highlight="choose" @update:highlight="value => highlight = value"
        @pixel="pixel = $event" @region="roiRegion = $event" />
      <div v-else class="surface viewer-empty" v-loading="detailLoading || listLoading">
        <el-empty v-if="!detailLoading && !listLoading" :description="rasterError || '没有可展示的解译图像'" />
      </div>
    </div>

    <aside class="surface side-analysis" aria-label="统计分析" v-loading="detailLoading">
      <el-tabs v-model="tab">
        <el-tab-pane label="矿物统计" name="stats">
          <div v-if="selection">
            <div class="stats-header">
              <h2 class="panel-title">{{ roiRegion ? '选区' : '整图' }}矿物统计</h2>
              <div class="stats-controls">
                <div class="view-toggle" role="group" aria-label="统计视图">
                  <button type="button" :class="{ selected: statsView === 'list' }"
                    :aria-pressed="statsView === 'list'" @click="statsView = 'list'">列表</button>
                  <button type="button" :class="{ selected: statsView === 'chart' }"
                    :aria-pressed="statsView === 'chart'" @click="statsView = 'chart'">图表</button>
                </div>
                <el-checkbox v-model="includeZeros">含未检出</el-checkbox>
                <el-checkbox v-model="showPixelCounts">像元数</el-checkbox>
              </div>
            </div>

            <div class="scope-summary">
              <p v-if="roiLoading" class="muted">正在统计选区…</p>
              <el-alert v-else-if="roiError" :title="roiError" type="error" :closable="false" />
              <template v-else-if="roiStats">
                <div class="scope-kpis">
                  <span>范围：<strong>{{ roiStats.shape === 'rectangle' ? '矩形选区' : '多边形选区' }}</strong></span>
                  <span>有效岩心 <strong>{{ percent(roiStats.total_pixels ? roiStats.core_pixels * 100 / roiStats.total_pixels : null) }}</strong></span>
                  <span>未定类 <strong>{{ percent(roiStats.unclassified_pct) }}</strong></span>
                  <button type="button" class="link-inline" @click="roiRegion = null">清除选区</button>
                </div>
                <p v-if="!roiStats.core_pixels" class="scope-warning">选区未覆盖有效岩心，请重新选择。</p>
                <details class="advanced-options info-details"><summary>像元明细</summary>
                  <dl class="inline-meta">
                    <div><dt>选区总像元</dt><dd>{{ number(roiStats.total_pixels) }}</dd></div>
                    <div><dt>岩心像元</dt><dd>{{ number(roiStats.core_pixels) }}</dd></div>
                    <div><dt>范围外像元</dt><dd>{{ number(roiStats.outside_pixels) }}</dd></div>
                    <div><dt>未定类像元</dt><dd>{{ number(roiStats.unclassified_pixels) }}</dd></div>
                  </dl>
                </details>
              </template>
              <template v-else>
                <div class="scope-kpis">
                  <span>范围：<strong>整图</strong></span>
                  <span>有效岩心 <strong>{{ percent(selection.analysis.core_pixels * 100 / (selection.analysis.image_width * selection.analysis.image_height)) }}</strong></span>
                  <span>未定类 <strong>{{ percent(selection.analysis.core_pixels ? selection.analysis.unclassified_pixels * 100 / selection.analysis.core_pixels : null) }}</strong></span>
                </div>
                <details class="advanced-options info-details"><summary>像元明细</summary>
                  <dl class="inline-meta">
                    <div><dt>图像尺寸</dt><dd>{{ selection.analysis.image_width }} × {{ selection.analysis.image_height }}</dd></div>
                    <div><dt>岩心像元</dt><dd>{{ number(selection.analysis.core_pixels) }}</dd></div>
                    <div><dt>未定类像元</dt><dd>{{ number(selection.analysis.unclassified_pixels) }}</dd></div>
                  </dl>
                </details>
              </template>
            </div>

            <template v-if="!roiLoading && !roiError && (!roiStats || roiStats.core_pixels)">
              <ul v-if="statsView === 'list'" class="stat-rank-list" aria-label="矿物分类面积占比列表">
                <li v-for="row in displayedStats" :key="row.class_code">
                  <button type="button" class="stat-rank-item"
                    :class="{ selected: highlight === row.class_code, dimmed: highlight != null && highlight !== row.class_code }"
                    :aria-pressed="highlight === row.class_code"
                    @click="choose(row.class_code)">
                    <div class="stat-rank-top">
                      <span class="stat-rank-name">
                        <i class="swatch" :style="{ background: rgb(colorMap.get(row.class_code)?.rgb) }"></i>
                        <span>{{ row.mineral_name }}</span>
                        <small v-if="!row.pixel_count">未检出</small>
                      </span>
                      <span class="stat-rank-values">
                        <strong>{{ percent(row.area_pct) }}</strong>
                        <small v-if="showPixelCounts">{{ number(row.pixel_count) }}</small>
                      </span>
                    </div>
                    <div class="stat-bar-track" aria-hidden="true">
                      <span class="stat-bar-fill" :style="{
                        width: (maxAreaPct > 0 ? Math.max(row.pixel_count > 0 ? 1.5 : 0, (Number(row.area_pct) || 0) * 100 / maxAreaPct) : 0) + '%',
                        background: colorMap.has(row.class_code) ? rgb(colorMap.get(row.class_code).rgb) : '#347ac1',
                      }"></span>
                    </div>
                  </button>
                </li>
                <li v-if="!displayedStats.length" class="muted stat-empty">当前筛选条件下无矿物记录</li>
              </ul>
              <Chart v-else :option="chartOption" label="矿物分类面积占比横向柱状图"
                :style="{ height: Math.max(220, displayedStats.length * 26 + 40) + 'px' }" @select="choose" />
            </template>

            <p v-if="absent.length && !roiLoading && !roiError" class="muted absent-note">
              未参与该组解译：{{ absent.map((item) => item.mineral_name).join('、') }}（—）
            </p>
          </div>
          <el-empty v-else description="暂无矿物统计" :image-size="56" />
        </el-tab-pane>

        <el-tab-pane label="分布剖面" name="profile" lazy>
          <div v-loading="profileLoading && !!selected">
            <el-alert v-if="profileError" :title="profileError" type="error" :closable="false" />
            <Profile v-else-if="profile && rasterState && tab === 'profile'" :profile="profile"
              :classes="rasterState.meta.classes" :selected-row="pixel?.row" :highlight="highlight"
              @hover-row="profileHoverRow = $event" @highlight="choose" />
            <el-empty v-else-if="!profileLoading || !selected" description="暂无分布剖面" :image-size="56" />
          </div>
        </el-tab-pane>

        <el-tab-pane label="反射率光谱" name="spectrum">
          <el-empty description="暂无与当前解译记录可靠关联的反射率光谱" :image-size="56" />
        </el-tab-pane>

        <el-tab-pane label="文件与参数" name="meta">
          <template v-if="selection || rasterState">
            <section v-if="selection" class="meta-section">
              <h2 class="panel-title">当前解译概要</h2>
              <dl class="metadata parameter-grid">
                <div><dt>岩心箱号</dt><dd>{{ selection.analysis.box_code }} 箱</dd></div>
                <div><dt>扫描深度</dt><dd>{{ interval(selection.analysis.depth_from, selection.analysis.depth_to) }}</dd></div>
                <div><dt>解译版本</dt><dd>{{ selection.analysis.analysis_version }}</dd></div>
                <div><dt>图像尺寸</dt><dd>{{ selection.analysis.image_width }} × {{ selection.analysis.image_height }}</dd></div>
              </dl>
            </section>

            <section v-if="selection?.files.length" class="meta-section">
              <h2 class="panel-title">原始文件</h2>
              <ul class="file-list">
                <li v-for="row in selection.files" :key="row.file_id">
                  <div class="file-head">
                    <span class="file-type">{{ row.file_type }}</span>
                    <strong class="file-name" :title="row.file_name">{{ row.file_name }}</strong>
                    <a :href="api.fileUrl(row.file_id)" download>下载</a>
                  </div>
                  <div class="file-meta">
                    <span :title="number(row.file_size) + ' 字节'">{{ formatBytes(row.file_size) }}</span>
                    <span v-if="row.file_hash" class="file-hash" :title="'SHA256 ' + row.file_hash">
                      SHA256 {{ row.file_hash.slice(0, 10) }}…
                      <button type="button" class="copy-hash-btn"
                        :title="copiedHash === row.file_hash ? '已复制' : '复制完整 SHA256'"
                        @click="copyHash(row.file_hash)">
                        <el-icon><Check v-if="copiedHash === row.file_hash" /><CopyDocument v-else /></el-icon>
                        <span>{{ copiedHash === row.file_hash ? '已复制' : '复制' }}</span>
                      </button>
                    </span>
                  </div>
                </li>
              </ul>
            </section>

            <section v-if="rasterState" class="meta-section">
              <h2 class="panel-title">ENVI 分类文件参数</h2>
              <dl class="metadata parameter-grid">
                <div v-for="(value, key) in rasterState.meta.parameters" :key="key">
                  <dt>{{ labels[key] }}</dt><dd>{{ value }}</dd>
                </div>
              </dl>
            </section>
          </template>
          <el-empty v-else description="暂无文件与参数信息" :image-size="56" />
        </el-tab-pane>
      </el-tabs>
    </aside>
  </div>
</template>
