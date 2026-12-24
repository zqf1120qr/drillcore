<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDown, ArrowUp, Close, QuestionFilled, RefreshRight, Search } from '@element-plus/icons-vue'
import { api } from '../../api'
import { depthBody, detailLink, mineralColor, signedDelta, unclassified, readAnalysisState, saveAnalysisState } from '../../analysis'
import { interval, number, percent } from '../../format'
import RasterPreview from './RasterPreview.vue'

const props = defineProps({ holes: Array, minerals: Array, active: { type: Boolean, default: true } })
const emit = defineEmits(['add', 'similar'])
const route = useRoute()
const saved = readAnalysisState('longitudinalOptions', {})
const form = reactive({ hole: null, depth_from: '', depth_to: '', version: '', threshold: '0.20', ...saved.form })
if (Number(route.query.hole) && Number(route.query.hole) !== form.hole) {
  Object.assign(form, { hole: Number(route.query.hole), depth_from: '', depth_to: '', version: '' })
}
const target = ref(saved.target ?? null)
const display = ref(saved.display ?? 'compact')
const imageMode = ref(saved.imageMode ?? 'classification')
const versions = ref([])
const dirty = ref(false)
const data = ref(null)
const trackRef = ref(null)
const selected = ref(Number(route.query.segment) || saved.selected || null)
const selectedRange = ref(route.query.segment ? null : saved.selectedRange ?? null)
const excluded = ref(route.query.hole ? [] : saved.excluded ?? [])
const error = ref('')
const loading = ref(false)
const advancedCount = computed(() => (form.version ? 1 : 0) + (String(form.threshold) !== '0.20' ? 1 : 0))
const showAdvanced = ref(advancedCount.value > 0)
let request
let suppressDirty = false

const rangeKey = segment => segment.from + ':' + segment.to
const recordSegments = computed(() => (data.value?.segments ?? []).filter(segment => segment.kind === 'record'))
const activeSegment = computed(() => {
  const candidates = recordSegments.value.filter(segment => segment.records[0].analysis_id === selected.value)
  return candidates.find(segment => rangeKey(segment) === selectedRange.value) ?? candidates[0]
})
const scanRange = computed(() => {
  const records = (data.value?.segments ?? []).flatMap(segment => segment.records ?? [])
  return records.length ? interval(Math.min(...records.map(row => row.depth_from)),
    Math.max(...records.map(row => row.depth_to))) : '—'
})
const record = computed(() => activeSegment.value?.records[0])
const parts = (row) => [
  ...Object.values(row.composition),
  { mineral_id: unclassified, name: '未定类', area_pct: row.unclassified_pct },
]
const sortedParts = computed(() => {
  if (!record.value) return []
  return parts(record.value)
    .filter(item => item.area_pct > 0 || item.mineral_id === unclassified)
    .sort((a, b) => (b.area_pct ?? 0) - (a.area_pct ?? 0))
})
const maxPartPct = computed(() => Math.max(0, ...sortedParts.value.map(item => Number(item.area_pct) || 0)))
const legend = computed(() => {
  const entries = new Map()
  for (const segment of data.value?.segments ?? []) {
    for (const row of segment.records ?? []) {
      for (const part of parts(row)) {
        if (!entries.has(part.mineral_id)) entries.set(part.mineral_id, part)
      }
    }
  }
  return [...entries.values()]
})
const targetName = computed(() => {
  if (target.value == null) return ''
  if (target.value === unclassified) return '未定类'
  return legend.value.find(item => item.mineral_id === target.value)?.name
    ?? props.minerals?.find(item => item.mineral_id === target.value)?.mineral_name ?? '目标矿物'
})
const clipped = computed(() => record.value && (activeSegment.value.from !== record.value.depth_from || activeSegment.value.to !== record.value.depth_to))
const scopedTarget = (row) => {
  if (target.value == null) return null
  return target.value === unclassified ? row.unclassified_pct : row.composition[target.value]?.area_pct
}
function dominantPart(row) {
  const detected = Object.values(row.composition)
    .filter(item => (item.area_pct ?? 0) > 0)
    .sort((a, b) => (b.area_pct ?? 0) - (a.area_pct ?? 0))
  if (detected.length) return detected[0]
  return { mineral_id: unclassified, name: '未定类', area_pct: row.unclassified_pct }
}
function toggleTarget(id) {
  target.value = target.value === id ? null : id
}
function choose(segment) {
  selected.value = segment.records[0].analysis_id
  selectedRange.value = rangeKey(segment)
}

async function run() {
  request?.abort()
  dirty.value = false
  error.value = ''
  if (!form.hole) return
  const controller = new AbortController()
  request = controller
  loading.value = true
  try {
    const threshold = Number(form.threshold)
    if (form.threshold === '' || !Number.isFinite(threshold) || threshold < 0 || threshold > 1) {
      throw new Error('变化阈值须介于 0 到 1')
    }
    const result = await api.longitudinal(form.hole, {
      ...depthBody(form), version: form.version || null, threshold, excluded_ids: excluded.value,
    }, controller.signal)
    if (controller.signal.aborted) return
    data.value = result
    if (result.versions.length || !form.version) versions.value = result.versions
    const initial = activeSegment.value ?? result.segments.find(row => row.kind === 'record')
    if (initial) choose(initial)
    else { selected.value = null; selectedRange.value = null }
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}
function changeHole() {
  suppressDirty = true
  form.version = ''
  versions.value = []
  excluded.value = []
  nextTick(() => { suppressDirty = false })
  run()
}
function reset() {
  suppressDirty = true
  Object.assign(form, { depth_from: '', depth_to: '', version: '', threshold: '0.20' })
  target.value = null
  display.value = 'compact'
  imageMode.value = 'classification'
  excluded.value = []
  nextTick(() => { suppressDirty = false })
  run()
}
function exclude(row) {
  excluded.value = [...excluded.value, row.analysis_id]
  run()
}
function rowHeight(segment) {
  if (display.value === 'real') {
    if (segment.kind === 'conflict') return 'auto'
    const raw = Math.round((segment.to - segment.from) * 16)
    if (segment.kind === 'gap') return Math.max(34, Math.min(64, raw)) + 'px'
    return Math.max(48, Math.min(220, raw)) + 'px'
  }
  return segment.kind === 'gap' ? '34px' : segment.kind === 'conflict' ? 'auto' : '80px'
}
function gapLabel(segment) {
  if (display.value === 'compact') return ' // 断轴 · '
  if ((segment.to - segment.from) * 16 > 64) return ' · 断轴缩放 · '
  return ' · '
}
function handleKeydown(event) {
  if (!props.active || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const tag = event.target?.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || event.target?.isContentEditable) return
  if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
  const list = recordSegments.value
  if (!list.length) return
  const currentIdx = list.indexOf(activeSegment.value)
  const delta = event.key === 'ArrowDown' ? 1 : -1
  const nextIdx = currentIdx < 0 ? 0 : Math.min(list.length - 1, Math.max(0, currentIdx + delta))
  if (nextIdx === currentIdx) return
  event.preventDefault()
  choose(list[nextIdx])
  nextTick(() => trackRef.value?.querySelector('.long-row.long-active')?.scrollIntoView({ block: 'nearest' }))
}

watch(() => props.holes, (holes) => {
  if (holes.length) {
    if (!holes.some(hole => hole.borehole_id === form.hole)) {
      suppressDirty = true
      form.hole = holes[0].borehole_id
      nextTick(() => { suppressDirty = false })
    }
    run()
  }
}, { immediate: true })
watch([() => form.depth_from, () => form.depth_to, () => form.threshold], () => {
  if (suppressDirty || !data.value) return
  dirty.value = true
})
watch([form, target, display, imageMode, selected, selectedRange, excluded], () => saveAnalysisState('longitudinalOptions',
  { form: { ...form }, target: target.value, display: display.value, imageMode: imageMode.value, selected: selected.value, selectedRange: selectedRange.value, excluded: excluded.value }), { deep: true })
onMounted(() => document.addEventListener('keydown', handleKeydown))
onUnmounted(() => {
  document.removeEventListener('keydown', handleKeydown)
  request?.abort()
})
</script>

<template>
  <section class="surface analysis-section">
    <form class="long-query-form" @submit.prevent="run">
      <div class="long-query-primary">
        <label class="query-field query-hole">
          <span>钻孔</span>
          <el-select v-model="form.hole" aria-label="钻孔" filterable @change="changeHole">
            <el-option v-for="hole in holes" :key="hole.borehole_id"
              :label="hole.borehole_name + ' · ' + hole.borehole_code" :value="hole.borehole_id" />
          </el-select>
        </label>
        <div class="depth-field">
          <span>扫描深度</span>
          <div class="depth-inputs">
            <el-input v-model="form.depth_from" type="number" step="any" placeholder="起始（m）" aria-label="起始深度" />
            <span aria-hidden="true">–</span>
            <el-input v-model="form.depth_to" type="number" step="any" placeholder="终止（m）" aria-label="终止深度" />
          </div>
        </div>
        <div class="filter-actions">
          <el-button type="primary" native-type="submit" :icon="Search" :loading="loading">分析</el-button>
          <el-button native-type="button" :icon="RefreshRight" @click="reset">重置</el-button>
          <el-button native-type="button" :type="advancedCount ? 'primary' : 'default'"
            :plain="Boolean(advancedCount)" :aria-expanded="showAdvanced"
            @click="showAdvanced = !showAdvanced">
            高级设置<template v-if="advancedCount"> ({{ advancedCount }})</template>
            <el-icon class="el-icon--right"><ArrowUp v-if="showAdvanced" /><ArrowDown v-else /></el-icon>
          </el-button>
        </div>
      </div>

      <div v-if="showAdvanced" class="filters-advanced">
        <label class="query-field">
          <span>解译版本</span>
          <el-select v-model="form.version" aria-label="解译版本" :disabled="loading" @change="run">
            <el-option label="全部版本" value="" />
            <el-option v-for="version in versions" :key="version" :label="version" :value="version" />
          </el-select>
        </label>
        <label class="query-field">
          <span>变化阈值
            <el-tooltip content="相邻区段 Bray–Curtis 差异度达到该阈值时标为明显变化（默认 0.20）" placement="top">
              <el-icon class="help-icon"><QuestionFilled /></el-icon>
            </el-tooltip>
          </span>
          <el-input v-model="form.threshold" type="number" min="0" max="1" step="0.01" placeholder="0.20" aria-label="变化阈值" />
        </label>
      </div>
    </form>

    <div v-if="data" class="analysis-summary">
      <span>扫描深度 {{ scanRange }} · 解译记录 {{ data.record_count }} 条 · 扫描覆盖 {{ number(data.covered_length) }} m · 缺失区间 {{ number(data.missing_length) }} m</span>
      <el-button v-if="excluded.length" link type="primary" @click="excluded = []; run()">恢复排除的 {{ excluded.length }} 条记录</el-button>
    </div>
    <div v-if="dirty" class="analysis-warning analysis-warning-bar">
      <span>筛选条件已修改，当前展示为上次结果。</span>
      <button type="button" class="link-inline" @click="run">立即更新</button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="top-alert" />
  </section>

  <div class="long-layout" v-loading="loading">
    <section ref="trackRef" class="surface long-track" aria-label="钻孔纵向分布">
      <div class="long-viewbar">
        <div class="long-legend" aria-label="矿物图例筛选">
          <template v-if="legend.length">
            <button v-for="part in legend" :key="part.mineral_id" type="button"
              class="long-legend-chip" :class="{ active: target === part.mineral_id }"
              :aria-pressed="target === part.mineral_id"
              :title="target === part.mineral_id ? '点击取消高亮' : '点击高亮 ' + part.name"
              @click="toggleTarget(part.mineral_id)">
              <i class="swatch" :style="{ background: mineralColor(part.mineral_id) }"></i>{{ part.name }}
            </button>
            <button v-if="target != null" type="button" class="link-inline" @click="target = null">清除高亮</button>
          </template>
          <span v-else class="muted">加载图例…</span>
        </div>
        <div class="long-view-controls">
          <div class="view-toggle" role="group" aria-label="岩心图像模式">
            <button type="button" :class="{ selected: imageMode === 'classification' }"
              :aria-pressed="imageMode === 'classification'" @click="imageMode = 'classification'">分类图</button>
            <button type="button" :class="{ selected: imageMode === 'rgb' }"
              :aria-pressed="imageMode === 'rgb'" @click="imageMode = 'rgb'">RGB</button>
          </div>
          <div class="view-toggle" role="group" aria-label="深度显示模式">
            <button type="button" :class="{ selected: display === 'compact' }"
              :aria-pressed="display === 'compact'" @click="display = 'compact'">紧凑</button>
            <button type="button" :class="{ selected: display === 'real' }"
              :aria-pressed="display === 'real'" @click="display = 'real'">真实深度</button>
          </div>
          <el-tooltip content="深度刻度对应解译区间；图像按原始比例显示，像元深度待标定。支持 ↑ / ↓ 方向键切换区段。" placement="top">
            <el-icon class="help-icon" tabindex="0" aria-label="显示说明"><QuestionFilled /></el-icon>
          </el-tooltip>
        </div>
      </div>

      <div class="long-row long-head">
        <b>深度及箱号</b>
        <b>岩心图像</b>
        <b>矿物组成分布</b>
        <b class="long-head-target">
          <template v-if="target != null">
            <span class="ellipsis-text">目标：{{ targetName }}</span>
            <button type="button" class="head-clear-btn" title="清除高亮" aria-label="清除目标矿物高亮" @click="target = null">
              <el-icon><Close /></el-icon>
            </button>
          </template>
          <template v-else>主导矿物</template>
        </b>
        <b>区段分析</b>
      </div>

      <div v-if="!data?.segments.length" class="long-empty">{{ loading ? '正在加载区段…' : error ? '分析失败，请重试' : form.hole ? '暂无匹配解译区段' : '请选择钻孔' }}</div>
      <div v-for="segment in data?.segments" :key="segment.from + ':' + segment.to"
        class="long-row" :class="[segment.kind, { 'long-active': activeSegment === segment, 'long-proportional': display === 'real' }]"
        :style="{ height: rowHeight(segment) }" @click="segment.kind === 'record' && choose(segment)">
        <template v-if="segment.kind === 'gap'">
          <div class="long-gap"><strong>{{ interval(segment.from, segment.to) }}</strong>
            {{ gapLabel(segment) }}无解译数据，缺失 {{ number(segment.to - segment.from) }} m</div>
        </template>
        <template v-else-if="segment.kind === 'conflict'">
          <div class="long-conflict">
            <strong>{{ interval(segment.from, segment.to) }} · 区段重叠或存在多个版本，请选择版本或排除冲突记录</strong>
            <div v-for="row in segment.records" :key="row.analysis_id" class="conflict-option">
              {{ row.box_code }} 箱 · {{ interval(row.depth_from, row.depth_to) }} · {{ row.analysis_version }}
              <el-button type="primary" link @click.stop="exclude(row)">排除此记录</el-button>
            </div>
          </div>
        </template>
        <template v-else>
          <button type="button" class="long-select">
            <strong>{{ interval(segment.from, segment.to) }}</strong>
            <span>{{ segment.records[0].box_code }} 箱</span>
          </button>
          <div class="long-image">
            <RasterPreview :key="segment.records[0].analysis_id" :id="segment.records[0].analysis_id" :mode="imageMode" />
          </div>
          <div class="long-composition">
            <div class="composition-bar">
              <span v-for="part in parts(segment.records[0])" :key="part.mineral_id"
                :style="{ width: (part.area_pct ?? 0) + '%', background: mineralColor(part.mineral_id) }"
                :title="part.name + ' ' + percent(part.area_pct)" />
            </div>
          </div>
          <div class="long-target">
            <template v-if="target != null">
              <template v-if="scopedTarget(segment.records[0]) != null">
                <div class="composition-bar"><span :style="{ width: scopedTarget(segment.records[0]) + '%', background: mineralColor(target) }" /></div>
                <span class="tabular-num">{{ percent(scopedTarget(segment.records[0])) }}</span>
              </template>
              <span v-else class="muted">—</span>
            </template>
            <template v-else>
              <div class="dominant-cell">
                <span class="dominant-name"><i class="swatch" :style="{ background: mineralColor(dominantPart(segment.records[0]).mineral_id) }"></i>{{ dominantPart(segment.records[0]).name }}</span>
                <small class="tabular-num">{{ percent(dominantPart(segment.records[0]).area_pct) }}</small>
              </div>
            </template>
          </div>
          <div class="long-transition">
            <span v-if="segment.transition?.difference != null" :class="{ 'notable-change': segment.transition.notable }">
              {{ segment.transition.notable ? '变化明显' : '变化较小' }}
            </span>
            <span v-else class="muted">{{ segment.transition?.reason ?? '—' }}</span>
          </div>
        </template>
      </div>
    </section>

    <aside class="surface analysis-section long-info" aria-label="当前区段">
      <div class="analysis-heading">
        <h2 class="panel-title">当前区段</h2>
        <div v-if="record" class="table-actions">
          <RouterLink :to="detailLink(record, route.fullPath)">详情</RouterLink>
          <el-button link type="primary" @click="emit('add', record)">对比</el-button>
          <el-button link type="primary" @click="emit('similar', record)">查找相似</el-button>
        </div>
      </div>
      <template v-if="record">
        <RouterLink :to="detailLink(record, route.fullPath)" class="long-active-preview" title="点击前往详情页查看原图">
          <RasterPreview :key="record.analysis_id" :id="record.analysis_id" :mode="imageMode" />
        </RouterLink>
        <dl class="metadata">
          <div><dt>箱号</dt><dd>{{ record.box_code }}</dd></div>
          <div><dt>扫描深度</dt><dd>{{ interval(record.depth_from, record.depth_to) }}</dd></div>
          <div><dt>未定类比例</dt><dd>{{ percent(record.unclassified_pct) }}</dd></div>
        </dl>
        <p v-if="clipped" class="analysis-warning">当前显示范围仅覆盖部分解译区间，矿物统计仍基于整条记录。</p>

        <h2 class="panel-title sub-panel-title">相邻区段变化</h2>
        <template v-if="activeSegment.transition?.difference != null">
          <div class="long-change-head">
            <span class="change-badge" :class="{ notable: activeSegment.transition.notable }">
              {{ activeSegment.transition.notable ? '变化明显' : '变化较小' }}
            </span>
            <span class="muted tabular-num">差异度 {{ activeSegment.transition.difference.toFixed(2) }} / 阈值 {{ Number(form.threshold).toFixed(2) }}</span>
          </div>
          <ul class="analysis-data-list">
            <li v-for="item in activeSegment.transition.changes" :key="item.mineral_id">
              <span>{{ item.name }}</span>
              <span class="tabular-num" :class="{ 'delta-pos': item.delta > 0, 'delta-neg': item.delta < 0 }">
                {{ signedDelta(item.delta) }} pp
              </span>
            </li>
          </ul>
        </template>
        <p v-else class="muted">{{ activeSegment.transition?.reason ?? '没有与该区段连续相邻的可比较记录。' }}</p>

        <h2 class="panel-title sub-panel-title">整段矿物统计</h2>
        <ul class="stat-rank-list" aria-label="整段矿物占比">
          <li v-for="part in sortedParts" :key="part.mineral_id">
            <button type="button" class="stat-rank-item"
              :class="{ selected: target === part.mineral_id, dimmed: target != null && target !== part.mineral_id }"
              :aria-pressed="target === part.mineral_id"
              @click="toggleTarget(part.mineral_id)">
              <div class="stat-rank-top">
                <span class="stat-rank-name">
                  <i class="swatch" :style="{ background: mineralColor(part.mineral_id) }"></i>
                  <span>{{ part.name }}</span>
                </span>
                <span class="stat-rank-values"><strong>{{ percent(part.area_pct) }}</strong></span>
              </div>
              <div class="stat-bar-track" aria-hidden="true">
                <span class="stat-bar-fill" :style="{
                  width: (maxPartPct > 0 ? Math.max((part.area_pct ?? 0) > 0 ? 1.5 : 0, (Number(part.area_pct) || 0) * 100 / maxPartPct) : 0) + '%',
                  background: mineralColor(part.mineral_id),
                }"></span>
              </div>
            </button>
          </li>
        </ul>
      </template>
      <p v-else class="muted">请选择有效解译区段。</p>
    </aside>
  </div>
</template>
