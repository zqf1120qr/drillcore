<script setup>
import { ref, watch } from 'vue'
import { api } from '../api'
import { interval, percent } from '../format'

const props = defineProps({ hole: Object, filters: Object, link: Function })
const page = ref(1)
const size = 10
const data = ref(null)
const error = ref('')
const loading = ref(false)
watch([() => props.hole.borehole_id, () => props.filters], () => { page.value = 1 })
watch([() => props.hole.borehole_id, () => props.filters, page], async (_, __, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  data.value = null
  error.value = ''
  loading.value = true
  try {
    data.value = await api.records(props.hole.borehole_id, {
      ...props.filters, offset: (page.value - 1) * size, limit: size,
    }, controller.signal)
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <div class="expanded-records" v-loading="loading">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-else :data="data?.items ?? []" size="small" empty-text="没有匹配的解译记录">
      <el-table-column label="岩心箱号" prop="box_code" min-width="90" />
      <el-table-column label="扫描深度区间" min-width="130">
        <template #default="{ row }">{{ interval(row.depth_from, row.depth_to) }}</template>
      </el-table-column>
      <el-table-column label="解译版本" prop="analysis_version" min-width="170" />
      <el-table-column v-if="filters.mineral_id" label="目标矿物" prop="mineral_name" />
      <el-table-column v-if="filters.mineral_id" label="矿物面积占比" min-width="100">
        <template #default="{ row }">{{ percent(row.area_pct) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="94">
        <template #default="{ row }"><RouterLink :to="link(hole, row.analysis_id)">查看详情</RouterLink></template>
      </el-table-column>
    </el-table>
    <el-pagination v-if="data?.match_count > size" v-model:current-page="page"
      :page-size="size" :total="data.match_count" layout="prev, pager, next" small />
  </div>
</template>

