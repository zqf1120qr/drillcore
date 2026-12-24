<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Close, QuestionFilled } from '@element-plus/icons-vue'
import { api } from '../../api'
import {
  chartOptions, detailLink, mineralColor, recordLabel, shortChartLabel,
  unclassified, unclassifiedPct, readAnalysisState, saveAnalysisState,
} from '../../analysis'
import { interval, number, percent } from '../../format'
import Chart from '../Chart.vue'

const props = defineProps({ rows: Array })
const emit = defineEmits(['pick', 'remove', 'clear', 'similar'])
const route = useRoute()
const result = ref(null)
const error = ref('')
const loading = ref(false)
const showTable = ref(false)
const saved = readAnalysisState('compareOptions', {})
const showUnclassified = ref(saved.showUnclassified ?? true)
const showZeros = ref(saved.showZeros ?? false)
const showPixelCounts = ref(saved.showPixelCounts ?? false)
const mineral = ref(saved.mineral ?? null)
let request

watch([showUnclassified, showZeros, showPixelCounts, mineral], () => saveAnalysisState('compareOptions', {
  showUnclassified: showUnclassified.value,
  showZeros: showZeros.value,
  showPixelCounts: showPixelCounts.value,
  mineral: mineral.value,
}))

watch(() => props.rows, (rows) => {
  request?.abort()
  error.value = ''
  if (rows.length < 2) {
    result.value = null
    loading.value = false
    return
  }
  run()
}, { immediate: true })
onUnmounted(() => request?.abort())

async function run() {
  if (props.rows.length < 2) return
  request?.abort()
  const controller = new AbortController()
  request = controller
  error.value = ''
  loading.value = true
  try {
    const data = await api.compare({ analysis_ids: props.rows.map((record) => record.analysis_id) }, controller.signal)
    if (!controller.signal.aborted) {
      result.value = data
      if (mineral.value != null && !data.minerals.some(row => row.mineral_id === mineral.value)) mineral.value = null
    }
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

const allValues = computed(() => {
  if (!result.value) return []
  const selected = result.value.minerals.filter(row => showZeros.value || row.values.some(value => value > 0 || value == null))
  return showUnclassified.value ? [...selected, {
    mineral_id: unclassified, name: '未定类', values: result.value.records.map(unclassifiedPct),
  }] : selected
})

const values = computed(() => {
  if (!result.value) return []
  if (mineral.value != null) {
    const matched = result.value.minerals.find(row => row.mineral_id === mineral.value)
    return matched ? [matched] : []
  }
  return allValues.value
})

const tableRows = computed(() => values.value.map((row) => {
  const nums = row.values.filter((v) => v != null && Number.isFinite(Number(v))).map(Number)
  const spread = nums.length >= 2 ? Math.max(...nums) - Math.min(...nums) : null
  const maxVal = spread != null && spread > 0 ? Math.max(...nums) : null
  return { ...row, spread, maxVal }
}))

const sameHole = computed(() => new Set((result.value?.records ?? []).map(r => r.borehole_id)).size <= 1)
const labels = computed(() => (result.value?.records ?? []).map((record, index) =>
  shortChartLabel(record, index, !sameHole.value)))

function count(record, row) {
  return row.mineral_id === unclassified ? record.unclassified_pixels : record.composition[row.mineral_id]?.pixel_count
}

function escapeHtml(text) {
  return String(text ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]))
}

const groups = computed(() => chartOptions(
  values.value.map((row) => row.name),
  labels.value.map((label, index) => ({
    name: label,
    data: values.value.map((row) => row.values[index]),
    itemStyle: { color: mineralColor(index + 1) },
  })),
  false,
  false,
  {
    tooltipFormatter: (params) => {
      if (!params?.length) return ''
      const lines = [`<strong>${escapeHtml(params[0].axisValue)}</strong>`]
      for (const p of params) {
        const rec = result.value?.records?.[p.seriesIndex]
        const title = rec ? '#' + (p.seriesIndex + 1) + ' ' + recordLabel(rec) : p.seriesName
        lines.push(`${p.marker} ${escapeHtml(title)}：<b style="float:right;margin-left:12px">${percent(p.value)}</b>`)
      }
      return lines.join('<br/>')
    },
  },
))

const stacks = computed(() => chartOptions(
  labels.value,
  allValues.value.map((row) => ({
    name: row.name,
    data: row.values,
    itemStyle: {
      color: mineralColor(row.mineral_id),
      opacity: mineral.value == null || row.mineral_id === mineral.value ? 1 : 0.2,
    },
  })),
  true,
  false,
  {
    tooltipFormatter: (params) => {
      if (!params?.length) return ''
      const idx = params[0].dataIndex
      const rec = result.value?.records?.[idx]
      const title = rec ? '#' + (idx + 1) + ' ' + recordLabel(rec) : params[0].axisValue
      const lines = [`<strong>${escapeHtml(title)}</strong>`]
      for (const p of params) {
        if (p.value == null && mineral.value == null) continue
        lines.push(`${p.marker} ${escapeHtml(p.seriesName)}：<b style="float:right;margin-left:12px">${percent(p.value)}</b>`)
      }
      return lines.join('<br/>')
    },
  },
))
</script>

<template>
  <section v-if="!rows.length" class="surface analysis-empty-card">
    <el-empty description="尚未添加对比岩心，可添加 2 至 8 条解译记录进行横向对比">
      <el-button type="primary" @click="emit('pick')">添加岩心</el-button>
    </el-empty>
  </section>

  <template v-else>
    <section class="surface analysis-section">
      <div class="analysis-heading">
        <h2 class="panel-title">对比对象（{{ rows.length }}/8）</h2>
        <div class="analysis-actions">
          <el-button :disabled="rows.length >= 8" @click="emit('pick')">添加岩心</el-button>
          <el-button @click="showTable = !showTable">{{ showTable ? '收起表格' : '表格管理' }}</el-button>
          <el-button :disabled="!rows.length" @click="emit('clear')">清空列表</el-button>
        </div>
      </div>

      <div v-if="!showTable" class="compare-chips">
        <div v-for="(row, i) in rows" :key="row.analysis_id" class="compare-chip">
          <i class="compare-chip-dot" :style="{ background: mineralColor(i + 1) }" aria-hidden="true"></i>
          <RouterLink :to="detailLink(row, route.fullPath)" class="compare-chip-label"
            :title="recordLabel(row) + ' · ' + row.analysis_version">
            <strong>#{{ i + 1 }}</strong> {{ row.borehole_name }} · {{ row.box_code }}箱
            <span class="muted">· {{ interval(row.depth_from, row.depth_to) }}</span>
            <small class="muted">（未定类 {{ percent(unclassifiedPct(row)) }}）</small>
          </RouterLink>
          <button type="button" class="compare-chip-remove" :aria-label="'移除 ' + row.borehole_name + ' ' + row.box_code + ' 箱'"
            @click="emit('remove', row.analysis_id)">
            <el-icon><Close /></el-icon>
          </button>
        </div>
      </div>

      <el-table v-else :data="rows" size="small" empty-text="请添加两至八条解译记录">
        <el-table-column label="序号" width="66">
          <template #default="{ $index }">
            <span class="compare-idx"><i class="compare-chip-dot" :style="{ background: mineralColor($index + 1) }"></i>{{ $index + 1 }}</span>
          </template>
        </el-table-column>
        <el-table-column label="钻孔名称" prop="borehole_name" min-width="110" />
        <el-table-column label="岩心箱号" prop="box_code" min-width="85" />
        <el-table-column label="扫描深度" min-width="115">
          <template #default="{ row }">{{ interval(row.depth_from, row.depth_to) }}</template>
        </el-table-column>
        <el-table-column label="未定类比例" min-width="96">
          <template #default="{ row }">{{ percent(unclassifiedPct(row)) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="176">
          <template #default="{ row }">
            <div class="table-actions">
              <RouterLink :to="detailLink(row, route.fullPath)" :title="row.analysis_version">详情</RouterLink>
              <el-button link type="primary" @click="emit('similar', row)">查找相似</el-button>
              <el-button link type="primary" @click="emit('remove', row.analysis_id)">移除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="error" class="compare-error-row">
        <el-alert :title="error" type="error" :closable="false" />
        <el-button size="small" type="primary" plain @click="run">重试</el-button>
      </div>
      <p v-else-if="rows.length < 2" class="muted compare-hint">至少添加两条岩心后将自动生成对比结果。</p>
    </section>

    <div v-if="result || loading" v-loading="loading">
      <template v-if="result">
        <section class="surface analysis-section">
          <div class="analysis-heading">
            <h2 class="panel-title">矿物组成对比</h2>
            <div class="analysis-toolbar compare-toolbar">
              <el-select v-model="mineral" aria-label="筛选对比矿物" placeholder="全部矿物" clearable filterable>
                <el-option v-for="item in result.minerals" :key="item.mineral_id" :label="item.name" :value="item.mineral_id" />
              </el-select>
              <el-checkbox v-model="showUnclassified">显示未定类</el-checkbox>
              <el-checkbox v-model="showZeros">显示未检出</el-checkbox>
              <el-checkbox v-model="showPixelCounts">显示像元数</el-checkbox>
            </div>
          </div>
          <div class="compare-charts">
            <div><h3>矿物分类面积占比对比</h3><Chart :option="groups" label="分组柱状图" /></div>
            <div><h3>整体矿物组成</h3><Chart :option="stacks" label="堆叠柱状图" /></div>
          </div>
        </section>

        <section class="surface analysis-section">
          <div class="analysis-heading">
            <h2 class="panel-title">详细对比数据
              <el-tooltip content="0.00% 表示参与解译但未检出，— 表示未参与解译或无统计。最大值单元格以浅蓝底突出显示。" placement="top">
                <el-icon class="help-icon" tabindex="0" aria-label="数据说明"><QuestionFilled /></el-icon>
              </el-tooltip>
            </h2>
          </div>
          <el-table :data="tableRows" size="small" empty-text="没有可用矿物统计" :default-sort="{ prop: 'spread', order: 'descending' }">
            <el-table-column label="矿物名称" min-width="112" fixed="left">
              <template #default="{ row }">
                <i class="swatch" :style="{ background: mineralColor(row.mineral_id) }"></i>{{ row.name }}
              </template>
            </el-table-column>
            <el-table-column v-for="(record, i) in result.records" :key="record.analysis_id" min-width="138">
              <template #header>
                <div class="compare-col-head">
                  <span><i class="compare-chip-dot" :style="{ background: mineralColor(i + 1) }"></i>#{{ i + 1 }} {{ record.borehole_name }}</span>
                  <small>{{ record.box_code }}箱 · {{ interval(record.depth_from, record.depth_to) }}</small>
                </div>
              </template>
              <template #default="{ row }">
                <div class="compare-cell" :class="{ 'compare-cell-max': row.maxVal != null && row.values[i] === row.maxVal }">
                  <div class="compare-cell-top tabular-num">
                    <span>{{ percent(row.values[i]) }}</span>
                    <small v-if="showPixelCounts" class="count-detail">{{ number(count(record, row)) }}</small>
                  </div>
                  <div v-if="row.values[i] != null" class="compare-cell-bar" aria-hidden="true">
                    <span :style="{ width: Math.min(100, Math.max(0, Number(row.values[i]) || 0)) + '%', background: mineralColor(row.mineral_id) }"></span>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="最大差值 (pp)" prop="spread" min-width="118" sortable align="right">
              <template #default="{ row }">
                <span class="tabular-num" :class="{ 'notable-change': row.spread != null && row.spread >= 10 }">
                  {{ row.spread == null ? '—' : row.spread.toFixed(2) }}
                </span>
              </template>
            </el-table-column>
          </el-table>
        </section>
      </template>
    </div>
  </template>
</template>
