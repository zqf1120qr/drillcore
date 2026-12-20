import { interval, percent } from './format'

export const unclassified = 'unclassified'
const palette = ['#2066ba', '#59957b', '#cc8a42', '#805cb0', '#3a9aa4', '#bb6576', '#6b7ba4', '#a88643', '#547b4a']
export const mineralColor = (id) => id === unclassified ? '#a8b3c1' : palette[(Number(id) - 1) % palette.length]
export const recordLabel = (record) => record.borehole_name + ' · ' + record.box_code + ' 箱 · ' + interval(record.depth_from, record.depth_to)
export const shortLabel = (record) => record.box_code + ' 箱 · ' + interval(record.depth_from, record.depth_to)
export const detailLink = (record, back) => ({
  name: 'detail', params: { id: record.borehole_id }, query: { analysis: record.analysis_id, back },
})
export const unclassifiedPct = (record) => record.unclassified_pct
  ?? (record.core_pixels ? record.unclassified_pixels * 100 / record.core_pixels : null)
export const percentageChange = (value) => value == null ? '—' : (value > 0 ? '+' : '') + Number(value.toFixed(4)) + ' 个百分点'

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

export function chartOptions(categories, series, stacked = false) {
  return {
    animation: false, tooltip: { trigger: 'axis', valueFormatter: percent },
    legend: { type: 'scroll', top: 3, left: 8, right: 8 },
    grid: { left: 53, right: 15, bottom: 65, top: 48 },
    xAxis: { type: 'category', data: categories, axisLabel: { interval: 0, rotate: categories.length > 5 ? 26 : 0 } },
    yAxis: { type: 'value', max: stacked ? 100 : undefined, axisLabel: { formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#dce7f1' } } },
    series: series.map((entry) => ({ type: 'bar', barMaxWidth: 34, ...entry, stack: stacked ? 'composition' : undefined })),
  }
}

