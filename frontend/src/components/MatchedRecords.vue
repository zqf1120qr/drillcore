<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { interval, percent } from '../format'

const props = defineProps({
  hole: Object,
  filters: Object,
  link: Function,
  mineralName: { type: String, default: '' },
})
const router = useRouter()
const page = ref(1)
const size = 10
const data = ref(null)
const error = ref('')
const loading = ref(false)
const resolvedMineralName = computed(() => props.mineralName || data.value?.items?.[0]?.mineral_name || '目标矿物')

watch(() => props.hole.borehole_id, () => {
  data.value = null
  page.value = 1
})
watch(() => props.filters, () => { page.value = 1 })
watch([() => props.hole.borehole_id, () => props.filters, page], async (_, __, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  error.value = ''
  loading.value = true
  try {
    const result = await api.records(props.hole.borehole_id, {
      ...props.filters, offset: (page.value - 1) * size, limit: size,
    }, controller.signal)
    if (!controller.signal.aborted) data.value = result
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })

function openRecord(row, _, event) {
  if (event?.target?.closest('a, button')) return
  router.push(props.link(props.hole, row.analysis_id))
}
</script>

<template>
  <div class="expanded-records" v-loading="loading">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-else :data="data?.items ?? []" size="small" empty-text="没有匹配的解译记录" @row-click="openRecord">
      <el-table-column label="岩心箱号" prop="box_code" min-width="90" />
      <el-table-column label="扫描深度区间" min-width="130">
        <template #default="{ row }">{{ interval(row.depth_from, row.depth_to) }}</template>
      </el-table-column>
      <el-table-column label="解译版本" prop="analysis_version" min-width="170" />
      <el-table-column v-if="filters.mineral_id" :label="resolvedMineralName + ' 占比'" min-width="156">
        <template #default="{ row }">
          <div class="mini-pct-cell">
            <span class="mini-pct-bar" aria-hidden="true">
              <span class="mini-pct-fill" :style="{ width: Math.min(100, Math.max(0, Number(row.area_pct) || 0)) + '%' }"></span>
            </span>
            <span class="mini-pct-value">{{ percent(row.area_pct) }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="94" align="center">
        <template #default="{ row }"><RouterLink :to="link(hole, row.analysis_id)">查看详情</RouterLink></template>
      </el-table-column>
    </el-table>
    <el-pagination v-if="data?.match_count > size" v-model:current-page="page"
      :page-size="size" :total="data.match_count" layout="prev, pager, next" small />
  </div>
</template>
