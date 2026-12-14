<script setup>
import { reactive, ref, watch } from 'vue'
import { Search, RefreshRight } from '@element-plus/icons-vue'
import { checkFilters } from '../format'

const props = defineProps({
  filters: { type: Object, required: true },
  minerals: { type: Array, required: true },
  sources: { type: Array, default: () => [] },
  compact: Boolean,
})
const emit = defineEmits(['apply'])
const form = reactive({})
const error = ref('')
watch(() => props.filters, (values) => {
  Object.keys(form).forEach((key) => delete form[key])
  Object.assign(form, values)
  error.value = ''
}, { immediate: true })

function submit() {
  const values = Object.fromEntries(Object.entries(form)
    .filter(([, value]) => value != null && String(value).trim() !== '')
    .map(([key, value]) => [key, String(value).trim()]))
  error.value = checkFilters(values)
  if (!error.value) emit('apply', values)
}

function reset() {
  Object.keys(form).forEach((key) => delete form[key])
  error.value = ''
  emit('apply', {})
}
</script>

<template>
  <form class="filters" :class="{ compact }" @submit.prevent="submit">
    <label v-if="!compact"><span>钻孔名称或编号</span>
      <el-input v-model="form.keyword" placeholder="输入钻孔名称或编号" :prefix-icon="Search" clearable />
    </label>
    <label v-if="!compact"><span>数据来源</span>
      <el-select v-model="form.source_scope" placeholder="全部来源" clearable aria-label="数据来源">
        <el-option v-for="source in sources" :key="source" :label="source" :value="source" />
      </el-select>
    </label>
    <label><span>岩心箱号</span><el-input v-model="form.box_code" placeholder="输入岩心箱号" clearable /></label>
    <div class="depth-field">
      <span>扫描深度</span>
      <div class="depth-inputs">
        <el-input v-model="form.depth_from" type="number" step="any" placeholder="起始（m）" aria-label="起始深度" />
        <span aria-hidden="true">–</span>
        <el-input v-model="form.depth_to" type="number" step="any" placeholder="终止（m）" aria-label="终止深度" />
      </div>
    </div>
    <label><span>目标矿物</span>
      <el-select v-model="form.mineral_id" placeholder="全部矿物" clearable filterable aria-label="目标矿物"
        @change="value => { if (!value) delete form.min_area_pct }">
        <el-option v-for="mineral in minerals" :key="mineral.mineral_id" :label="mineral.mineral_name" :value="String(mineral.mineral_id)" />
      </el-select>
    </label>
    <label><span>最低面积占比</span>
      <el-input v-model="form.min_area_pct" type="number" min="0" max="100" step="any" placeholder="≥ 百分比" :disabled="!form.mineral_id">
        <template #suffix>%</template>
      </el-input>
    </label>
    <div class="filter-actions">
      <el-button type="primary" native-type="submit" :icon="Search">查询</el-button>
      <el-button native-type="button" :icon="RefreshRight" @click="reset">重置</el-button>
    </div>
    <div v-if="error" class="form-error" role="alert">{{ error }}</div>
  </form>
</template>

