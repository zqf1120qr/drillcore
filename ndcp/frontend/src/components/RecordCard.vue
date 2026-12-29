<script setup>
import { computed } from 'vue'

const props = defineProps({ record: { type: Object, default: null } })

const FIELDS = [
  ['孔号', 'zkbh'], ['名称', 'zkmc'], ['深度(m)', 'zksd'], ['省份', 'sheng'], ['市', 'shi'], ['县', 'xian'],
  ['位置', 'zkwz'], ['数据类型', 'zklx'], ['岩心类别', 'zklb'], ['孔口高程', 'kkgch'], ['开孔日期', 'zkrq'],
  ['保管单位', 'bgdwmc'], ['实物档号', 'swdzldh'], ['岩心长度', 'zklll'], ['数据来源', 'data_kind'],
  ['坐标', 'coord'], ['项目编号', 'xmid'], ['dataId', 'data_id'],
]

const view = computed(() => {
  const r = props.record
  if (!r) return null
  const v = { ...(r.raw && typeof r.raw === 'object' ? r.raw : {}), ...r }
  if (v.lon && v.lat) v.coord = `${v.lon}, ${v.lat}`
  v.fields = FIELDS.filter(([, k]) => v[k] != null && v[k] !== '').map(([label, key]) => [label, v[key]])
  v.json = JSON.stringify(r.raw && Object.keys(r.raw).length ? r.raw : r, null, 2)
  return v
})
</script>

<template>
  <div v-if="!view" class="empty-hint">选择左侧记录查看详情</div>
  <div v-else>
    <div class="rec-title">
      <span>{{ view.zkbh || '—' }}</span>
      <el-tag v-if="view.zklb" size="small" effect="plain">{{ view.zklb }}</el-tag>
    </div>
    <div class="rec-sub">{{ view.xmmc || view.zkmc || '' }}</div>
    <div class="kv">
      <div v-for="[label, value] in view.fields" :key="label">
        <span>{{ label }}</span><b>{{ value }}</b>
      </div>
    </div>
    <details>
      <summary>原始 JSON</summary>
      <pre class="json">{{ view.json }}</pre>
    </details>
  </div>
</template>
