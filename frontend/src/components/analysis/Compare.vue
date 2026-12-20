<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../api'
import { chartOptions, detailLink, mineralColor, shortLabel, unclassified, unclassifiedPct, readAnalysisState, saveAnalysisState } from '../../analysis'
import { interval, number, percent } from '../../format'
import Chart from '../Chart.vue'

const props = defineProps({ rows: Array })
const emit = defineEmits(['pick', 'remove', 'clear'])
const route = useRoute()
const result = ref(null)
const error = ref('')
const loading = ref(false)
const saved = readAnalysisState('compareOptions', {})
const showUnclassified = ref(saved.showUnclassified ?? true)
const showZeros = ref(saved.showZeros ?? false)
const showPixelCounts = ref(saved.showPixelCounts ?? false)
const mineral = ref(saved.mineral ?? null)
const started = ref(saved.started ?? false)
let request
watch([showUnclassified, showZeros, showPixelCounts, mineral, started], () => saveAnalysisState('compareOptions',
  { showUnclassified: showUnclassified.value, showZeros: showZeros.value, showPixelCounts: showPixelCounts.value, mineral: mineral.value, started: started.value }))
watch(() => props.rows, () => {
  request?.abort()
  result.value = null
  error.value = ''
  loading.value = false
  if (started.value && props.rows.length >= 2) run()
}, { immediate: true })
onUnmounted(() => request?.abort())

async function run() {
  if (props.rows.length < 2) return
  started.value = true
  request?.abort()
  const controller = new AbortController()
  request = controller
  result.value = null
  error.value = ''
  loading.value = true
  try {
    const data = await api.compare({ analysis_ids: props.rows.map((record) => record.analysis_id) }, controller.signal)
    if (!controller.signal.aborted) {
      result.value = data
      if (!data.minerals.some(row => row.mineral_id === mineral.value)) mineral.value = null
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
  return showUnclassified.value ? [...selected, { mineral_id: unclassified, name: '未定类',
    values: result.value.records.map(unclassifiedPct) }] : selected
})
const values = computed(() => allValues.value.filter(row => row.mineral_id === unclassified || mineral.value == null || row.mineral_id === mineral.value))
// 按表中同一组数值绘图，缺失项保持 null。
const labels = computed(() => result.value?.records.map((record, index) =>
  (index + 1) + ' · ' + record.borehole_name + ' · ' + shortLabel(record)) ?? [])
function count(record, row) {
  return row.mineral_id === unclassified ? record.unclassified_pixels : record.composition[row.mineral_id]?.pixel_count
}
const groups = computed(() => chartOptions(values.value.map((row) => row.name), labels.value.map((label, index) => ({
  name: label, data: values.value.map((row) => row.values[index]), itemStyle: { color: mineralColor(index + 1) },
}))))
const stacks = computed(() => chartOptions(labels.value,
  allValues.value.map((row) => ({ name: row.name, data: row.values, itemStyle: { color: mineralColor(row.mineral_id) } })), true))
</script>

<template>
  <section class="surface analysis-section">
    <div class="analysis-heading">
      <h2 class="panel-title">对比对象（{{ rows.length }}/8）</h2>
      <div class="analysis-actions">
        <el-button :disabled="rows.length >= 8" @click="emit('pick')">添加岩心</el-button>
        <el-button :disabled="!rows.length" @click="emit('clear')">清空列表</el-button>
        <el-button type="primary" :disabled="rows.length < 2" :loading="loading" @click="run">开始对比</el-button>
      </div>
    </div>
    <el-table :data="rows" size="small" empty-text="请添加两至八条解译记录">
      <el-table-column type="index" label="序号" width="62" />
      <el-table-column label="钻孔名称" prop="borehole_name" min-width="110" />

      <el-table-column label="岩心箱号" prop="box_code" min-width="85" />
      <el-table-column label="扫描深度" min-width="105">
        <template #default="{ row }">{{ interval(row.depth_from, row.depth_to) }}</template>
      </el-table-column>

      <el-table-column label="未定类比例" min-width="90">
        <template #default="{ row }">{{ percent(unclassifiedPct(row)) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="145">
        <template #default="{ row }">
          <div class="table-actions"><RouterLink :to="detailLink(row, route.fullPath)" :title="row.analysis_version">查看详情</RouterLink>
          <el-button link type="primary" @click="emit('remove', row.analysis_id)">移除</el-button></div>
        </template>
      </el-table-column>
    </el-table>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <p v-if="rows.length < 2" class="muted">至少添加两条岩心才能开始对比。</p>
    <p v-else-if="loading" class="muted">正在更新对比结果…</p>
    <p v-else-if="!result && !error" class="muted">已选择对比对象，点击开始对比查看矿物组成。</p>
  </section>
  <template v-if="result">
    <section class="surface analysis-section">
      <div class="analysis-heading">
        <h2 class="panel-title">矿物组成对比</h2>
        <div class="analysis-toolbar">
          <el-select v-model="mineral" aria-label="筛选对比矿物" placeholder="全部矿物" clearable>
            <el-option v-for="item in result.minerals" :key="item.mineral_id" :label="item.name" :value="item.mineral_id" />
          </el-select>
          <el-checkbox v-model="showUnclassified">显示未定类</el-checkbox>
          <el-checkbox v-model="showZeros">显示未检出矿物</el-checkbox>
        </div>
      </div>
      <p class="muted">矿物筛选仅作用于分组柱状图和详细表。整体组成按原始面积占比展示。</p>
      <div class="compare-charts">
        <div><h3>矿物分类面积占比对比</h3><Chart :option="groups" label="分组柱状图" /></div>
        <div><h3>整体矿物组成</h3><Chart :option="stacks" label="堆叠柱状图" /></div>
      </div>
    </section>
    <section class="surface analysis-section">
      <div class="analysis-heading"><h2 class="panel-title">详细对比数据</h2>
        <el-checkbox v-model="showPixelCounts">显示像元数</el-checkbox></div>
      <el-table :data="values" size="small" empty-text="没有可用矿物统计">
        <el-table-column label="矿物名称" min-width="108">
          <template #default="{ row }"><i class="swatch" :style="{ background: mineralColor(row.mineral_id) }"></i>{{ row.name }}</template>
        </el-table-column>
        <el-table-column v-for="(record, i) in result.records" :key="record.analysis_id"
          :label="'岩心 ' + (i + 1) + ' · ' + record.borehole_name + ' · ' + shortLabel(record)" min-width="160">
          <template #default="{ row }">{{ percent(row.values[i]) }}
            <small v-if="showPixelCounts" class="count-detail">像元 {{ number(count(record, row)) }}</small>
          </template>
        </el-table-column>
      </el-table>
      <p class="muted">0.00% 表示参与解译但未检出，— 表示未参与解译或无统计。</p>
    </section>
  </template>
</template>

