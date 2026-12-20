<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from '../api'
import Longitudinal from '../components/analysis/Longitudinal.vue'
import Compare from '../components/analysis/Compare.vue'
import Similar from '../components/analysis/Similar.vue'
import RecordPicker from '../components/analysis/RecordPicker.vue'

const route = useRoute()
const router = useRouter()
const tabs = ['longitudinal', 'compare', 'similar']
const tab = computed({
  get: () => tabs.includes(route.query.tab) ? route.query.tab : 'longitudinal',
  set: (value) => router.replace({ name: 'analysis', query: { tab: value } }),
})
const holes = ref([])
const minerals = ref([])
const error = ref('')
const picker = ref(false)
const purpose = ref('compare')
const controller = new AbortController()
const comparison = ref([])
const reference = ref(null)

onMounted(async () => {
  // 详情页跳转回来时重新读取所选记录，保留对比对象和参考岩心的 ID。
  try {
    const signal = controller.signal
    const [holeList, mineralList] = await Promise.all([api.boreholes(signal), api.minerals(signal)])
    holes.value = holeList
    minerals.value = mineralList
    const ids = JSON.parse(sessionStorage.getItem('drillcore.analysis.comparison') ?? '[]')
    const refId = Number(sessionStorage.getItem('drillcore.analysis.reference'))
    const restored = await Promise.allSettled(ids.map((id) => api.analysis(id, signal)))
    if (signal.aborted) return
    comparison.value = restored.filter((item) => item.status === 'fulfilled').map((item) => item.value)
    if (refId > 0 && !reference.value) reference.value = await api.analysis(refId, signal)
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  }
})
onUnmounted(() => controller.abort())
watch(comparison, (rows) => sessionStorage.setItem('drillcore.analysis.comparison', JSON.stringify(rows.map((row) => row.analysis_id))))
watch(reference, (row) => sessionStorage.setItem('drillcore.analysis.reference', row?.analysis_id ?? ''))

function openPicker(value) { purpose.value = value; picker.value = true }
function add(record) {
  if (comparison.value.some((row) => row.analysis_id === record.analysis_id)) {
    ElMessage.info('此记录已在对比列表中')
  } else if (comparison.value.length >= 8) {
    ElMessage.warning('最多同时对比八条记录')
  } else {
    comparison.value = [...comparison.value, record]
    ElMessage.success('已加入多岩心对比')
  }
}
function choose(record) {
  if (purpose.value === 'compare') add(record)
  else reference.value = record
  picker.value = false
}
</script>

<template>
  <div class="analysis-page">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-tabs v-model="tab" aria-label="数据分析">
      <el-tab-pane label="钻孔纵向分布" name="longitudinal" lazy>
        <Longitudinal :holes="holes" :minerals="minerals" @add="add" />
      </el-tab-pane>
      <el-tab-pane label="多岩心对比" name="compare" lazy>
        <Compare :rows="comparison" @pick="openPicker('compare')" @clear="comparison = []"
          @remove="id => comparison = comparison.filter(row => row.analysis_id !== id)" />
      </el-tab-pane>
      <el-tab-pane label="相似岩心查询" name="similar" lazy>
        <Similar :reference="reference" :holes="holes" @pick="openPicker('similar')" @add="add" />
      </el-tab-pane>
    </el-tabs>
    <RecordPicker v-model="picker" :holes="holes" :title="purpose === 'compare' ? '添加对比岩心' : '选择参考岩心'"
      :excluded="purpose === 'compare' ? comparison.map(row => row.analysis_id) : []" @select="choose" />
  </div>
</template>

