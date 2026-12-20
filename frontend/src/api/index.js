const visualization = '/api/visualization'

async function request(path, { params, signal, binary = false, body } = {}) {
  const search = new URLSearchParams(Object.entries(params ?? {}).filter(([, v]) => v != null && v !== ''))
  const response = await fetch(search.size ? path + '?' + search : path, {
    signal,
    ...(body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : '读取失败（HTTP ' + response.status + '）')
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

