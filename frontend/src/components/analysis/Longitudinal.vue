<script setup>
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../api'
import { depthBody, detailLink, mineralColor, percentageChange, unclassified, readAnalysisState, saveAnalysisState } from '../../analysis'
import { interval, number, percent } from '../../format'
import RasterPreview from './RasterPreview.vue'

const props = defineProps({ holes: Array, minerals: Array })
const emit = defineEmits(['add'])
const route = useRoute()
const saved = readAnalysisState('longitudinalOptions', {})
const form = reactive({ hole: null, depth_from: '', depth_to: '', version: '', threshold: '0.20', ...saved.form })
if (Number(route.query.hole) && Number(route.query.hole) !== form.hole) Object.assign(form, { hole: Number(route.query.hole), depth_from: '', depth_to: '', version: '' })
const target = ref(saved.target ?? null)
const display = ref(saved.display ?? 'compact')
const imageMode = ref(saved.imageMode ?? 'classification')
const versions = ref([])
const dirty = ref(false)
const data = ref(null)
const selected = ref(Number(route.query.segment) || saved.selected || null)
const selectedRange = ref(route.query.segment ? null : saved.selectedRange ?? null)
const excluded = ref(route.query.hole ? [] : saved.excluded ?? [])
const error = ref('')
const loading = ref(false)
let request
const rangeKey = segment => segment.from + ':' + segment.to
const active = computed(() => {
  const candidates = (data.value?.segments ?? []).filter(segment => segment.kind === 'record'
    && segment.records[0].analysis_id === selected.value)
  return candidates.find(segment => rangeKey(segment) === selectedRange.value) ?? candidates[0]
})
const scanRange = computed(() => {
  const records = (data.value?.segments ?? []).flatMap(segment => segment.records ?? [])
  return records.length ? interval(Math.min(...records.map(row => row.depth_from)),
    Math.max(...records.map(row => row.depth_to))) : '—'
})
const record = computed(() => active.value?.records[0])
const parts = (row) => [
  ...Object.values(row.composition),
  { mineral_id: unclassified, name: '未定类', area_pct: row.unclassified_pct },
]
const legend = computed(() => {
  const entries = new Map()
  for (const segment of data.value?.segments ?? []) {
    for (const row of segment.records ?? []) for (const part of parts(row)) entries.set(part.mineral_id, part)
  }
  return [...entries.values()]
})
const clipped = computed(() => record.value && (active.value.from !== record.value.depth_from || active.value.to !== record.value.depth_to))
const scopedTarget = (row) => target.value == null ? null : row.composition[target.value]?.area_pct
function choose(segment) {
  selected.value = segment.records[0].analysis_id
  selectedRange.value = rangeKey(segment)
}

async function run() {
  request?.abort()
  data.value = null
  dirty.value = false
  error.value = ''
  if (!form.hole) return
  const controller = new AbortController()
  request = controller
  loading.value = true
  try {
    const threshold = Number(form.threshold)
    if (form.threshold === '' || !Number.isFinite(threshold) || threshold < 0 || threshold > 1) throw new Error('变化阈值须介于 0 到 1')
    const result = await api.longitudinal(form.hole, {
      ...depthBody(form), version: form.version || null, threshold, excluded_ids: excluded.value,
    }, controller.signal)
    if (controller.signal.aborted) return
    data.value = result
    if (result.versions.length || !form.version) versions.value = result.versions
    const initial = active.value ?? result.segments.find(row => row.kind === 'record')
    if (initial) choose(initial)
    else { selected.value = null; selectedRange.value = null }
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}
function changeHole() {
  form.version = ''
  versions.value = []
  excluded.value = []
  run()
}
function reset() {
  Object.assign(form, { depth_from: '', depth_to: '', version: '', threshold: '0.20' })
  target.value = null
  display.value = 'compact'
  imageMode.value = 'classification'
  excluded.value = []
  run()
}
function exclude(row) {
  excluded.value = [...excluded.value, row.analysis_id]
  run()
}
function rowHeight(segment) {
  if (display.value === 'real') return ((segment.to - segment.from) * 16) + 'px'
  return segment.kind === 'gap' ? '48px' : segment.kind === 'conflict' ? 'auto' : '122px'
}
watch(() => props.holes, (holes) => {
  if (holes.length) {
    if (!holes.some(hole => hole.borehole_id === form.hole)) form.hole = holes[0].borehole_id
    run()
  }
}, { immediate: true })
watch([() => form.depth_from, () => form.depth_to, () => form.version, () => form.threshold], () => {
  request?.abort()
  loading.value = false
  data.value = null
  dirty.value = true
}, { flush: 'sync' })
watch([form, target, display, imageMode, selected, selectedRange, excluded], () => saveAnalysisState('longitudinalOptions',
  { form: { ...form }, target: target.value, display: display.value, imageMode: imageMode.value, selected: selected.value, selectedRange: selectedRange.value, excluded: excluded.value }), { deep: true })
onUnmounted(() => request?.abort())
</script>

<template>
  <section class="surface analysis-section">
    <form class="analysis-toolbar" @submit.prevent="run">
      <label>钻孔 <el-select v-model="form.hole" aria-label="钻孔" @change="changeHole">
        <el-option v-for="hole in holes" :key="hole.borehole_id" :label="hole.borehole_name + ' · ' + hole.borehole_code" :value="hole.borehole_id" />
      </el-select></label>
      <label>起始深度 (m) <el-input v-model="form.depth_from" type="number" step="any" /></label>
      <label>终止深度 (m) <el-input v-model="form.depth_to" type="number" step="any" /></label>

      <label>目标矿物 <el-select v-model="target" aria-label="目标矿物" placeholder="请选择" clearable filterable>
        <el-option v-for="mineral in minerals" :key="mineral.mineral_id" :label="mineral.mineral_name" :value="mineral.mineral_id" />
      </el-select></label>
      <details class="advanced-options"><summary>高级设置</summary><div class="analysis-toolbar">
        <label>解译版本 <el-select v-model="form.version" aria-label="解译版本" :disabled="loading">
          <el-option label="全部版本" value="" />
          <el-option v-for="version in versions" :key="version" :label="version" :value="version" />
        </el-select></label>
        <label title="Bray–Curtis 差异度达到该阈值时标为明显变化">变化阈值 <el-input v-model="form.threshold" type="number" min="0" max="1" step="0.01" required /></label>
      </div></details>
      <label>显示模式 <select v-model="display"><option value="compact">紧凑拼接</option><option value="real">真实深度比例</option></select></label>
      <el-button type="primary" native-type="submit" :loading="loading">分析</el-button>
      <el-button @click="reset">重置</el-button>
    </form>
    <div v-if="data" class="analysis-summary">
      扫描深度 {{ scanRange }} · 解译记录 {{ data.record_count }} 条 · 扫描覆盖 {{ number(data.covered_length) }} m · 缺失区间 {{ number(data.missing_length) }} m
      <el-button v-if="excluded.length" link type="primary" @click="excluded = []; run()">恢复排除的 {{ excluded.length }} 条记录</el-button>
    </div>
    <p v-if="dirty" class="analysis-warning">筛选条件已修改，点击分析更新结果。</p>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
  </section>

  <div class="long-layout" v-loading="loading">
    <section class="surface long-track" aria-label="钻孔纵向分布">
      <div class="long-row long-head">
        <b>深度及箱号</b>
        <label>岩心图像 <select v-model="imageMode"><option value="classification">矿物分类</option><option value="rgb">RGB 叠加</option></select></label>
        <b>矿物组成分布</b><b>目标矿物</b><b>区段分析</b>
      </div>
      <div v-if="legend.length" class="long-legend"><span v-for="part in legend" :key="part.mineral_id"><i class="swatch" :style="{ background: mineralColor(part.mineral_id) }"></i>{{ part.name }}</span></div>
      <div v-if="!data?.segments.length" class="long-empty">{{ loading ? '正在加载区段…' : dirty ? '等待更新分析' : error ? '分析失败，请重试' : form.hole ? '暂无匹配解译区段' : '请选择钻孔' }}</div>
      <div v-for="segment in data?.segments" :key="segment.from + ':' + segment.to"
        class="long-row" :class="[segment.kind, { 'long-active': active === segment, 'long-proportional': display === 'real' }]"
        :style="{ height: rowHeight(segment) }" @click="segment.kind === 'record' && choose(segment)">
        <template v-if="segment.kind === 'gap'">
          <div class="long-gap"><strong>{{ interval(segment.from, segment.to) }}</strong>
            {{ display === 'compact' ? ' // 断轴 · ' : ' · ' }}无解译数据，缺失 {{ number(segment.to - segment.from) }} m</div>
        </template>
        <template v-else-if="segment.kind === 'conflict'">
          <div class="long-conflict">
            <strong>{{ interval(segment.from, segment.to) }} · 区段重叠或存在多个版本，请选择版本或排除冲突记录</strong>
            <div v-for="row in segment.records" :key="row.analysis_id" class="conflict-option">
              {{ row.box_code }} 箱 · {{ interval(row.depth_from, row.depth_to) }} · {{ row.analysis_version }}
              <el-button type="primary" link @click="exclude(row)">排除此记录</el-button>
            </div>
          </div>
        </template>
        <template v-else>
          <button class="long-select" @click="choose(segment)">
            <strong>{{ interval(segment.from, segment.to) }}</strong>
            <span>{{ segment.records[0].box_code }} 箱</span>
          </button>
          <div class="long-image" @click="choose(segment)">
            <RasterPreview :key="segment.records[0].analysis_id" :id="segment.records[0].analysis_id" :mode="imageMode" />
          </div>
          <div class="long-composition" @click="choose(segment)">
            <div class="composition-bar">
              <span v-for="part in parts(segment.records[0])" :key="part.mineral_id"
                :style="{ width: (part.area_pct ?? 0) + '%', background: mineralColor(part.mineral_id) }"
                :title="part.name + ' ' + percent(part.area_pct)" />
            </div>
          </div>
          <div class="long-target">
            <template v-if="scopedTarget(segment.records[0]) != null">
              <div class="composition-bar"><span :style="{ width: scopedTarget(segment.records[0]) + '%', background: '#176ac6' }" /></div>
              {{ percent(scopedTarget(segment.records[0])) }}
            </template>
            <span v-else class="muted">—</span>
          </div>
          <div class="long-transition">
            <span v-if="segment.transition?.difference != null" :class="{ 'notable-change': segment.transition.notable }">
              {{ segment.transition.notable ? '矿物组成变化明显' : '矿物组成变化较小' }}
            </span>
            <span v-else class="muted">{{ segment.transition?.reason ?? '—' }}</span>
          </div>
        </template>
      </div>
    </section>

    <aside class="surface analysis-section long-info" aria-label="当前区段">
      <h2 class="panel-title">当前区段</h2>
      <template v-if="record">
        <div class="long-active-preview">
          <RasterPreview :key="record.analysis_id" :id="record.analysis_id" :mode="imageMode" />
        </div>
        <dl class="metadata">
          <div><dt>箱号</dt><dd>{{ record.box_code }}</dd></div>
          <div><dt>扫描深度</dt><dd>{{ interval(record.depth_from, record.depth_to) }}</dd></div>
          <div><dt>未定类比例</dt><dd>{{ percent(record.unclassified_pct) }}</dd></div>
        </dl>
        <p v-if="clipped" class="analysis-warning">当前显示范围仅覆盖部分解译区间，矿物统计仍基于整条记录。</p>
        <div class="analysis-actions"><RouterLink :to="detailLink(record, route.fullPath)">查看详情</RouterLink>
          <el-button link type="primary" @click="emit('add', record)">加入对比</el-button></div>
        <h2 class="panel-title">相邻区段变化</h2>
        <template v-if="active.transition?.difference != null">
          <p :class="{ 'notable-change': active.transition.notable }">{{ active.transition.notable ? '矿物组成变化明显' : '矿物组成变化较小' }}</p>
          <details class="advanced-options"><summary>差异度与阈值</summary><p>Bray–Curtis 差异度 {{ active.transition.difference.toFixed(2) }}，阈值 {{ Number(form.threshold).toFixed(2) }}</p></details>
          <ul class="analysis-data-list"><li v-for="item in active.transition.changes" :key="item.mineral_id">
            {{ item.name }} <span>{{ item.delta > 0 ? '增加 ' : item.delta < 0 ? '减少 ' : '' }}{{ percentageChange(Math.abs(item.delta)) }}</span></li></ul>
        </template>
        <p v-else class="muted">{{ active.transition?.reason ?? '没有与该区段连续相邻的可比较记录。' }}</p>
        <h2 class="panel-title">整段矿物统计</h2>
        <ul class="analysis-data-list"><li v-for="part in parts(record).filter(item => item.area_pct > 0 || item.mineral_id === unclassified).sort((a,b) => (b.area_pct ?? 0) - (a.area_pct ?? 0))" :key="part.mineral_id">
          <span><i class="swatch" :style="{ background: mineralColor(part.mineral_id) }"></i>{{ part.name }}</span>
          <span>{{ percent(part.area_pct) }}</span>
        </li></ul>
        <p class="muted">深度刻度对应解译区间。图像按原始比例显示，像元深度待标定。</p>
      </template>
      <p v-else class="muted">请选择有效解译区段。</p>
    </aside>
  </div>
</template>

