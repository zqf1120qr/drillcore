<script setup>
import { computed, ref, watch } from 'vue'
import { ElDialog } from 'element-plus'
import { api } from '../../api'
import { interval } from '../../format'

const props = defineProps({ modelValue: Boolean, holes: Array, title: String, multiple: Boolean, excluded: { type: Array, default: () => [] } })
const emit = defineEmits(['update:modelValue', 'select'])
const hole = ref('')
const box = ref('')
const query = ref('')
const page = ref(1)
const rows = ref([])
const hasMore = ref(false)
const loading = ref(false)
const error = ref('')
const pageSize = 10
const chosen = ref([])
const available = computed(() => Math.max(0, 8 - props.excluded.length))
const contains = row => chosen.value.some(item => item.analysis_id === row.analysis_id)
watch(() => props.modelValue, open => { if (open) chosen.value = [] })
function toggle(row) {
  if (contains(row)) chosen.value = chosen.value.filter(item => item.analysis_id !== row.analysis_id)
  else if (chosen.value.length < available.value && !props.excluded.includes(row.analysis_id)) chosen.value = [...chosen.value, row]
}

watch([() => props.modelValue, hole, query, page], async ([open, borehole, boxCode, current], _, cleanup) => {
  if (!open) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  loading.value = true
  error.value = ''
  rows.value = []
  hasMore.value = false
  try {
    const records = await api.catalog({
      borehole_id: borehole, box_code: boxCode, offset: (current - 1) * pageSize, limit: pageSize + 1,
    }, controller.signal)
    if (controller.signal.aborted) return
    hasMore.value = records.length > pageSize
    rows.value = records.slice(0, pageSize)
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })
function find() { page.value = 1; query.value = box.value.trim() }
function reset() { hole.value = ''; box.value = ''; find() }
</script>

<template>
  <el-dialog :model-value="modelValue" :title="title" width="min(820px, 94vw)"
    @update:model-value="emit('update:modelValue', $event)">
    <form class="analysis-toolbar picker-filters" @submit.prevent="find">
      <el-select v-model="hole" aria-label="筛选钻孔" placeholder="全部钻孔" clearable @change="page = 1">
        <el-option v-for="item in holes" :key="item.borehole_id" :label="item.borehole_name + ' · ' + item.borehole_code" :value="item.borehole_id" />
      </el-select>
      <el-input v-model="box" placeholder="请输入岩心箱号" aria-label="筛选岩心箱号" clearable />
      <el-button native-type="submit">筛选</el-button><el-button @click="reset">重置</el-button>
    </form>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-loading="loading" :data="rows" size="small" :empty-text="loading ? '正在加载' : error ? '读取失败，请重试' : '没有匹配记录'">
      <el-table-column v-if="multiple" label="选择" width="78">
        <template #default="{ row }">
          <span v-if="excluded.includes(row.analysis_id)" class="muted">已添加</span>
          <el-checkbox v-else :model-value="contains(row)" :disabled="!contains(row) && chosen.length >= available"
            :aria-label="'选择 ' + row.box_code + ' 箱'" @change="toggle(row)" />
        </template>
      </el-table-column>
      <el-table-column label="钻孔名称" prop="borehole_name" min-width="100" />

      <el-table-column label="箱号" prop="box_code" min-width="65" />
      <el-table-column label="扫描深度" min-width="105">
        <template #default="{ row }">{{ interval(row.depth_from, row.depth_to) }}</template>
      </el-table-column>
      <el-table-column label="版本" prop="analysis_version" min-width="133" />
      <el-table-column v-if="!multiple" label="操作" width="86">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="excluded.includes(row.analysis_id)" @click="emit('select', row)">
            {{ excluded.includes(row.analysis_id) ? '已添加' : '选择' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    <template #footer>
      <div class="picker-footer"><div><el-button :disabled="page <= 1 || loading" @click="page--">上一页</el-button>
      <span class="picker-page">第 {{ page }} 页</span>
      <el-button :disabled="!hasMore || loading" @click="page++">下一页</el-button></div>
      <div class="analysis-actions"><span v-if="multiple">已选 {{ chosen.length }} / 最多 {{ available }} 条</span>
        <el-button @click="emit('update:modelValue', false)">取消</el-button>
        <el-button v-if="multiple" type="primary" :disabled="!chosen.length" @click="emit('select', chosen)">确认添加</el-button>
      </div></div>
    </template>
  </el-dialog>
</template>

