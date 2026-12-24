<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { number, percent, rgb } from '../format'

const props = defineProps({ profile: Object, classes: Array, selectedRow: Number, highlight: Number })
const emit = defineEmits(['hover-row', 'highlight'])
const canvas = ref(null)
const hover = ref(null)
const pinned = ref(null)
const row = computed(() => hover.value ?? pinned.value ?? props.selectedRow)
const entries = computed(() => props.profile.codes.map((code) => props.classes.find((item) => item.code === code)))
const activeItems = computed(() => {
  if (row.value == null || !props.profile.rows[row.value]) return []
  return entries.value
    .map((entry, index) => ({ ...entry, pct: props.profile.rows[row.value][index] }))
    .filter((item) => item.pct > 0)
    .sort((a, b) => b.pct - a.pct || a.code - b.code)
})
let observer

function draw() {
  const element = canvas.value
  if (!element) return
  const box = element.getBoundingClientRect()
  const ratio = window.devicePixelRatio || 1
  element.width = box.width * ratio
  element.height = box.height * ratio
  const context = element.getContext('2d')
  const width = element.width, height = element.height
  if (!width || !height) return
  // 按原始行号绘图。没有岩心像元的行保留可见的空隙。
  const rows = props.profile.rows
  rows.forEach((values, index) => {
    if (!values) return
    const top = Math.floor(index * height / rows.length)
    const bottom = Math.floor((index + 1) * height / rows.length)
    let running = 0
    values.forEach((value, column) => {
      const left = Math.round(running * width / 100)
      running += value
      const right = Math.round(running * width / 100)
      context.fillStyle = rgb(entries.value[column].rgb)
      context.globalAlpha = props.highlight == null || entries.value[column].code === props.highlight ? 1 : 0.28
      context.fillRect(left, top, right - left, bottom - top)
    })
  })
  context.globalAlpha = 1
  if (row.value != null) {
    const y = (row.value + 0.5) * height / rows.length
    context.fillStyle = '#ffffff'
    context.fillRect(0, y - ratio, width, 2 * ratio)
    context.fillStyle = pinned.value != null && hover.value == null ? '#ff9800' : '#1d395d'
    context.fillRect(0, y, width, ratio)
  }
}

function rowAt(event) {
  const box = canvas.value.getBoundingClientRect()
  return Math.max(0, Math.min(props.profile.rows.length - 1,
    Math.floor((event.clientY - box.top) * props.profile.rows.length / box.height)))
}

function locate(event) {
  hover.value = rowAt(event)
  emit('hover-row', hover.value)
}

function leave() {
  hover.value = null
  emit('hover-row', pinned.value)
}

function togglePin(event) {
  const target = rowAt(event)
  pinned.value = pinned.value === target ? null : target
  emit('hover-row', pinned.value)
}

function clearPin() {
  pinned.value = null
  emit('hover-row', hover.value)
}

watch(() => props.profile, () => {
  pinned.value = null
  hover.value = null
  emit('hover-row', null)
})
watch([() => props.profile, row, () => props.highlight, pinned, hover], draw)
onMounted(() => {
  observer = new ResizeObserver(draw)
  observer.observe(canvas.value)
  draw()
})
onUnmounted(() => {
  observer?.disconnect()
  emit('hover-row', null)
})
</script>

<template>
  <div class="profile-layout">
    <div class="profile-axis">
      <span>图像行 0</span>
      <span>{{ Math.floor((profile.rows.length - 1) / 2) }}</span>
      <span>{{ profile.rows.length - 1 }}</span>
    </div>
    <div class="profile-plot">
      <canvas ref="canvas" aria-label="按图像行排列的矿物堆叠分布剖面"
        @pointermove="locate" @pointerleave="leave" @click="togglePin" />
      <div class="profile-scale"><span>0%</span><span>50%</span><span>100%</span></div>
    </div>
    <div class="profile-info">
      <h3>岩心像元分类面积占比</h3>
      <p v-if="row == null" class="muted">悬停或点击剖面，或在分类图选择像元以查看对应行。</p>
      <template v-else>
        <p class="profile-row-meta">
          <span><strong>图像行 {{ row }}</strong> · 岩心像元 {{ number(profile.core_pixels[row]) }}</span>
          <el-tag v-if="pinned != null" size="small" type="warning" closable @close="clearPin">已固定</el-tag>
        </p>
        <p v-if="!profile.rows[row]" class="muted">该行无岩心像元</p>
        <p v-else-if="!activeItems.length" class="muted">该行暂无占比大于 0% 的类别</p>
        <ul v-else class="profile-list">
          <li v-for="item in activeItems" :key="item.code">
            <button type="button" class="profile-item-btn"
              :class="{ selected: highlight === item.code, dimmed: highlight != null && highlight !== item.code }"
              @click="emit('highlight', item.code)">
              <span class="profile-item-name">
                <i class="swatch" :style="{ background: rgb(item.rgb) }"></i>{{ item.name }}
              </span>
              <span class="profile-item-pct">{{ percent(item.pct) }}</span>
            </button>
          </li>
        </ul>
      </template>
    </div>
  </div>
</template>
