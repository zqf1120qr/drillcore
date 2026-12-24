<script>
import { api, decodeMatrix } from '../../api'

const MAX_CACHE = 40
const metaCache = new Map()
const bitmapCache = new Map()
const matrixPending = new Map()

function setLru(map, key, value) {
  if (map.has(key)) map.delete(key)
  map.set(key, value)
  while (map.size > MAX_CACHE) {
    map.delete(map.keys().next().value)
  }
}

function getLru(map, key) {
  if (!map.has(key)) return undefined
  const value = map.get(key)
  map.delete(key)
  map.set(key, value)
  return value
}

function fetchMeta(id) {
  const cached = getLru(metaCache, id)
  if (cached) return cached
  const promise = api.raster(id).catch((err) => {
    metaCache.delete(id)
    throw err
  })
  setLru(metaCache, id, promise)
  return promise
}

function fetchBitmap(id, metadata) {
  const cached = getLru(bitmapCache, id)
  if (cached) return Promise.resolve(cached)
  if (matrixPending.has(id)) return matrixPending.get(id)
  const promise = api.matrix(id).then((bytes) => {
    const values = decodeMatrix(bytes, metadata)
    const data = new Uint8ClampedArray(metadata.width * metadata.height * 4)
    const palette = new Map(metadata.classes.map((entry) => [entry.code, [...entry.rgb, 255]]))
    for (let i = 0; i < values.length; i++) {
      const rgba = palette.get(values[i])
      if (rgba) data.set(rgba, i * 4)
    }
    const bitmap = { width: metadata.width, height: metadata.height, data }
    setLru(bitmapCache, id, bitmap)
    return bitmap
  }).finally(() => {
    matrixPending.delete(id)
  })
  matrixPending.set(id, promise)
  return promise
}
</script>

<script setup>
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

const props = defineProps({ id: Number, mode: String })
const holder = ref(null)
const canvas = ref(null)
const meta = ref(null)
const error = ref('')
const visible = ref(false)
const drawn = ref(false)
let loadingClass = false
let disposed = false
let observer

async function loadClassification() {
  if (!meta.value || drawn.value || loadingClass || disposed) return
  loadingClass = true
  try {
    const bitmap = await fetchBitmap(props.id, meta.value)
    if (disposed) return
    await nextTick()
    if (disposed || !canvas.value) return
    const context = canvas.value.getContext('2d')
    context.putImageData(new ImageData(bitmap.data, bitmap.width, bitmap.height), 0, 0)
    drawn.value = true
  } catch (e) {
    if (!disposed) error.value = e.message
  } finally {
    loadingClass = false
  }
}

async function loadMeta() {
  if (visible.value || disposed) return
  visible.value = true
  observer?.disconnect()
  try {
    const metadata = await fetchMeta(props.id)
    if (disposed) return
    meta.value = metadata
    if (props.mode === 'classification') await loadClassification()
  } catch (e) {
    if (!disposed) error.value = e.message
  }
}

watch(() => props.mode, (mode) => {
  if (mode === 'classification' && visible.value && meta.value && !drawn.value) {
    error.value = ''
    loadClassification()
  }
})

onMounted(() => {
  // 滚动到可见区段时才读取元数据，且仅在分类图模式下按需拉取矩阵。
  observer = new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting)) loadMeta()
  })
  observer.observe(holder.value)
})
onUnmounted(() => {
  disposed = true
  observer?.disconnect()
})
</script>

<template>
  <div ref="holder" class="analysis-raster">
    <span v-if="error" class="muted">{{ error }}</span>
    <span v-else-if="!meta" class="muted">载入图像…</span>
    <template v-else>
      <canvas v-show="mode === 'classification'" ref="canvas" :width="meta.width" :height="meta.height" aria-label="矿物分类预览" />
      <img v-if="mode === 'rgb' && meta.rgb" :src="api.fileUrl(meta.rgb.file_id)" alt="RGB 叠加预览">
      <span v-else-if="mode === 'rgb'" class="muted">暂无 RGB 叠加图</span>
    </template>
  </div>
</template>

