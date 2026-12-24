<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, RefreshRight, Search } from '@element-plus/icons-vue'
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
const showAdvanced = ref(false)
const advancedKeys = ['box_code', 'depth_from', 'depth_to']
const advancedCount = computed(() => advancedKeys.filter((key) => form[key] != null && String(form[key]).trim() !== '').length)

watch(() => props.filters, (values) => {
  Object.keys(form).forEach((key) => delete form[key])
  Object.assign(form, values)
  error.value = ''
  if (!props.compact && advancedKeys.some((key) => values[key] != null && String(values[key]).trim() !== '')) {
    showAdvanced.value = true
  }
}, { immediate: true })

function submit() {
  const values = Object.fromEntries(Object.entries(form)
    .filter(([, value]) => value != null && String(value).trim() !== '')
    .map(([key, value]) => [key, String(value).trim()]))
  error.value = checkFilters(values)
  if (!error.value) emit('apply', values)
}

function onMineralChange(value) {
  if (!value) delete form.min_area_pct
  if (!props.compact) submit()
}

function reset() {
  Object.keys(form).forEach((key) => delete form[key])
  error.value = ''
  emit('apply', {})
}
</script>

<template>
  <form class="filters" :class="{ compact, 'filters-overview': !compact }" @submit.prevent="submit">
    <template v-if="compact">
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
          @change="onMineralChange">
          <el-option v-for="mineral in minerals" :key="mineral.mineral_id" :label="mineral.mineral_name" :value="String(mineral.mineral_id)" />
        </el-select>
      </label>
      <label v-if="form.mineral_id"><span>最低面积占比</span>
        <el-input v-model="form.min_area_pct" type="number" min="0" max="100" step="any" placeholder="≥ 百分比">
          <template #suffix>%</template>
        </el-input>
      </label>
      <div class="filter-actions">
        <el-button type="primary" native-type="submit" :icon="Search">查询</el-button>
        <el-button native-type="button" :icon="RefreshRight" @click="reset">重置</el-button>
      </div>
    </template>

    <template v-else>
      <div class="filters-primary">
        <label class="filter-search"><span>钻孔搜索</span>
          <el-input v-model="form.keyword" placeholder="搜索钻孔名称或编号" :prefix-icon="Search" clearable @clear="submit" />
        </label>
        <label><span>数据来源</span>
          <el-select v-model="form.source_scope" placeholder="全部来源" clearable aria-label="数据来源" @change="submit">
            <el-option v-for="source in sources" :key="source" :label="source" :value="source" />
          </el-select>
        </label>
        <div class="mineral-combo">
          <span>目标矿物</span>
          <div class="mineral-combo-inputs">
            <el-select v-model="form.mineral_id" placeholder="全部矿物" clearable filterable aria-label="目标矿物"
              @change="onMineralChange">
              <el-option v-for="mineral in minerals" :key="mineral.mineral_id" :label="mineral.mineral_name" :value="String(mineral.mineral_id)" />
            </el-select>
            <el-input v-if="form.mineral_id" v-model="form.min_area_pct" class="mineral-pct-input"
              type="number" min="0" max="100" step="any" placeholder="≥ 占比" aria-label="最低面积占比">
              <template #suffix>%</template>
            </el-input>
          </div>
        </div>
        <div class="filter-actions">
          <el-button type="primary" native-type="submit" :icon="Search">查询</el-button>
          <el-button native-type="button" :icon="RefreshRight" @click="reset">重置</el-button>
          <el-button native-type="button" :type="advancedCount ? 'primary' : 'default'"
            :plain="Boolean(advancedCount)" :aria-expanded="showAdvanced"
            @click="showAdvanced = !showAdvanced">
            高级筛选<template v-if="advancedCount"> ({{ advancedCount }})</template>
            <el-icon class="el-icon--right"><ArrowUp v-if="showAdvanced" /><ArrowDown v-else /></el-icon>
          </el-button>
        </div>
      </div>

      <div v-if="showAdvanced" class="filters-advanced">
        <label><span>岩心箱号</span><el-input v-model="form.box_code" placeholder="输入岩心箱号" clearable @clear="submit" /></label>
        <div class="depth-field">
          <span>扫描深度</span>
          <div class="depth-inputs">
            <el-input v-model="form.depth_from" type="number" step="any" placeholder="起始（m）" aria-label="起始深度" />
            <span aria-hidden="true">–</span>
            <el-input v-model="form.depth_to" type="number" step="any" placeholder="终止（m）" aria-label="终止深度" />
          </div>
        </div>
      </div>
    </template>

    <div v-if="error" class="form-error" role="alert">{{ error }}</div>
  </form>
</template>
