<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'
import Longitudinal from '../components/analysis/Longitudinal.vue'
import Compare from '../components/analysis/Compare.vue'
import Similar from '../components/analysis/Similar.vue'
import RecordPicker from '../components/analysis/RecordPicker.vue'

const route = useRoute()
const router = useRouter()
const queryOrigin = computed(() => route.query.from === 'query' && typeof route.query.session === 'string')
const originContext = computed(() => queryOrigin.value ? { from: 'query', session: route.query.session } : {})
const tabs = ['longitudinal', 'compare', 'similar']
const tab = computed({
  get: () => tabs.includes(route.query.tab) ? route.query.tab : 'longitudinal',
  set: (value) => router.replace({ name: 'analysis', query: { tab: value, ...originContext.value } }),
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
    const refId = Number(route.query.reference || sessionStorage.getItem('drillcore.analysis.reference'))
    const restored = await Promise.allSettled(ids.map((id) => api.analysis(id, signal)))
    if (signal.aborted) return
    comparison.value = restored.filter((item) => item.status === 'fulfilled').map((item) => item.value)
    if (refId > 0 && !reference.value) reference.value = await api.analysis(refId, signal)
    const addId = Number(route.query.add)
    if (addId > 0) {
      const record = await api.analysis(addId, signal)
      if (!signal.aborted) add(record)
    }
    if (!signal.aborted && (route.query.add || route.query.reference || route.query.hole || route.query.segment)) {
      const query = { ...route.query }; delete query.add; delete query.reference; delete query.hole; delete query.segment
      router.replace({ name: 'analysis', query })
    }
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
  if (purpose.value === 'compare') record.forEach(add)
  else reference.value = record
  picker.value = false
}
async function clearComparison() {
  try {
    await ElMessageBox.confirm('清空当前对比对象？', '确认清空', { confirmButtonText: '清空', cancelButtonText: '取消', type: 'warning' })
    comparison.value = []
  } catch { /* 用户取消 */ }
}
</script>

<template>
  <div class="analysis-page">
    <div v-if="queryOrigin" class="breadcrumb">
      <RouterLink :to="{ name: 'query', query: { session: route.query.session } }">返回智能查询</RouterLink>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-tabs v-model="tab" aria-label="数据分析">
      <el-tab-pane label="钻孔纵向分布" name="longitudinal" lazy>
        <Longitudinal :holes="holes" :minerals="minerals" @add="add" />
      </el-tab-pane>
      <el-tab-pane label="多岩心对比" name="compare" lazy>
        <Compare :rows="comparison" @pick="openPicker('compare')" @clear="clearComparison"
          @remove="id => comparison = comparison.filter(row => row.analysis_id !== id)" />
      </el-tab-pane>
      <el-tab-pane label="相似岩心查询" name="similar" lazy>
        <Similar :reference="reference" :holes="holes" :added="comparison.map(row => row.analysis_id)" @pick="openPicker('similar')" @add="add" @compare="tab = 'compare'" />
      </el-tab-pane>
    </el-tabs>
    <RecordPicker v-model="picker" :holes="holes" :title="purpose === 'compare' ? '添加对比岩心' : '选择参考岩心'"
      :multiple="purpose === 'compare'" :excluded="purpose === 'compare' ? comparison.map(row => row.analysis_id) : []" @select="choose" />
  </div>
</template>

