<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { init, use } from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendScrollComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([BarChart, GridComponent, TooltipComponent, LegendScrollComponent, CanvasRenderer])
const props = defineProps({ option: Object, label: String })
const emit = defineEmits(['select'])
const host = ref(null)
let chart, observer
onMounted(() => {
  chart = init(host.value)
  chart.on('click', (event) => { if (event.data?.code != null) emit('select', event.data.code) })
  chart.setOption(props.option)
  observer = new ResizeObserver(() => chart.resize())
  observer.observe(host.value)
})
watch(() => props.option, (value) => chart?.setOption(value, true))
onUnmounted(() => { observer?.disconnect(); chart?.dispose() })
</script>

<template><div ref="host" class="bar-chart" role="img" :aria-label="label"></div></template>

