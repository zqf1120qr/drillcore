<script setup>
import { computed, nextTick, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDown, ArrowUp, QuestionFilled, RefreshRight, Search } from '@element-plus/icons-vue'
import { api } from '../../api'
import {
  chartOptions, depthBody, detailLink, mineralColor, recordLabel,
  shortLabel, signedDelta, unclassified, readAnalysisState, saveAnalysisState,
} from '../../analysis'
import { interval, percent } from '../../format'
import Chart from '../Chart.vue'

const props = defineProps({ reference: Object, holes: Array, added: Array })
const emit = defineEmits(['pick', 'add', 'compare', 'compare-pair'])
const route = useRoute()
const defaults = () => ({ scope: 'all', borehole_id: null, depth_from: '', depth_to: '', limit: '10' })
const saved = readAnalysisState('similarOptions', {})
const form = reactive({ ...defaults(), ...saved.form })
const detailView = ref(saved.detailView === 'chart' ? 'chart' : 'table')
const dirty = ref(false)
const showZeros = ref(false)
const advancedCount = computed(() =>
  (form.depth_from !== '' && form.depth_from != null ? 1 : 0)
  + (form.depth_to !== '' && form.depth_to != null ? 1 : 0)
  + (String(form.limit) !== '10' ? 1 : 0))
const showAdvanced = ref(advancedCount.value > 0)
let restoredSelection = saved.selected
let suppressDirty = false
const results = ref(null)
const selected = ref(null)
const error = ref('')
const loading = ref(false)
let request

const ranked = computed(() => results.value?.items.map((item, i) => ({
  ...item, rank: item.similarity == null ? null : i + 1,
})) ?? [])

function persist() {
  saveAnalysisState('similarOptions', {
    form: { ...form },
    selected: selected.value?.record.analysis_id,
    detailView: detailView.value,
  })
}

function clearResults() {
  request?.abort()
  results.value = null
  selected.value = null
  error.value = ''
  loading.value = false
}

function reset() {
  suppressDirty = true
  Object.assign(form, defaults())
  nextTick(() => { suppressDirty = false })
  if (props.reference) run()
  else clearResults()
}

function onScopeChange(val) {
  suppressDirty = true
  if (val !== 'borehole') form.borehole_id = null
  nextTick(() => { suppressDirty = false })
  if (val !== 'borehole' || form.borehole_id) run()
}

watch([() => form.depth_from, () => form.depth_to, () => form.limit], () => {
  persist()
  if (suppressDirty || !results.value) return
  dirty.value = !!props.reference
})
watch(detailView, persist)
watch(() => props.reference?.analysis_id, (id, previous) => {
  if (!id) { clearResults(); return }
  if (previous) restoredSelection = null
  run()
}, { immediate: true })
watch(selected, (item) => { if (item) persist() })
onUnmounted(() => request?.abort())

async function run() {
  request?.abort()
  dirty.value = false
  error.value = ''
  if (!props.reference) return
  const controller = new AbortController()
  request = controller
  loading.value = true
  try {
    if (form.scope === 'borehole' && !form.borehole_id) throw new Error('请选择候选钻孔')
    const limit = Number(form.limit)
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) throw new Error('返回数量须为 1 至 100 的整数')
    const data = await api.similar({
      reference_id: props.reference.analysis_id,
      ...depthBody(form),
      scope: form.scope,
      borehole_id: form.scope === 'borehole' ? form.borehole_id : null,
      limit,
    }, controller.signal)
    if (!controller.signal.aborted) {
      results.value = data
      const prevId = restoredSelection ?? selected.value?.record.analysis_id
      selected.value = data.items.find(item => item.record.analysis_id === prevId)
        ?? data.items.find(item => item.similarity != null)
        ?? data.items[0] ?? null
      restoredSelection = null
    }
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

const differences = computed(() => {
  if (!selected.value || !results.value) return []
  const a = results.value.reference
  const b = selected.value.record
  const keys = new Set([...Object.keys(a.composition), ...Object.keys(b.composition)])
  const entries = [...keys].sort((x, y) => Number(x) - Number(y)).map((key) => ({
    mineral_id: (a.composition[key] ?? b.composition[key]).mineral_id,
    name: (a.composition[key] ?? b.composition[key]).name,
    before: a.composition[key]?.area_pct ?? null,
    after: b.composition[key]?.area_pct ?? null,
  }))
  return [...entries, { mineral_id: unclassified, name: '未定类', before: a.unclassified_pct, after: b.unclassified_pct }]
    .filter(row => showZeros.value || row.before !== 0 || row.after !== 0)
    .map((row) => ({ ...row, delta: row.before == null || row.after == null ? null : row.after - row.before }))
    .sort((x, y) => (y.delta == null ? -1 : Math.abs(y.delta)) - (x.delta == null ? -1 : Math.abs(x.delta)))
})

function commonMinerals(record) {
  if (!results.value) return '—'
  const refComp = results.value.reference.composition
  return Object.values(record.composition)
    .map((item) => ({ name: item.name, common: Math.min(item.area_pct, refComp[item.mineral_id]?.area_pct ?? 0) }))
    .filter((item) => item.common > 0).sort((a, b) => b.common - a.common)
    .slice(0, 3).map((item) => item.name).join('、') || '—'
}

const chart = computed(() => !selected.value || !results.value ? {} : chartOptions(
  differences.value.map((row) => row.name),
  [
    { name: '参考 · ' + shortLabel(results.value.reference), data: differences.value.map((row) => row.before), itemStyle: { color: '#2066ba' } },
    { name: '候选 · ' + shortLabel(selected.value.record), data: differences.value.map((row) => row.after), itemStyle: { color: '#cc8a42' } },
  ],
  false,
  true,
))

const qualityWarning = computed(() => {
  if (!selected.value || !results.value) return ''
  const notes = []
  if ((results.value.reference.unclassified_pct ?? 0) >= 50 || (selected.value.record.unclassified_pct ?? 0) >= 50) {
    notes.push('参考或候选未定类比例 ≥ 50%，请留意数据质量')
  }
  if (selected.value.different_version) {
    notes.push('两条记录解译版本不同，方法可比性尚未核验')
  }
  return notes.join('；')
})
</script>

<template>
  <section v-if="!reference" class="surface analysis-empty-card">
    <el-empty description="请先选择一条参考岩心，查找矿物组成最相近的岩心区段">
      <el-button type="primary" @click="emit('pick')">选择参考岩心</el-button>
    </el-empty>
  </section>

  <template v-else>
    <section class="surface analysis-section">
      <div class="similar-top-row">
        <div class="similar-ref-bar">
          <span class="muted">参考岩心</span>
          <strong>{{ recordLabel(reference) }}</strong>
          <div class="table-actions">
            <el-button size="small" @click="emit('pick')">更换</el-button>
            <RouterLink :to="detailLink(reference, route.fullPath)">查看详情</RouterLink>
          </div>
        </div>
        <form class="similar-query-primary" @submit.prevent="run">
          <label class="query-field">
            <span>候选范围</span>
            <el-select v-model="form.scope" aria-label="候选范围" @change="onScopeChange">
              <el-option label="全部钻孔" value="all" />
              <el-option label="当前钻孔" value="same" />
              <el-option label="指定钻孔" value="borehole" />
            </el-select>
          </label>
          <el-select v-if="form.scope === 'borehole'" v-model="form.borehole_id" class="similar-hole-select"
            aria-label="候选钻孔" placeholder="选择候选钻孔" filterable @change="run">
            <el-option v-for="hole in holes" :key="hole.borehole_id"
              :label="hole.borehole_name + ' · ' + hole.borehole_code" :value="hole.borehole_id" />
          </el-select>
          <div class="filter-actions">
            <el-button type="primary" native-type="submit" :icon="Search" :loading="loading">查询</el-button>
            <el-button native-type="button" :icon="RefreshRight" @click="reset">重置</el-button>
            <el-button native-type="button" :type="advancedCount ? 'primary' : 'default'"
              :plain="Boolean(advancedCount)" :aria-expanded="showAdvanced"
              @click="showAdvanced = !showAdvanced">
              高级筛选<template v-if="advancedCount"> ({{ advancedCount }})</template>
              <el-icon class="el-icon--right"><ArrowUp v-if="showAdvanced" /><ArrowDown v-else /></el-icon>
            </el-button>
          </div>
        </form>
      </div>

      <div v-if="showAdvanced" class="filters-advanced similar-advanced">
        <div class="depth-field">
          <span>扫描深度</span>
          <div class="depth-inputs">
            <el-input v-model="form.depth_from" type="number" step="any" placeholder="起始（m）" aria-label="起始深度" />
            <span aria-hidden="true">–</span>
            <el-input v-model="form.depth_to" type="number" step="any" placeholder="终止（m）" aria-label="终止深度" />
          </div>
        </div>
        <label class="query-field">
          <span>返回数量</span>
          <el-input v-model="form.limit" type="number" min="1" max="100" step="1" placeholder="10" aria-label="返回数量" />
        </label>
      </div>

      <div v-if="dirty" class="analysis-warning analysis-warning-bar">
        <span>检索条件已修改，当前展示为上次结果。</span>
        <button type="button" class="link-inline" @click="run">立即更新</button>
      </div>
      <el-alert v-if="error" :title="error" type="error" :closable="false" class="top-alert" />
    </section>

    <div class="similar-layout" v-loading="loading">
      <section class="surface analysis-section">
        <div class="analysis-heading">
          <div class="similar-result-title">
            <h2 class="panel-title">检索结果</h2>
            <span v-if="results" class="muted similar-brief">
              可比 {{ results.comparable_count }} / 候选 {{ results.candidate_count }} · 返回 {{ ranked.length }} 条
            </span>
          </div>
          <el-button link type="primary" @click="emit('compare')">
            多岩心对比<template v-if="added?.length">（{{ added.length }}）</template>
          </el-button>
        </div>
        <p v-if="results && !results.comparable_count" class="analysis-warning">当前没有可比较记录，请调整查找范围或查看不可比原因。</p>
        <el-table :data="ranked" size="small" row-key="record.analysis_id"
          :current-row-key="selected?.record.analysis_id" highlight-current-row @row-click="selected = $event"
          :empty-text="loading ? '正在查找…' : error ? '查询失败，请重试' : '没有匹配记录，请调整查找范围'">
          <el-table-column label="排名" width="52" align="center">
            <template #default="{ row }">{{ row.rank ?? '—' }}</template>
          </el-table-column>
          <el-table-column label="岩心区段" min-width="145">
            <template #default="{ row }">
              <div class="similar-core-cell">
                <strong>{{ row.record.borehole_name }} · {{ row.record.box_code }}箱</strong>
                <small class="muted tabular-num">{{ interval(row.record.depth_from, row.record.depth_to) }}</small>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="组成相似度" min-width="106">
            <template #default="{ row }">
              <template v-if="row.similarity != null">
                <strong class="similar-score tabular-num">{{ percent(row.similarity * 100) }}</strong>
                <div class="composition-bar"><span :style="{ width: row.similarity * 100 + '%', background: '#176ac6' }" /></div>
              </template>
              <span v-else class="muted" :title="row.reason">不可比</span>
            </template>
          </el-table-column>
          <el-table-column label="主要共同矿物" min-width="100">
            <template #default="{ row }">{{ commonMinerals(row.record) }}</template>
          </el-table-column>
          <el-table-column label="数据质量" min-width="108">
            <template #default="{ row }">
              <div class="similar-quality-cell">
                <span class="tabular-num" :title="row.reason || ''">
                  {{ row.record.unclassified_pct == null ? '统计缺失' : '未定类 ' + percent(row.record.unclassified_pct) }}
                </span>
                <div v-if="row.record.unclassified_pct >= 50 || row.different_version" class="similar-quality-tags">
                  <span v-if="row.record.unclassified_pct >= 50" class="quality-pill">偏高</span>
                  <span v-if="row.different_version" class="quality-pill">跨版本</span>
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="112" align="center">
            <template #default="{ row }">
              <div class="table-actions center">
                <RouterLink :to="detailLink(row.record, route.fullPath)" @click.stop>详情</RouterLink>
                <el-button link type="primary" :disabled="added?.includes(row.record.analysis_id)"
                  @click.stop="emit('add', row.record)">
                  {{ added?.includes(row.record.analysis_id) ? '已加入' : '对比' }}
                </el-button>
              </div>
            </template>
          </el-table-column>
        </el-table>
      </section>

      <section class="surface analysis-section">
        <div class="analysis-heading similar-match-head">
          <h2 class="panel-title">匹配依据
            <el-tooltip content="组成相似度 = 1 − Bray–Curtis 差异度（要求目标矿物集合一致且组成有效非零，未定类单独展示）。相似度仅反映矿物分类组成相近度，不代表相同岩性或地质成因。" placement="top">
              <el-icon class="help-icon" tabindex="0" aria-label="计算说明"><QuestionFilled /></el-icon>
            </el-tooltip>
          </h2>
          <el-button v-if="selected && results" size="small" type="primary" plain
            @click="emit('compare-pair', [results.reference, selected.record])">对比这两条</el-button>
        </div>

        <template v-if="selected && results">
          <div class="similar-match-summary">
            <div class="similar-match-candidate">
              <span class="muted">候选</span>
              <strong>{{ recordLabel(selected.record) }}</strong>
            </div>
            <span class="similar-match-score tabular-num" :class="{ incomparable: selected.similarity == null }">
              {{ selected.similarity == null ? '不可比' : percent(selected.similarity * 100) }}
            </span>
          </div>
          <p v-if="selected.similarity == null && selected.reason" class="analysis-warning">{{ selected.reason }}</p>
          <p v-if="qualityWarning" class="analysis-warning">{{ qualityWarning }}</p>

          <div class="similar-detail-controls">
            <div class="view-toggle" role="group" aria-label="差异展示方式">
              <button type="button" :class="{ selected: detailView === 'table' }"
                :aria-pressed="detailView === 'table'" @click="detailView = 'table'">明细表</button>
              <button type="button" :class="{ selected: detailView === 'chart' }"
                :aria-pressed="detailView === 'chart'" @click="detailView = 'chart'">对比图</button>
            </div>
            <el-checkbox v-model="showZeros">含未检出</el-checkbox>
          </div>

          <el-table v-if="detailView === 'table'" :data="differences" size="small">
            <el-table-column label="矿物名称" min-width="92">
              <template #default="{ row }">
                <i class="swatch" :style="{ background: mineralColor(row.mineral_id) }"></i>{{ row.name }}
              </template>
            </el-table-column>
            <el-table-column label="参考" min-width="78" align="right">
              <template #default="{ row }"><span class="tabular-num">{{ percent(row.before) }}</span></template>
            </el-table-column>
            <el-table-column label="候选" min-width="78" align="right">
              <template #default="{ row }"><span class="tabular-num">{{ percent(row.after) }}</span></template>
            </el-table-column>
            <el-table-column label="差值 (pp)" min-width="88" align="right">
              <template #default="{ row }">
                <span class="tabular-num" :class="{ 'delta-pos': row.delta > 0, 'delta-neg': row.delta < 0 }">
                  {{ signedDelta(row.delta) }}
                </span>
              </template>
            </el-table-column>
          </el-table>
          <Chart v-else :option="chart" label="参考和候选矿物组成对比"
            :style="{ height: Math.max(220, differences.length * 38 + 64) + 'px' }" />
        </template>
        <p v-else class="muted">选择左侧候选记录以查看组成差异。</p>
      </section>
    </div>
  </template>
</template>
