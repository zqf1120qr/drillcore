const visualization = '/api/visualization'

async function request(path, { params, signal, binary = false, body } = {}) {
  const search = new URLSearchParams(Object.entries(params ?? {}).filter(([, v]) => v != null && v !== ''))
  let response
  try { response = await fetch(search.size ? path + '?' + search : path, {
    signal,
    ...(body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  }) } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('无法连接服务，请检查网络后重试。')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    if (response.status >= 500) throw new Error('服务暂时不可用，请稍后重试。')
    if (path.startsWith(visualization + '/analyses/')) throw new Error('当前解译图像或统计资源不可用，请尝试其他记录。')
    throw new Error(typeof body?.detail === 'string' ? body.detail : response.status === 422 ? '查询条件无效，请检查输入。' : '所需数据不可用，请重新选择或重试。')
  }
  return binary ? response.arrayBuffer() : response.json()
}

export const api = {
  catalog: (params, signal) => request('/api/analyses', { params, signal }),
  boreholes: (signal) => request('/api/boreholes', { signal }),
  roi: (id, body, signal) => request('/api/analysis/analyses/' + id + '/roi', { body, signal }),
  longitudinal: (id, body, signal) => request('/api/analysis/boreholes/' + id + '/longitudinal', { body, signal }),
  compare: (body, signal) => request('/api/analysis/compare', { body, signal }),
  similar: (body, signal) => request('/api/analysis/similar', { body, signal }),
  summary: (signal) => request(visualization + '/summary', { signal }),
  holes: (params, signal) => request(visualization + '/boreholes', { params, signal }),
  hole: (id, signal) => request('/api/boreholes/' + id, { signal }),
  records: (id, params, signal) => request(visualization + '/boreholes/' + id + '/analyses', { params, signal }),
  minerals: (signal) => request('/api/minerals', { signal }),
  analysis: (id, signal) => request('/api/analyses/' + id, { signal }),
  statistics: (id, signal) => request('/api/analyses/' + id + '/minerals', { signal }),
  files: (id, signal) => request('/api/analyses/' + id + '/files', { signal }),
  raster: (id, signal) => request(visualization + '/analyses/' + id + '/raster', { signal }),
  matrix: (id, signal) => request(visualization + '/analyses/' + id + '/matrix', { signal, binary: true }),
  profile: (id, signal) => request(visualization + '/analyses/' + id + '/profile', { signal }),
  fileUrl: (id) => '/api/files/' + id,
}

// DataView 明确按小端解码多字节类别，保持从左到右、从上到下的原始排列。
export function decodeMatrix(buffer, { dtype, width, height }) {
  const types = { uint8: Uint8Array, uint16: Uint16Array, uint32: Uint32Array }
  const Type = types[dtype]
  const length = width * height
  if (!Type || buffer.byteLength !== length * Type.BYTES_PER_ELEMENT) throw new Error('分类矩阵尺寸不匹配')
  if (dtype === 'uint8') return new Type(buffer)
  const data = new DataView(buffer)
  const values = new Type(length)
  for (let i = 0; i < length; i++) {
    values[i] = dtype === 'uint16' ? data.getUint16(i * 2, true) : data.getUint32(i * 4, true)
  }
  return values
}

