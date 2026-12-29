const BASE = '/api/ndcp'

async function request(path, { params, signal } = {}) {
  const search = new URLSearchParams(Object.entries(params ?? {}).filter(([, v]) => v != null && v !== ''))
  let response
  try {
    response = await fetch(search.size ? `${BASE}${path}?${search}` : `${BASE}${path}`, { signal })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('无法连接服务，请检查网络后重试。')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    if (response.status >= 500) throw new Error('服务暂时不可用，请稍后重试。')
    throw new Error(typeof body?.detail === 'string' ? body.detail : response.status === 422 ? '查询条件无效，请检查输入。' : '所需数据不可用。')
  }
  return response.json()
}

export const api = {
  summary: (signal) => request('/summary', { signal }),
  charts: (signal) => request('/charts', { signal }),
  catalog: (params, signal) => request('/catalog', { params, signal }),
  core: (params, signal) => request('/core', { params, signal }),
  record: (id, signal) => request('/catalog/' + encodeURIComponent(id), { signal }),
  admin: (params, signal) => request('/admin', { params, signal }),
  logs: (params, signal) => request('/logs', { params, signal }),
  raw: (name, signal) => request('/raw/' + name, { signal }),
}
