<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { FullScreen, Link, RefreshLeft, ZoomIn, ZoomOut } from '@element-plus/icons-vue'
import { api } from '../api'
import { rgb } from '../format'

const props = defineProps({ meta: Object, matrix: Object, highlight: Number, region: Object })
const emit = defineEmits(['pixel', 'highlight', 'region', 'update:highlight'])
const viewer = ref(null)
const layers = reactive({
  rgb: { zoom: 1, x: 0, y: 0 },
  classification: { zoom: 1, x: 0, y: 0 },
})
const mode = ref(props.meta.rgb ? 'both' : 'classification')
const focus = ref('classification')
const linked = ref(props.meta.aligned)
const locked = ref(false)
const tool = ref('browse')
const vertices = ref([])
let drawing = false
let drawingPointer = null
const canComplete = computed(() => tool.value === 'rectangle'
  ? vertices.value.length === 2 && vertices.value[0].every((value, i) => value !== vertices.value[1][i])
  : tool.value === 'polygon' && vertices.value.length >= 3)
const point = ref(null)
const imageError = ref('')
const fullscreen = ref(false)
const canvas = {}
const colors = computed(() => new Map(props.meta.classes.map((entry) => [entry.code, entry])))
const kinds = computed(() => mode.value === 'both' ? ['rgb', 'classification'] : [mode.value])
const names = { rgb: 'RGB 叠加图', classification: '矿物分类图' }
let observer, frame, drag, overlay
const classification = document.createElement('canvas')

function setCanvas(kind, element) {
  if (canvas[kind] === element) return
  if (canvas[kind]) observer?.unobserve(canvas[kind])
  canvas[kind] = element
  if (element) observer?.observe(element)
}

function buildClassification() {
  const { width, height } = props.meta
  classification.width = width
  classification.height = height
  const context = classification.getContext('2d')
  const pixels = context.createImageData(width, height)
  // 在离屏画布生成原始分辨率影像，浏览变换不改变分类矩阵。
  const palette = new Map(props.meta.classes.map((entry) => [
    entry.code, props.highlight == null || entry.code === props.highlight
      ? entry.rgb : entry.rgb.map((channel) => Math.round(channel * 0.26 + 43)),
  ]))
  props.matrix.forEach((code, index) => {
    const color = palette.get(code)
    const offset = index * 4
    pixels.data[offset] = color[0]
    pixels.data[offset + 1] = color[1]
    pixels.data[offset + 2] = color[2]
    pixels.data[offset + 3] = 255
  })
  context.putImageData(pixels, 0, 0)
  scheduleRender()
}

function sourceSize(kind) {
  return kind === 'rgb' ? props.meta.rgb : props.meta
}

// 坐标使用 Canvas 内容盒，避免边框在高倍缩放时引起像元偏移。
function canvasBox(element) {
  const rect = element.getBoundingClientRect()
  const css = getComputedStyle(element)
  const left = parseFloat(css.borderLeftWidth)
  const top = parseFloat(css.borderTopWidth)
  return {
    left: rect.left + left, top: rect.top + top,
    width: rect.width - left - parseFloat(css.borderRightWidth),
    height: rect.height - top - parseFloat(css.borderBottomWidth),
  }
}

function geometry(kind, element = canvas[kind]) {
  const { width, height } = sourceSize(kind)
  const box = canvasBox(element)
  const view = layers[kind]
  const scale = Math.min((box.width - 14) / width, (box.height - 14) / height) * view.zoom
  return {
    width: box.width, height: box.height, scale,
    x: (box.width - width * scale) / 2 + view.x * box.width,
    y: (box.height - height * scale) / 2 + view.y * box.height,
  }
}

function render() {
  for (const kind of kinds.value) {
    const element = canvas[kind]
    if (!element) continue
    const g = geometry(kind, element)
    if (g.scale <= 0) continue
    const ratio = window.devicePixelRatio || 1
    element.width = Math.round(g.width * ratio)
    element.height = Math.round(g.height * ratio)
    const context = element.getContext('2d')
    context.setTransform(element.width / g.width, 0, 0, element.height / g.height, 0, 0)
    context.imageSmoothingEnabled = kind === 'rgb'
    const image = kind === 'rgb' ? overlay : classification
    const { width, height } = sourceSize(kind)
    if (image) context.drawImage(image, g.x, g.y, width * g.scale, height * g.scale)
    if (kind === 'classification') drawRegion(context, g)
    if (!point.value || (kind === 'rgb' && !linked.value)) continue
    // 十字线对准原始像元中心，且仅在影像范围内显示。
    const x = g.x + (point.value.column + 0.5) * g.scale
    const y = g.y + (point.value.row + 0.5) * g.scale
    context.save()
    context.beginPath()
    context.rect(g.x, g.y, width * g.scale, height * g.scale)
    context.clip()
    context.setLineDash([5, 4])
    context.strokeStyle = '#ffffff'
    context.shadowColor = '#18263e'
    context.shadowBlur = 3
    context.beginPath()
    context.moveTo(g.x, y)
    context.lineTo(g.x + width * g.scale, y)
    context.moveTo(x, g.y)
    context.lineTo(x, g.y + height * g.scale)
    context.stroke()
    context.setLineDash([])
    context.strokeRect(x - 4, y - 4, 8, 8)
    context.restore()
  }
}

function drawRegion(context, g) {
  const shape = vertices.value.length ? tool.value : props.region?.shape
  let points = vertices.value.length ? vertices.value : props.region?.points
  if (!points?.length) return
  if (shape === 'rectangle' && points.length === 2) {
    const [[x0, y0], [x1, y1]] = points
    points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
  }
  context.beginPath()
  points.forEach(([x, y], i) => {
    const screenX = g.x + x * g.scale, screenY = g.y + y * g.scale
    if (i === 0) context.moveTo(screenX, screenY)
    else context.lineTo(screenX, screenY)
  })
  if (points.length > 2) context.closePath()
  context.fillStyle = '#1479ef42'
  context.strokeStyle = '#1263c8'
  context.lineWidth = 2
  context.fill('evenodd')
  context.stroke()
  for (const [x, y] of points) {
    context.fillStyle = '#1263c8'
    context.fillRect(g.x + x * g.scale - 2, g.y + y * g.scale - 2, 4, 4)
  }
}

function changeTool(value) {
  drawing = false
  drawingPointer = null
  tool.value = value
  vertices.value = []
  if (value !== 'browse') {
    if (mode.value === 'rgb') mode.value = 'classification'
    focus.value = 'classification'
    locked.value = false
    updatePoint(null)
  }
  scheduleRender()
}

function undoVertex() {
  if (tool.value === 'polygon') { vertices.value.pop(); scheduleRender() }
}
function cancelRegion(event) {
  if (event.key !== 'Escape' || tool.value === 'browse') return
  drawing = false
  drawingPointer = null
  changeTool('browse')
}
function clearRegion() {
  drawing = false
  drawingPointer = null
  vertices.value = []
  emit('region', null)
  scheduleRender()
}

function completeRegion() {
  if (!canComplete.value) return
  emit('region', { shape: tool.value, points: vertices.value.map((point) => [...point]) })
  changeTool('browse')
}

// 逆变换到原图的连续坐标，避免缩放和平移改变选区。
function regionPoint(event, clamp = false) {
  const kind = 'classification'
  const g = geometry(kind)
  if (g.scale <= 0) return null
  const { x, y } = position(event, kind)
  const result = [(x - g.x) / g.scale, (y - g.y) / g.scale]
  const bounds = [props.meta.width, props.meta.height]
  if (!clamp && result.some((value, i) => value < 0 || value > bounds[i])) return null
  return result.map((value, i) => Math.max(0, Math.min(bounds[i], value)))
}

function scheduleRender() {
  cancelAnimationFrame(frame)
  frame = requestAnimationFrame(render)
}

function linkFrom(kind) {
  if (linked.value) Object.assign(layers[kind === 'rgb' ? 'classification' : 'rgb'], layers[kind])
}

function zoom(factor, kind = focus.value, position) {
  const element = canvas[kind]
  if (!element) return
  const old = geometry(kind, element)
  const view = layers[kind]
  const next = Math.min(24, Math.max(0.5, view.zoom * factor))
  const ratio = next / view.zoom
  if (position) {
    // 缩放前后让光标下的原始像元固定在同一屏幕位置。
    view.x += (1 - ratio) * (position.x - old.width / 2 - view.x * old.width) / old.width
    view.y += (1 - ratio) * (position.y - old.height / 2 - view.y * old.height) / old.height
  }
  view.zoom = next
  linkFrom(kind)
  scheduleRender()
}

function position(event, kind) {
  const rect = canvasBox(canvas[kind])
  return { x: event.clientX - rect.left, y: event.clientY - rect.top }
}

function locate(event, kind) {
  if (kind === 'rgb' && !linked.value) return null
  const { x, y } = position(event, kind)
  const g = geometry(kind)
  const column = Math.floor((x - g.x) / g.scale)
  const row = Math.floor((y - g.y) / g.scale)
  if (column < 0 || column >= props.meta.width || row < 0 || row >= props.meta.height) return null
  return { row, column, ...colors.value.get(props.matrix[row * props.meta.width + column]) }
}

function updatePoint(pixel) {
  point.value = pixel
  emit('pixel', pixel ? { ...pixel, locked: locked.value } : null)
  scheduleRender()
}

function start(event, kind) {
  if (event.button !== 0) return
  focus.value = kind
  const element = canvas[kind]
  if (kind === 'classification' && tool.value !== 'browse' && !event.shiftKey) {
    const vertex = regionPoint(event)
    if (!vertex) return
    if (tool.value === 'rectangle') {
      vertices.value = [vertex, vertex]
      drawing = true
      drawingPointer = event.pointerId
      element.setPointerCapture(event.pointerId)
    } else if (vertices.value.length < 256 && event.detail !== 2) {
      const last = vertices.value.at(-1)
      if (!last || Math.hypot(last[0] - vertex[0], last[1] - vertex[1]) > 0.01) vertices.value.push(vertex)
    }
    scheduleRender()
    return
  }
  element.setPointerCapture(event.pointerId)
  drag = { kind, id: event.pointerId, ...layers[kind], moved: false }
  // 记录拖动起始指针和视口偏移，避免累计鼠标事件造成误差。
  drag.clientX = event.clientX
  drag.clientY = event.clientY
}

function move(event, kind) {
  if (drawing && drawingPointer === event.pointerId) {
    vertices.value[1] = regionPoint(event, true)
    scheduleRender()
    return
  }
  if (kind === 'classification' && tool.value !== 'browse' && !drag) return
  if (drag?.id === event.pointerId && drag.kind === kind) {
    const dx = event.clientX - drag.clientX, dy = event.clientY - drag.clientY
    if (Math.hypot(dx, dy) > 4) drag.moved = true
    if (drag.moved) {
      const g = geometry(kind)
      layers[kind].x = drag.x + dx / g.width
      layers[kind].y = drag.y + dy / g.height
      linkFrom(kind)
      scheduleRender()
      return
    }
  }
  if (!locked.value && (kind === 'classification' || linked.value)) updatePoint(locate(event, kind))
}

function finish(event, kind) {
  if (drawing && drawingPointer === event.pointerId) {
    move(event, kind)
    drawing = false
    drawingPointer = null
    completeRegion()
    return
  }
  if (drag?.id !== event.pointerId || drag.kind !== kind) return
  const wasClick = !drag.moved
  drag = null
  if (!wasClick || (kind === 'classification' && tool.value !== 'browse')) return
  const pixel = locate(event, kind)
  if (!pixel) return
  locked.value = !locked.value
  updatePoint(pixel)
}

function cancelDrag() {
  drag = null
  drawing = false
  drawingPointer = null
}

function reset() {
  for (const view of Object.values(layers)) Object.assign(view, { x: 0, y: 0, zoom: 1 })
  locked.value = false
  updatePoint(null)
}

async function toggleFullscreen() {
  try {
    if (document.fullscreenElement === viewer.value) await document.exitFullscreen()
    else await viewer.value.requestFullscreen()
  } catch {
    imageError.value = '当前浏览器无法切换全屏'
  }
}

function fullscreenChanged() {
  fullscreen.value = document.fullscreenElement === viewer.value
  scheduleRender()
}

watch(mode, async () => {
  if (mode.value === 'rgb' && tool.value !== 'browse') changeTool('browse')
  if (!kinds.value.includes(focus.value)) focus.value = kinds.value[0]
  await nextTick()
  scheduleRender()
})
watch(linked, () => {
  linkFrom(focus.value)
  scheduleRender()
})
watch(() => props.highlight, buildClassification)
watch(() => props.region, scheduleRender)

onMounted(() => {
  observer = new ResizeObserver(scheduleRender)
  Object.values(canvas).filter(Boolean).forEach((element) => observer.observe(element))
  document.addEventListener('fullscreenchange', fullscreenChanged)
  document.addEventListener('keydown', cancelRegion)
  buildClassification()
  if (props.meta.rgb) {
    const image = new Image()
    image.onload = () => { overlay = image; scheduleRender() }
    image.onerror = () => { imageError.value = 'RGB 叠加图加载失败'; scheduleRender() }
    image.src = api.fileUrl(props.meta.rgb.file_id)
  }
})
onUnmounted(() => {
  observer?.disconnect()
  document.removeEventListener('fullscreenchange', fullscreenChanged)
  document.removeEventListener('keydown', cancelRegion)
  cancelAnimationFrame(frame)
})
</script>

<template>
  <section ref="viewer" class="raster-viewer surface" aria-label="岩心图像浏览">
    <div class="viewer-toolbar">
      <div class="mode-group" aria-label="图像模式">
        <button v-for="[value, label] in [['both','并排'], ['rgb','RGB 叠加'], ['classification','矿物分类']]"
          :key="value" type="button" :disabled="value !== 'classification' && !meta.rgb"
          :class="{ selected: mode === value }" :aria-pressed="mode === value" @click="mode = value">{{ label }}</button>
      </div>
      <div class="highlight-control">
        <span class="toolbar-label">矿物分布控制</span>
        <el-select :model-value="highlight ?? 'all'" size="small" aria-label="高亮矿物"
          @change="value => emit('update:highlight', value === 'all' ? null : value)">
          <el-option label="全部矿物" value="all" />
          <el-option v-for="entry in meta.classes" :key="entry.code" :label="entry.name" :value="entry.code">
            <i class="swatch" :style="{ background: rgb(entry.rgb) }"></i> {{ entry.name }}
          </el-option>
        </el-select>
      </div>
    </div>
    <div class="viewer-toolbar roi-toolbar">
      <div class="mode-group" aria-label="选区工具">
        <button v-for="[value, label] in [['browse','浏览'], ['rectangle','矩形选区'], ['polygon','多边形选区']]"
          :key="value" type="button" :class="{ selected: tool === value }" :aria-pressed="tool === value"
          @click="changeTool(value)">{{ label }}</button>
      </div>
      <div class="tool-group">
        <el-button v-if="tool === 'polygon'" size="small" :disabled="!vertices.length" @click="undoVertex">撤销顶点</el-button>
        <el-button size="small" :disabled="!canComplete" @click="completeRegion">完成选区</el-button>
        <el-button size="small" :disabled="!vertices.length && !region" @click="clearRegion">清除选区</el-button>
      </div>
      <div class="tool-group zoom-group">
        <el-button text :icon="ZoomIn" @click="zoom(1.25)">放大</el-button>
        <el-button text :icon="ZoomOut" @click="zoom(0.8)">缩小</el-button>
        <el-button text :icon="RefreshLeft" @click="reset">复位</el-button>
        <el-button text :icon="FullScreen" @click="toggleFullscreen">{{ fullscreen ? '退出全屏' : '全屏' }}</el-button>
        <el-button text :icon="Link" :disabled="!meta.aligned" :type="linked ? 'primary' : 'default'"
          :title="meta.aligned ? '同步两幅图的浏览与像元位置' : 'RGB 与分类图的像元配准待确认'"
          @click="linked = !linked">联动</el-button>
      </div>
    </div>
    <el-alert v-if="imageError" :title="imageError" type="warning" :closable="false" />
    <div class="raster-grid" :class="{ single: kinds.length === 1 }">
      <figure v-for="kind in kinds" :key="kind" :class="{ focused: focus === kind }">
        <canvas :ref="element => setCanvas(kind, element)" :aria-label="names[kind]" tabindex="0"
          @focus="focus = kind" @pointerdown="start($event, kind)" @pointermove="move($event, kind)"
          @pointerup="finish($event, kind)" @pointercancel="cancelDrag"
          @dblclick.prevent="kind === 'classification' && tool === 'polygon' && completeRegion()"
          @pointerleave="!locked && !drag && updatePoint(null)"
          @wheel.prevent="focus = kind; zoom($event.deltaY < 0 ? 1.15 : 1 / 1.15, kind, position($event, kind))" />
        <figcaption>
          <span>{{ names[kind] }}</span><span>{{ sourceSize(kind).width }} × {{ sourceSize(kind).height }}</span>
        </figcaption>
      </figure>
    </div>
    <div class="viewer-instructions">
      <span v-if="tool === 'browse'">滚轮缩放 · 拖动平移 · 点击像元锁定</span>
      <span v-else>{{ tool === 'rectangle' ? '拖出矩形，松开自动统计' : '依次点击顶点，双击或完成选区结束' }} · Esc 取消 · Shift + 拖动平移</span>
      <span v-if="meta.rgb && !meta.aligned">RGB 与分类图配准待确认</span>
      <span v-if="!meta.rgb">暂无 RGB 叠加图</span>
    </div>
    <div class="legend" aria-label="矿物图例">
      <span>矿物图例</span>
      <button v-for="entry in meta.classes" :key="entry.code" :aria-pressed="highlight === entry.code"
        :class="{ selected: highlight === entry.code }" @click="emit('highlight', entry.code)">
        <i class="swatch" :style="{ background: rgb(entry.rgb) }"></i>{{ entry.name }}
      </button>
    </div>
  </section>
</template>

