export const number = (value) => value == null ? '—' : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 })
export function percent(value) {
  return value == null ? '—' : Number(value).toFixed(2) + '%'
}
export const interval = (start, end) => number(start) + '–' + number(end) + ' m'
export function formatBytes(value) {
  if (value == null || !Number.isFinite(Number(value))) return '—'
  const n = Number(value)
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(2)} MB`
  return `${(n / 1024 ** 3).toFixed(2)} GB`
}
export const rgb = (color) => color ? 'rgb(' + color.join(', ') + ')' : 'transparent'

const recordKeys = ['box_code', 'depth_from', 'depth_to', 'mineral_id', 'min_area_pct']
const allKeys = ['keyword', 'source_scope', ...recordKeys]

export function filtersFrom(query, all = false) {
  const keys = all ? allKeys : recordKeys
  return Object.fromEntries(keys
    .filter((key) => typeof query[key] === 'string' && query[key] !== '')
    .map((key) => [key, query[key]]))
}

export function checkFilters(filters) {
  const { depth_from: start, depth_to: end, mineral_id: mineral, min_area_pct: area } = filters
  if ([start, end].some((value) => value && !Number.isFinite(Number(value)))) return '请输入有效的扫描深度'
  if (start && end && Number(start) >= Number(end)) return '起始深度须小于终止深度'
  if (area && (!Number.isFinite(Number(area)) || Number(area) < 0 || Number(area) > 100)) return '面积占比须介于 0 到 100'
  if (area && !mineral) return '请先选择目标矿物'
  return ''
}

export const filterLabels = {
  keyword: '钻孔名称或编号', source_scope: '数据来源', box_code: '岩心箱号',
  depth_from: '起始深度', depth_to: '终止深度', mineral_id: '目标矿物', min_area_pct: '最低面积占比',
}

