<script setup>
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../api'
import { chartOptions, depthBody, detailLink, percentageChange, recordLabel, shortLabel, readAnalysisState, saveAnalysisState } from '../../analysis'
import { interval, percent } from '../../format'
import Chart from '../Chart.vue'

const props = defineProps({ reference: Object, holes: Array, added: Array })
const emit = defineEmits(['pick', 'add', 'compare'])
const route = useRoute()
const defaults = () => ({ scope: 'all', borehole_id: null, depth_from: '', depth_to: '', limit: '10' })
const saved = readAnalysisState('similarOptions', {})
const form = reactive({ ...defaults(), ...saved.form })
const dirty = ref(false)
const showZeros = ref(false)
let restoredSelection = saved.selected
const results = ref(null)
const selected = ref(null)
const error = ref('')
const loading = ref(false)
let request
const ranked = computed(() => results.value?.items.map((item, i) => ({ ...item, rank: item.similarity == null ? null : i + 1 })) ?? [])

function clear() {
  request?.abort()
  results.value = null
  selected.value = null
  error.value = ''
  loading.value = false
}
function reset() { Object.assign(form, defaults()); clear(); if (props.reference) run() }
watch(form, () => {
  saveAnalysisState('similarOptions', { form: { ...form }, selected: selected.value?.record.analysis_id })
  clear()
  dirty.value = !!props.reference
}, { deep: true, flush: 'sync' })
watch(() => props.reference?.analysis_id, (id, previous) => {
  if (!id) { clear(); return }
  if (previous) restoredSelection = null
  run()
}, { immediate: true })
watch(selected, item => {
  if (item) saveAnalysisState('similarOptions', { form: { ...form }, selected: item.record.analysis_id })
})
onUnmounted(() => request?.abort())

async function run() {
  clear()
  dirty.value = false
  if (!props.reference) return
  const controller = new AbortController()
  request = controller
  loading.value = true
  try {
    if (form.scope === 'borehole' && !form.borehole_id) throw new Error('请选择候选钻孔')
    const limit = Number(form.limit)
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) throw new Error('返回数量须为 1 至 100 的整数')
    const data = await api.similar({
      reference_id: props.reference.analysis_id, ...depthBody(form),
      scope: form.scope, borehole_id: form.scope === 'borehole' ? form.borehole_id : null, limit: Number(form.limit),
    }, controller.signal)
    if (!controller.signal.aborted) {
      results.value = data
      selected.value = data.items.find(item => item.record.analysis_id === restoredSelection && item.similarity != null)
        ?? data.items.find(item => item.similarity != null) ?? null
      restoredSelection = null
    }
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

const differences = computed(() => {
  if (!selected.value) return []
  const a = results.value.reference, b = selected.value.record
  const keys = new Set([...Object.keys(a.composition), ...Object.keys(b.composition)])
  const entries = [...keys].sort((x, y) => Number(x) - Number(y)).map((key) => ({
    name: (a.composition[key] ?? b.composition[key]).name,
    before: a.composition[key]?.area_pct ?? null, after: b.composition[key]?.area_pct ?? null,
  }))
  return [...entries, { name: '未定类', before: a.unclassified_pct, after: b.unclassified_pct }]
    .filter(row => showZeros.value || row.before !== 0 || row.after !== 0)
    .map((row) => ({ ...row, delta: row.before == null || row.after == null ? null : row.after - row.before }))
    .sort((a, b) => (b.delta == null ? -1 : Math.abs(b.delta)) - (a.delta == null ? -1 : Math.abs(a.delta)))
})

// 共同检出的主要矿物按两条记录中较低的面积占比降序显示。
function commonMinerals(record) {
  const reference = results.value.reference.composition
  return Object.values(record.composition)
    .map((item) => ({ name: item.name, common: Math.min(item.area_pct, reference[item.mineral_id]?.area_pct ?? 0) }))
    .filter((item) => item.common > 0).sort((a, b) => b.common - a.common)
    .slice(0, 3).map((item) => item.name).join('、') || '—'
}
const chart = computed(() => !selected.value ? {} : chartOptions(differences.value.map((row) => row.name), [
  { name: '参考 · ' + shortLabel(results.value.reference), data: differences.value.map((row) => row.before), itemStyle: { color: '#2066ba' } },
  { name: '候选 · ' + shortLabel(selected.value.record), data: differences.value.map((row) => row.after), itemStyle: { color: '#cc8a42' } },
], false, true))
const quality = computed(() => selected.value && (
  (results.value.reference.unclassified_pct ?? 0) >= 50 || (selected.value.record.unclassified_pct ?? 0) >= 50
))
</script>

<template>
  <section class="surface analysis-section">
    <h2 class="panel-title">参考岩心与检索条件</h2>
    <div class="analysis-toolbar">
      <span>参考岩心</span><strong>{{ reference ? recordLabel(reference) : '请选择参考岩心' }}</strong>
      <el-button @click="emit('pick')">选择参考岩心</el-button>
      <RouterLink v-if="reference" :to="detailLink(reference, route.fullPath)">查看详情</RouterLink>
    </div>
    <form class="analysis-toolbar" @submit.prevent="run">
      <label>候选范围 <select v-model="form.scope"><option value="all">全部钻孔</option>
        <option value="same">参考岩心所在钻孔</option><option value="borehole">指定钻孔</option></select></label>
      <el-select v-if="form.scope === 'borehole'" v-model="form.borehole_id" aria-label="候选钻孔" placeholder="选择候选钻孔">
        <el-option v-for="hole in holes" :key="hole.borehole_id" :label="hole.borehole_name + ' · ' + hole.borehole_code" :value="hole.borehole_id" />
      </el-select>
<details class="advanced-options"><summary>高级筛选</summary><div class="analysis-toolbar">
        <label>起始深度 (m) <el-input v-model="form.depth_from" type="number" step="any" placeholder="不限" /></label>
        <label>终止深度 (m) <el-input v-model="form.depth_to" type="number" step="any" placeholder="不限" /></label>
        <label>返回数量 <el-input v-model="form.limit" type="number" min="1" max="100" step="1" required /></label>
      </div></details>
      <el-button type="primary" native-type="submit" :disabled="!reference" :loading="loading">查询</el-button>
      <el-button @click="reset">重置</el-button>
    </form>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <p v-if="dirty" class="analysis-warning">检索条件已修改，请重新查询。</p>
    <p v-else-if="loading" class="muted">正在查找相似岩心…</p>
    <p v-else-if="reference && !results && !error" class="muted">已选择参考岩心，等待查询。</p>
    <div v-if="results" class="analysis-summary">候选岩心 {{ results.candidate_count }} 条 · 可比较 {{ results.comparable_count }} 条
      · 不可比 {{ results.incomparable_count }} 条 · 返回 {{ ranked.length }} 条</div>
  </section>
  <div class="similar-layout">
    <section class="surface analysis-section">
      <div class="analysis-heading"><h2 class="panel-title">相似岩心检索结果</h2>
        <el-button link type="primary" @click="emit('compare')">前往多岩心对比</el-button></div>
      <p v-if="results && !results.comparable_count" class="analysis-warning">当前没有可比较记录，请调整查找范围或查看不可比原因。</p>
      <el-table :data="ranked" size="small" row-key="record.analysis_id"
        :current-row-key="selected?.record.analysis_id" highlight-current-row @row-click="selected = $event"
        :empty-text="loading ? '正在查找' : dirty ? '请更新查询结果' : results ? '没有匹配记录，请调整查找范围' : error ? '查询失败，请重试' : reference ? '等待查询' : '请选择参考岩心'">
        <el-table-column label="排名" width="55"><template #default="{ row }">{{ row.rank ?? '—' }}</template></el-table-column>
        <el-table-column label="钻孔名称" prop="record.borehole_name" min-width="92" />
        <el-table-column label="箱号" prop="record.box_code" min-width="66" />
        <el-table-column label="扫描深度" min-width="96"><template #default="{ row }">{{ interval(row.record.depth_from, row.record.depth_to) }}</template></el-table-column>
        <el-table-column label="组成相似度" min-width="116">
          <template #default="{ row }">
            <template v-if="row.similarity != null"><strong class="similar-score">{{ percent(row.similarity * 100) }}</strong>
              <div class="composition-bar"><span :style="{ width: row.similarity * 100 + '%', background: '#176ac6' }" /></div>
            </template>
            <span v-else :title="row.reason">不可比</span>
          </template>
        </el-table-column>
        <el-table-column label="数据质量" min-width="104">
          <template #default="{ row }">
            <span :title="row.reason || ''">{{ row.record.unclassified_pct == null ? '统计缺失' : '未定类 ' + percent(row.record.unclassified_pct) }}</span>
            <small v-if="row.record.unclassified_pct >= 50" class="quality-note">未定类偏高</small>
            <small v-if="row.different_version" class="quality-note">不同解译版本</small>
          </template>
        </el-table-column>
        <el-table-column label="主要共同矿物" min-width="105">
          <template #default="{ row }">{{ commonMinerals(row.record) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="141">
          <template #default="{ row }"><div class="table-actions"><RouterLink :to="detailLink(row.record, route.fullPath)" @click.stop>查看详情</RouterLink>
            <el-button link type="primary" :disabled="added?.includes(row.record.analysis_id)" @click.stop="emit('add', row.record)">{{ added?.includes(row.record.analysis_id) ? '已加入' : '加入对比' }}</el-button></div></template>
        </el-table-column>
      </el-table>
    </section>
    <section class="surface analysis-section">
      <h2 class="panel-title">匹配依据</h2>
      <template v-if="selected">
        <dl class="metadata">
          <div><dt>参考岩心</dt><dd>{{ recordLabel(results.reference) }}</dd></div>
          <div><dt>候选岩心</dt><dd>{{ recordLabel(selected.record) }}</dd></div>
          <div><dt>组成相似度</dt><dd>{{ selected.similarity == null ? selected.reason : percent(selected.similarity * 100) }}</dd></div>
        </dl>
        <p v-if="quality" class="analysis-warning">参考或候选记录的未定类比例达到 50%，请留意数据质量。</p>
        <p v-if="selected.different_version" class="analysis-warning">两条记录的解译版本不同，方法可比性尚未核验。</p>
        <p>主要共同矿物 {{ commonMinerals(selected.record) }}</p>
        <p v-if="selected.similarity == null" class="analysis-warning">{{ selected.reason }}</p>
        <el-checkbox v-model="showZeros">显示未检出矿物</el-checkbox>
        <Chart :option="chart" label="参考和候选矿物组成对比" :style="{ height: Math.max(230, differences.length * 42 + 70) + 'px' }" />
        <el-table :data="differences" size="small">
          <el-table-column label="矿物名称" prop="name" min-width="86" />
          <el-table-column label="参考占比" min-width="85"><template #default="{ row }">{{ percent(row.before) }}</template></el-table-column>
          <el-table-column label="候选占比" min-width="85"><template #default="{ row }">{{ percent(row.after) }}</template></el-table-column>
          <el-table-column label="差值（候选减参考）" min-width="126"><template #default="{ row }">{{ percentageChange(row.delta) }}</template></el-table-column>
        </el-table>
        <details class="advanced-options"><summary>计算说明</summary><p class="muted">组成相似度为 1 − Bray–Curtis 差异度。计算要求目标矿物集合一致、双方组成有效且非零。未定类比例单独展示。</p></details>
        <p class="muted">相似度仅反映矿物分类组成的相似程度，不代表相同岩性或地质成因。</p>
      </template>
      <p v-else class="muted">选择候选记录以查看组成对比。</p>
    </section>
  </div>
</template>

