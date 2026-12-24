<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import Filters from '../components/Filters.vue'
import MatchedRecords from '../components/MatchedRecords.vue'
import { api } from '../api'
import { filterLabels, filtersFrom, interval, number } from '../format'

const route = useRoute()
const router = useRouter()
const tableRef = ref(null)
const summary = ref(null)
const minerals = ref([])
const data = ref(null)
const error = ref('')
const initError = ref('')
const loading = ref(false)
const overviewFilters = computed(() => filtersFrom(route.query, true))
const recordFilters = computed(() => filtersFrom(route.query))
const hasFilters = computed(() => Object.keys(overviewFilters.value).length > 0)
const hasRecordFilters = computed(() => Object.keys(recordFilters.value).length > 0)
const selectedMineralName = computed(() => minerals.value.find((item) => String(item.mineral_id) === recordFilters.value.mineral_id)?.mineral_name ?? '')
const page = computed(() => Math.max(1, Number.parseInt(route.query.page, 10) || 1))
const pageSize = computed(() => [10, 20, 50, 100].includes(Number(route.query.size)) ? Number(route.query.size) : 10)
const summaryItems = [
  ['borehole_count', '全库钻孔', '个'], ['analysis_count', '全库解译记录', '条'],
  ['scanned_length', '已扫描岩心总长', 'm'], ['mineral_count', '目标矿物类别', '类'],
]
const sortProps = ['borehole_name', 'borehole_code', 'source_scope', 'analysis_count', 'first_depth', 'match_count']
const sort = computed(() => sortProps.includes(route.query.sort) ? route.query.sort : 'borehole_name')
const order = computed(() => route.query.order === 'desc' ? 'desc' : 'asc')
const expanded = ref([])
const initial = new AbortController()
let syncingSort = false

onMounted(async () => {
  try {
    [summary.value, minerals.value] = await Promise.all([api.summary(initial.signal), api.minerals(initial.signal)])
  } catch (e) {
    if (!initial.signal.aborted) initError.value = e.message
  }
})
onUnmounted(() => initial.abort())

watch([sort, order], async ([prop, direction]) => {
  await nextTick()
  if (!tableRef.value) return
  syncingSort = true
  tableRef.value.sort(prop, direction === 'desc' ? 'descending' : 'ascending')
  syncingSort = false
})

watch(() => route.fullPath, async (_, __, cleanup) => {
  if (route.name !== 'overview') return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  loading.value = true
  error.value = ''
  try {
    const result = await api.holes({
      ...overviewFilters.value, sort: sort.value, order: order.value,
      offset: (page.value - 1) * pageSize.value, limit: pageSize.value,
    }, controller.signal)
    if (controller.signal.aborted) return
    const lastPage = Math.max(1, Math.ceil(result.borehole_count / pageSize.value))
    if (page.value > lastPage) {
      router.replace({ name: 'overview', query: { ...route.query, page: lastPage } })
      return
    }
    data.value = result
    expanded.value = result.items.length === 1 ? [result.items[0].borehole_id] : []
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })

function apply(filters) {
  router.push({ name: 'overview', query: {
    ...filters, size: pageSize.value === 10 ? undefined : pageSize.value,
    sort: route.query.sort, order: route.query.order,
  } })
}
function remove(key) {
  const filters = { ...overviewFilters.value }
  delete filters[key]
  if (key === 'mineral_id') delete filters.min_area_pct
  apply(filters)
}
function setPage(value) {
  router.push({ name: 'overview', query: { ...route.query, page: value === 1 ? undefined : value } })
}
function setSize(value) {
  router.replace({ name: 'overview', query: { ...route.query, page: undefined, size: value === 10 ? undefined : value } })
}
function setSort({ prop, order: direction }) {
  if (syncingSort) return
  const nextSort = direction ? prop : 'borehole_name'
  const nextOrder = direction === 'descending' ? 'desc' : 'asc'
  if (nextSort === sort.value && nextOrder === order.value) return
  router.replace({ name: 'overview', query: {
    ...route.query, page: undefined,
    sort: direction ? prop : undefined,
    order: direction === 'descending' ? 'desc' : undefined,
  } })
}
function toggleRow(row, _, event) {
  if (event?.target?.closest('a, button')) return
  const id = row.borehole_id
  if (expanded.value.includes(id)) expanded.value = expanded.value.filter((item) => item !== id)
  else expanded.value = [...expanded.value, id]
}
function detailLink(hole, analysisId) {
  return { name: 'detail', params: { id: hole.borehole_id }, query: {
    ...recordFilters.value, analysis: analysisId, back: route.fullPath,
  } }
}
function tag(key, value) {
  if (key === 'mineral_id') return minerals.value.find((item) => String(item.mineral_id) === value)?.mineral_name ?? value
  if (key === 'min_area_pct') return '≥ ' + value + '%'
  if (key.startsWith('depth_')) return value + ' m'
  return value
}
</script>

<template>
  <el-alert v-if="initError" :title="initError" type="error" :closable="false" class="top-alert" />
  <section class="summary-strip" aria-label="全库数据概况">
    <div v-for="[key, title, unit] in summaryItems" :key="key" class="summary-item">
      <span>{{ title }}</span>
      <div><strong>{{ number(summary?.[key]) }}</strong><small>{{ unit }}</small></div>
    </div>
  </section>

  <section class="surface overview-filters" aria-label="查询筛选">
    <Filters :filters="overviewFilters" :minerals="minerals" :sources="summary?.source_scopes" @apply="apply" />
  </section>

  <div v-if="hasFilters" class="result-strip">
    <span>匹配钻孔 <strong>{{ number(data?.borehole_count) }}</strong> 个，匹配记录 <strong>{{ number(data?.analysis_count) }}</strong> 条</span>
    <div class="active-filters">
      <el-tag v-for="(value, key) in overviewFilters" :key="key" size="small" closable effect="plain" @close="remove(key)">
        {{ filterLabels[key] }}：{{ tag(key, value) }}
      </el-tag>
      <button type="button" class="link-inline" @click="apply({})">清空筛选</button>
    </div>
  </div>

  <section class="surface overview-table" aria-label="钻孔列表" v-loading="loading">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-else ref="tableRef" :data="data?.items ?? []" row-key="borehole_id" :expand-row-keys="expanded"
      :default-sort="{ prop: sort, order: order === 'desc' ? 'descending' : 'ascending' }"
      @sort-change="setSort" @row-click="toggleRow"
      @expand-change="(_, rows) => expanded = rows.map((row) => row.borehole_id)">
      <template #empty>
        <div class="table-empty-state">
          <p>没有匹配的钻孔</p>
          <el-button v-if="hasFilters" size="small" @click="apply({})">清空筛选条件</el-button>
        </div>
      </template>
      <el-table-column type="expand" width="44">
        <template #default="{ row }">
          <MatchedRecords :hole="row" :filters="recordFilters" :link="detailLink" :mineral-name="selectedMineralName" />
        </template>
      </el-table-column>
      <el-table-column label="钻孔名称" prop="borehole_name" min-width="118" sortable="custom">
        <template #default="{ row }">
          <RouterLink :to="detailLink(row)" class="hole-name-link">{{ row.borehole_name }}</RouterLink>
        </template>
      </el-table-column>
      <el-table-column label="钻孔编号" prop="borehole_code" min-width="130" sortable="custom" />
      <el-table-column label="数据来源" prop="source_scope" min-width="110" sortable="custom" />
      <el-table-column :prop="hasRecordFilters ? 'match_count' : 'analysis_count'"
        :label="hasRecordFilters ? '匹配 / 总记录' : '解译记录'" min-width="126" align="center" sortable="custom">
        <template #default="{ row }">
          <span v-if="hasRecordFilters" class="record-ratio"
            :title="`匹配 ${number(row.match_count)} 条 / 共 ${number(row.analysis_count)} 条（点击行展开）`">
            <strong>{{ number(row.match_count) }}</strong><small> / {{ number(row.analysis_count) }}</small>
          </span>
          <span v-else class="record-total" title="点击行展开记录">{{ number(row.analysis_count) }} 条</span>
        </template>
      </el-table-column>
      <el-table-column prop="first_depth" min-width="196" sortable="custom">
        <template #header>
          <el-tooltip content="全孔扫描覆盖区间（重叠与相邻区间已合并），不受当前筛选影响" placement="top">
            <span>扫描覆盖（全孔）</span>
          </el-tooltip>
        </template>
        <template #default="{ row }">
          <el-tooltip v-if="row.intervals.length > 2" placement="top" :show-after="150">
            <template #content>
              <div class="interval-list">
                <div v-for="([from, to], index) in row.intervals" :key="index">{{ interval(from, to) }}</div>
                <div class="interval-list-note">{{ row.analysis_count }} 条记录合并为 {{ row.intervals.length }} 段（相邻或重叠区间已合并）</div>
              </div>
            </template>
            <span class="interval-brief">
              {{ row.intervals.slice(0, 2).map(([from, to]) => interval(from, to)).join('、') }}
              <small>共 {{ row.intervals.length }} 段</small>
            </span>
          </el-tooltip>
          <span v-else>{{ row.intervals.map(([from, to]) => interval(from, to)).join('、') || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="148" align="center">
        <template #default="{ row }">
          <div class="table-actions center">
            <RouterLink :to="detailLink(row)">查看详情</RouterLink>
            <RouterLink :to="{ name: 'analysis', query: { tab: 'longitudinal', hole: row.borehole_id } }">纵向分布</RouterLink>
          </div>
        </template>
      </el-table-column>
    </el-table>
  </section>

  <el-pagination class="overview-pagination" background :current-page="page" :page-size="pageSize"
    :total="data?.borehole_count ?? 0" :page-sizes="[10, 20, 50, 100]"
    layout="total, sizes, prev, pager, next" @update:current-page="setPage" @update:page-size="setSize" />
</template>
