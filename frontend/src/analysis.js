import { interval, percent } from './format'

export const unclassified = 'unclassified'
const palette = ['#2066ba', '#59957b', '#cc8a42', '#805cb0', '#3a9aa4', '#bb6576', '#6b7ba4', '#a88643', '#547b4a']
export const mineralColor = (id) => id === unclassified ? '#a8b3c1' : palette[(Number(id) - 1) % palette.length]
export const recordLabel = (record) => record.borehole_name + ' · ' + record.box_code + ' 箱 · ' + interval(record.depth_from, record.depth_to)
export const shortLabel = (record) => record.box_code + ' 箱 · ' + interval(record.depth_from, record.depth_to)
export const shortChartLabel = (record, index, showHole = true) =>
  '#' + (index + 1) + ' ' + (showHole ? record.borehole_name + ' · ' : '') + record.box_code + '箱'
export const detailLink = (record, back) => ({
  name: 'detail', params: { id: record.borehole_id }, query: { analysis: record.analysis_id, back },
})
export const unclassifiedPct = (record) => record.unclassified_pct
  ?? (record.core_pixels ? record.unclassified_pixels * 100 / record.core_pixels : null)
export const signedDelta = (value) => value == null ? '—' : (value > 0 ? '+' : '') + Number(value).toFixed(2)
export const percentageChange = (value) => value == null ? '—' : signedDelta(value) + ' 个百分点'

export function depthBody(filters) {
  const result = {}
  for (const key of ['depth_from', 'depth_to']) {
    if (filters[key] !== '' && filters[key] != null) {
      const value = Number(filters[key])
      if (!Number.isFinite(value)) throw new Error('请输入有效深度')
      result[key] = value
    }
  }
  if (result.depth_from != null && result.depth_to != null && result.depth_from >= result.depth_to) {
    throw new Error('起始深度须小于终止深度')
  }
  return result
}

export function readAnalysisState(key, fallback) {
  try { return JSON.parse(sessionStorage.getItem('drillcore.analysis.' + key)) ?? fallback }
  catch { return fallback }
}
export function saveAnalysisState(key, value) {
  sessionStorage.setItem('drillcore.analysis.' + key, JSON.stringify(value))
}

export function chartOptions(categories, series, stacked = false, horizontal = false, options = {}) {
  const category = { type: 'category', data: categories, axisLabel: { interval: 0, rotate: !horizontal && categories.length > 5 ? 24 : 0 } }
  const scale = { type: 'value', max: stacked ? 100 : undefined, axisLabel: { formatter: '{value}%' },
    splitLine: { lineStyle: { color: '#dce7f1' } } }
  return {
    animation: false,
    tooltip: options.tooltipFormatter
      ? { trigger: 'axis', confine: true, formatter: options.tooltipFormatter }
      : { trigger: 'axis', confine: true, valueFormatter: percent },
    legend: { type: 'scroll', top: 3, left: 8, right: 8 },
    grid: { left: horizontal ? 16 : 44, right: 18, bottom: horizontal ? 28 : 54, top: 44, containLabel: true },
    xAxis: horizontal ? scale : category,
    yAxis: horizontal ? { ...category, inverse: true } : scale,
    series: series.map((entry) => ({ type: 'bar', barMaxWidth: 34, ...entry, stack: stacked ? 'composition' : undefined })),
  }
}

