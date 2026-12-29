<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import RecordCard from '../components/RecordCard.vue'
import { api } from '../api'

const q = ref('')
const sheng = ref('')
const provinces = ref([])
const rows = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const record = ref(null)
const recordLoading = ref(false)
let controller = null

const fmt = (n) => Number(n || 0).toLocaleString('zh-CN')

async function load() {
  controller?.abort()
  controller = new AbortController()
  loading.value = true
  error.value = ''
  try {
    const data = await api.core({ q: q.value.trim(), sheng: sheng.value, limit: pageSize, offset: (page.value - 1) * pageSize }, controller.signal)
    rows.value = data.items
    total.value = data.total
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

async function openRecord(row) {
  recordLoading.value = true
  try {
    record.value = await api.record(row.data_id)
  } catch (e) {
    error.value = e.message
  } finally {
    recordLoading.value = false
  }
}

onMounted(async () => {
  try {
    const charts = await api.charts()
    provinces.value = (charts.provinces ?? []).map((p) => p.name)
  } catch { /* ignore */ }
  load()
})
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div>
    <div class="toolbar">
      <el-input v-model="q" placeholder="孔号 / 项目名称" clearable @keyup.enter="search" @clear="search" />
      <el-select v-model="sheng" placeholder="全部省份" clearable @change="search">
        <el-option v-for="p in provinces" :key="p" :label="p" :value="p" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
      <span class="grow"></span>
      <span class="count">共 {{ fmt(total) }} 条</span>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon style="margin-bottom:10px" />

    <div class="detail-grid">
      <div class="panel table-panel">
        <el-table :data="rows" v-loading="loading" height="600" highlight-current-row row-key="data_id" @row-click="openRecord">
          <el-table-column prop="zkbh" label="孔号" width="120" />
          <el-table-column prop="xmmc" label="项目名称" min-width="300" show-overflow-tooltip />
          <el-table-column prop="zksd" label="深度(m)" width="90" align="right" />
          <el-table-column prop="sheng" label="省份" width="100" />
          <el-table-column prop="zklb" label="岩心类别" width="90" />
          <el-table-column label="坐标" width="170">
            <template #default="{ row }">{{ row.lon }}, {{ row.lat }}</template>
          </el-table-column>
        </el-table>
        <div class="pager">
          <el-pagination
            :current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next, jumper"
            @current-change="(p) => { page = p; load() }"
          />
        </div>
      </div>
      <div class="panel" v-loading="recordLoading">
        <h2 class="panel-title">数字化岩心详情</h2>
        <RecordCard :record="record" />
      </div>
    </div>
  </div>
</template>
