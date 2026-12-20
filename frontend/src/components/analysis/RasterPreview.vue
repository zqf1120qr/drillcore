<script setup>
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import { api, decodeMatrix } from '../../api'

const props = defineProps({ id: Number, mode: String })
const holder = ref(null)
const canvas = ref(null)
const meta = ref(null)
const error = ref('')
const controller = new AbortController()
let observer

async function load() {
  observer.disconnect()
  try {
    const [metadata, bytes] = await Promise.all([
      api.raster(props.id, controller.signal), api.matrix(props.id, controller.signal),
    ])
    if (controller.signal.aborted) return
    meta.value = metadata
    const values = decodeMatrix(bytes, metadata)
    await nextTick()
    if (!canvas.value) return
    const context = canvas.value.getContext('2d')
    const image = context.createImageData(metadata.width, metadata.height)
    const palette = new Map(metadata.classes.map((entry) => [entry.code, [...entry.rgb, 255]]))
    for (let i = 0; i < values.length; i++) image.data.set(palette.get(values[i]), i * 4)
    context.putImageData(image, 0, 0)
  } catch (e) {
    if (!controller.signal.aborted) error.value = e.message
  }
}
onMounted(() => {
  // 滚动到可见区段时才读取该记录的原始栅格。
  observer = new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting)) load()
  })
  observer.observe(holder.value)
})
onUnmounted(() => { observer?.disconnect(); controller.abort() })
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

