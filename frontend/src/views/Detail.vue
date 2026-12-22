<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, Filter } from '@element-plus/icons-vue'
import { api, decodeMatrix } from '../api'
import { filtersFrom, interval, number, percent, rgb } from '../format'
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
const showFilters = ref(Object.keys(filters.value).length > 0)
const recordPage = ref(1)
const pageSize = 12
const listError = ref('')
const infoError = ref('')
const listLoading = ref(false)
const detailLoading = ref(false)
const selection = ref(null)
const roiRegion = ref(null)
watch(selected, () => { roiRegion.value = null }, { flush: 'sync' })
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
  } catch (error) {
    if (!controller.signal.aborted) roiError.value = error.message
  } finally {
    if (!controller.signal.aborted) roiLoading.value = false
  }
})
const rasterState = ref(null)
const profile = ref(null)
const profileError = ref('')
const profileLoading = ref(false)
const rasterError = ref('')
const error = ref('')
const tab = ref('stats')
const includeZeros = ref(false)
const showPixelCounts = ref(false)
const highlight = ref(null)
const pixel = ref(null)
const initial = new AbortController()
const colorMap = computed(() => new Map((rasterState.value?.meta.classes ?? []).map((entry) => [entry.code, entry])))
let listRequest

onMounted(async () => {
  try { minerals.value = await api.minerals(initial.signal) }
  catch (e) { if (!initial.signal.aborted) infoError.value = e.message }
})
onUnmounted(() => { initial.abort(); listRequest?.abort() })

watch(boreholeId, async (id, _, cleanup) => {
  if (!id) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  borehole.value = null
  infoError.value = ''
  try { borehole.value = await api.hole(id, controller.signal) }
  catch (e) { if (!controller.signal.aborted) infoError.value = e.message }
}, { immediate: true })

async function loadRecords(page, locate) {
  if (!boreholeId.value) return
  listRequest?.abort()
  const controller = new AbortController()
  listRequest = controller
  records.value = null
  selected.value = null
  listError.value = ''
  listLoading.value = true
  try {
    const result = await api.records(boreholeId.value, {
      ...filters.value, offset: (page - 1) * pageSize, limit: pageSize, locate_id: locate,
    }, controller.signal)
    if (controller.signal.aborted) return
    records.value = result
    recordPage.value = Math.floor(result.offset / pageSize) + 1
    selected.value = result.items.find((row) => row.analysis_id === locate)?.analysis_id
      ?? result.items[0]?.analysis_id ?? null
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
const absent = computed(() => {
  const targetIds = new Set(selection.value?.statistics.map((row) => row.mineral_id))
  return minerals.value.filter((item) => !targetIds.has(item.mineral_id))
})
const chartOption = computed(() => ({
  animation: false,
  grid: { top: 8, bottom: 32, left: 76, right: 55 },
  tooltip: { trigger: 'item', valueFormatter: (value) => percent(value) },
  xAxis: { type: 'value', splitNumber: 4, axisLabel: { formatter: '{value}%' }, splitLine: { lineStyle: { color: '#e4ecf4' } } },
  yAxis: { type: 'category', inverse: true, data: displayedStats.value.map((row) => row.mineral_name) },
  series: [{
    type: 'bar', barMaxWidth: 19,
    label: { show: true, position: 'right', formatter: (entry) => percent(entry.value), color: '#304860' },
    data: displayedStats.value.map((row) => ({
      code: row.class_code, value: row.area_pct,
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
</script>

<template>
  <div class="breadcrumb"><RouterLink :to="returnLink">{{ fromAnalysis ? '数据分析' : '钻孔总览' }}</RouterLink><el-icon><ArrowRight /></el-icon>
    <span>{{ borehole?.borehole_name ?? '钻孔详情' }}</span></div>
  <el-alert v-if="infoError" :title="infoError" type="error" :closable="false" />
  <header class="surface hole-header">
    <h1 class="section-title">{{ borehole?.borehole_name ?? '钻孔详情' }}</h1>
    <span>钻孔编号 <strong>{{ borehole?.borehole_code ?? '—' }}</strong></span>
    <span>解译记录数量 <strong>{{ number(records?.analysis_count) }}</strong> 条</span>
    <div class="analysis-actions">
      <RouterLink :to="{ name: 'analysis', query: { tab: 'longitudinal', hole: boreholeId, segment: selected } }">查看纵向分布</RouterLink>
      <RouterLink v-if="selected" :to="{ name: 'analysis', query: { tab: 'compare', add: selected } }">加入多岩心对比</RouterLink>
      <RouterLink v-if="selected" :to="{ name: 'analysis', query: { tab: 'similar', reference: selected } }">查找相似岩心</RouterLink>
    </div>
  </header>

  <div class="detail-grid">
    <aside class="surface records-panel" aria-label="解译记录">
      <div class="panel-header"><h2>解译记录</h2>
        <el-button size="small" :icon="Filter" :aria-expanded="showFilters" @click="showFilters = !showFilters">筛选</el-button>
      </div>
      <Filters v-if="showFilters" compact :filters="filters" :minerals="minerals" @apply="apply" />
      <p class="record-count">匹配 {{ number(records?.match_count) }} 条</p>
      <div v-loading="listLoading" class="record-list">
        <el-alert v-if="listError" :title="listError" type="error" :closable="false" />
        <button v-for="record in records?.items" :key="record.analysis_id" class="record-button"
          :class="{ active: record.analysis_id === selected }" :aria-current="record.analysis_id === selected ? 'true' : undefined"
          @click="selectRecord(record.analysis_id)">
          <span><strong>{{ record.box_code }} 箱</strong>
            <span>{{ interval(record.depth_from, record.depth_to) }}</span>
            <small>{{ record.analysis_version }}</small>
          </span>
          <el-icon><ArrowRight /></el-icon>
        </button>
        <p v-if="!listLoading && records?.items.length === 0" class="muted">没有匹配的解译记录</p>
      </div>
      <el-pagination v-if="records?.match_count > pageSize" :current-page="recordPage" :page-size="pageSize"
        :total="records.match_count" small layout="prev, pager, next" @update:current-page="page => loadRecords(page)" />
    </aside>

    <div class="viewer-column">
      <section class="surface info-bar" aria-label="解译信息与显示控制">
        <el-alert v-if="error" :title="error" type="error" :closable="false" />
        <div class="info-bar-top">
          <div class="info-identity">
            <div class="info-line">
              <h2 class="panel-title">当前解译信息</h2>
              <dl v-if="selection" class="inline-meta">
                <div><dt>箱号</dt><dd>{{ selection.analysis.box_code }}</dd></div>
                <div><dt>扫描深度</dt><dd>{{ interval(selection.analysis.depth_from, selection.analysis.depth_to) }}</dd></div>
                <div><dt>解译版本</dt><dd>{{ selection.analysis.analysis_version }}</dd></div>
              </dl>
              <p v-else class="muted">暂无解译信息</p>
            </div>
            <details v-if="selection" class="advanced-options info-details"><summary>扫描详细信息</summary>
              <dl class="inline-meta">
                <div><dt>图像尺寸</dt><dd>{{ selection.analysis.image_width }} × {{ selection.analysis.image_height }}</dd></div>
                <div><dt>岩心像元数</dt><dd>{{ number(selection.analysis.core_pixels) }}</dd></div>
                <div><dt>未定类像元数</dt><dd>{{ number(selection.analysis.unclassified_pixels) }}</dd></div>
              </dl>
            </details>
          </div>
          <div class="info-highlight">
            <h2 class="panel-title">矿物分布控制</h2>
            <el-select :model-value="highlight ?? 'all'" :disabled="!rasterState" size="small" aria-label="高亮矿物"
              @change="value => highlight = value === 'all' ? null : value">
              <el-option label="全部矿物" value="all" />
              <el-option v-for="entry in rasterState?.meta.classes" :key="entry.code" :label="entry.name" :value="entry.code">
                <i class="swatch" :style="{ background: rgb(entry.rgb) }"></i> {{ entry.name }}
              </el-option>
            </el-select>
          </div>
        </div>
      </section>

      <RasterViewer v-if="rasterState" :key="selected" :meta="rasterState.meta"
        :matrix="rasterState.matrix" :highlight="highlight" :region="roiRegion"
        @highlight="choose" @pixel="pixel = $event" @region="roiRegion = $event" />
      <div v-else class="surface viewer-empty" v-loading="detailLoading || listLoading">
        <el-empty v-if="!detailLoading && !listLoading" :description="rasterError || '没有可展示的解译图像'" />
      </div>

      <section class="surface info-bar info-bar-live" aria-label="像元与选区信息">
        <div class="info-bar-split">
          <div class="info-block">
            <h2 class="panel-title">当前像元信息 <el-tag v-if="pixel?.locked" size="small">已锁定</el-tag></h2>
            <dl v-if="pixel" class="inline-meta">
              <div><dt>行号（从 0 开始）</dt><dd data-testid="pixel-row">{{ pixel.row }}</dd></div>
              <div><dt>列号（从 0 开始）</dt><dd data-testid="pixel-column">{{ pixel.column }}</dd></div>
              <div><dt>类别名称</dt><dd><i class="swatch" :style="{ background: rgb(pixel.rgb) }"></i> {{ pixel.name }}</dd></div>
            </dl>
            <p v-else class="muted">在分类图上移动鼠标或点击像元。</p>
          </div>
          <div class="info-block">
            <h2 class="panel-title">当前选区信息</h2>
            <p v-if="roiLoading" class="muted">正在统计选区…</p>
            <el-alert v-else-if="roiError" :title="roiError" type="error" :closable="false" />
            <template v-else-if="roiStats">
              <dl class="inline-meta">
                <div><dt>选区类型</dt><dd>{{ roiStats.shape === 'rectangle' ? '矩形' : '多边形' }}</dd></div>
                <div><dt>有效岩心面积</dt><dd>{{ percent(roiStats.total_pixels ? roiStats.core_pixels * 100 / roiStats.total_pixels : null) }}</dd></div>
                <div><dt>未定类占比</dt><dd>{{ percent(roiStats.unclassified_pct) }}</dd></div>
              </dl>
              <p v-if="!roiStats.core_pixels" class="muted">选区未覆盖有效岩心，请重新选择。</p>
              <details class="advanced-options info-details"><summary>详细统计</summary>
                <dl class="inline-meta">
                  <div><dt>选区总像元</dt><dd>{{ number(roiStats.total_pixels) }}</dd></div>
                  <div><dt>岩心像元</dt><dd>{{ number(roiStats.core_pixels) }}</dd></div>
                  <div><dt>范围外像元</dt><dd>{{ number(roiStats.outside_pixels) }}</dd></div>
                  <div><dt>未定类像元</dt><dd>{{ number(roiStats.unclassified_pixels) }}</dd></div>
                </dl>
              </details>
            </template>
            <p v-else class="muted">当前统计范围为整图。未定类比例 {{ percent(selection?.analysis.core_pixels ? selection.analysis.unclassified_pixels * 100 / selection.analysis.core_pixels : null) }}。
              有效岩心面积 {{ percent(selection ? selection.analysis.core_pixels * 100 / (selection.analysis.image_width * selection.analysis.image_height) : null) }}</p>
          </div>
        </div>
      </section>
    </div>

    <aside class="surface side-analysis" aria-label="统计分析" v-loading="detailLoading">
      <el-tabs v-model="tab">
      <el-tab-pane label="矿物统计" name="stats">
        <div v-if="selection">
          <div class="stats-header">
            <h2 class="panel-title">{{ roiRegion ? '选区' : '整图' }}矿物分类面积统计 · {{ selection.analysis.box_code }} 箱</h2>
            <div class="analysis-actions"><el-checkbox v-model="includeZeros">显示未检出矿物</el-checkbox>
              <el-checkbox v-model="showPixelCounts">显示像元数</el-checkbox></div>
          </div>
          <p v-if="roiLoading" class="muted">正在统计选区…</p>
          <el-alert v-else-if="roiError" :title="roiError" type="error" :closable="false" />
          <p v-else-if="roiStats && !roiStats.core_pixels" class="muted">选区未覆盖有效岩心，请重新选择。</p>
          <div v-else class="stats-grid">
            <Chart :option="chartOption" label="矿物分类面积占比横向柱状图"
              :style="{ height: Math.max(200, displayedStats.length * 24 + 40) + 'px' }" @select="choose" />
            <el-table :data="displayedStats" size="small" highlight-current-row
              :row-class-name="({ row }) => highlight === row.class_code ? 'highlighted-stat' : ''"
              @row-click="row => choose(row.class_code)">
              <el-table-column label="矿物类别" min-width="135">
                <template #default="{ row }">
                  <button class="stat-button" @click.stop="choose(row.class_code)">
                    <i class="swatch" :style="{ background: rgb(colorMap.get(row.class_code)?.rgb) }"></i>
                    {{ row.mineral_name }} <small v-if="!row.pixel_count">未检出</small>
                  </button>
                </template>
              </el-table-column>
              <el-table-column v-if="showPixelCounts" label="分类像元数" align="right" min-width="100">
                <template #default="{ row }">{{ number(row.pixel_count) }}</template>
              </el-table-column>
              <el-table-column label="分类面积占比" align="right" min-width="110">
                <template #default="{ row }">{{ percent(row.area_pct) }}</template>
              </el-table-column>
            </el-table>
          </div>
          <p v-if="absent.length && !roiLoading && !roiError" class="muted">未参与该组解译：{{ absent.map((item) => item.mineral_name).join('、') }}（—）</p>
        </div>
        <el-empty v-else description="暂无矿物统计" :image-size="56" />
      </el-tab-pane>
      <el-tab-pane label="分布剖面" name="profile" lazy>
        <div v-loading="profileLoading && !!selected">
          <el-alert v-if="profileError" :title="profileError" type="error" :closable="false" />
          <Profile v-else-if="profile && rasterState && tab === 'profile'" :profile="profile" :classes="rasterState.meta.classes"
            :selected-row="pixel?.row" :highlight="highlight" />
          <el-empty v-else-if="!profileLoading || !selected" description="暂无分布剖面" :image-size="56" />
        </div>
      </el-tab-pane>
      <el-tab-pane label="反射率光谱" name="spectrum">
        <el-empty description="暂无与当前解译记录可靠关联的反射率光谱" :image-size="56" />
      </el-tab-pane>
      <el-tab-pane label="专业参数" name="parameters">
        <template v-if="rasterState">
          <h2 class="panel-title">ENVI 分类文件参数</h2>
          <dl class="metadata parameter-grid">
            <div v-for="(value, key) in rasterState.meta.parameters" :key="key"><dt>{{ labels[key] }}</dt><dd>{{ value }}</dd></div>
          </dl>
        </template>
        <el-empty v-else description="暂无分类文件参数" :image-size="56" />
      </el-tab-pane>
      <el-tab-pane label="原始文件" name="files">
        <ul v-if="selection?.files.length" class="file-list">
          <li v-for="row in selection.files" :key="row.file_id">
            <div class="file-head">
              <span class="file-type">{{ row.file_type }}</span>
              <strong class="file-name" :title="row.file_name">{{ row.file_name }}</strong>
              <a :href="api.fileUrl(row.file_id)" download>下载</a>
            </div>
            <div class="file-meta">
              <span>{{ number(row.file_size) }} 字节</span>
              <span class="file-hash" :title="'SHA256 ' + row.file_hash">SHA256 {{ row.file_hash }}</span>
            </div>
          </li>
        </ul>
        <el-empty v-else description="暂无原始文件" :image-size="56" />
      </el-tab-pane>
      </el-tabs>
    </aside>
  </div>
</template>

