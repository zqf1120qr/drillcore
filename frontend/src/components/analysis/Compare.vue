<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../api'
import { chartOptions, detailLink, mineralColor, shortLabel, unclassified, unclassifiedPct } from '../../analysis'
import { interval, percent } from '../../format'
import Chart from '../Chart.vue'

const props = defineProps({ rows: Array })
const emit = defineEmits(['pick', 'remove', 'clear'])
const route = useRoute()
const result = ref(null)
const error = ref('')
const loading = ref(false)
const showUnclassified = ref(true)
const mineral = ref(null)
let request
watch(() => props.rows, () => {
  request?.abort()
  result.value = null
  error.value = ''
  loading.value = false
})
onUnmounted(() => request?.abort())

async function run() {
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
      mineral.value = null
    }
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}
const values = computed(() => {
  if (!result.value) return []
  const selected = result.value.minerals.filter((row) => mineral.value == null || row.mineral_id === mineral.value)
  return showUnclassified.value ? [...selected, { mineral_id: unclassified, name: '未定类',
    values: result.value.records.map(unclassifiedPct) }] : selected
})
// 按表中同一组数值绘图，缺失项保持 null。
const labels = computed(() => result.value?.records.map((record) => record.borehole_code + ' · ' + shortLabel(record)
  + ' (#' + record.analysis_id + ')') ?? [])
const groups = computed(() => chartOptions(values.value.map((row) => row.name), labels.value.map((label, index) => ({
  name: label, data: values.value.map((row) => row.values[index]), itemStyle: { color: mineralColor(index + 1) },
}))))
const stacks = computed(() => chartOptions(labels.value.map((_, index) => '岩心 ' + (index + 1)),
  values.value.map((row) => ({ name: row.name, data: row.values, itemStyle: { color: mineralColor(row.mineral_id) } })), true))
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
      <el-table-column label="钻孔编号" prop="borehole_code" min-width="115" />
      <el-table-column label="岩心箱号" prop="box_code" min-width="85" />
      <el-table-column label="扫描深度" min-width="105">
        <template #default="{ row }">{{ interval(row.depth_from, row.depth_to) }}</template>
      </el-table-column>
      <el-table-column label="解译版本" prop="analysis_version" min-width="152" />
      <el-table-column label="未定类比例" min-width="90">
        <template #default="{ row }">{{ percent(unclassifiedPct(row)) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="145">
        <template #default="{ row }">
          <RouterLink :to="detailLink(row, route.fullPath)">查看详情</RouterLink>
          <el-button link type="primary" @click="emit('remove', row.analysis_id)">移除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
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
        </div>
      </div>
      <div class="compare-charts">
        <div><h3>矿物分类面积占比对比</h3><Chart :option="groups" label="分组柱状图" /></div>
        <div><h3>整体矿物组成</h3><Chart :option="stacks" label="堆叠柱状图" /></div>
      </div>
    </section>
    <section class="surface analysis-section">
      <h2 class="panel-title">详细对比数据</h2>
      <el-table :data="values" size="small" empty-text="没有可用矿物统计">
        <el-table-column label="矿物名称" min-width="108">
          <template #default="{ row }"><i class="swatch" :style="{ background: mineralColor(row.mineral_id) }"></i>{{ row.name }}</template>
        </el-table-column>
        <el-table-column v-for="(record, i) in result.records" :key="record.analysis_id"
          :label="'岩心 ' + (i + 1) + ' · ' + record.borehole_code + ' · ' + shortLabel(record)" min-width="160">
          <template #default="{ row }">{{ percent(row.values[i]) }}</template>
        </el-table-column>
      </el-table>
      <p class="muted">0.00% 表示参与解译但未检出，— 表示未参与解译或无统计。</p>
    </section>
  </template>
</template>

