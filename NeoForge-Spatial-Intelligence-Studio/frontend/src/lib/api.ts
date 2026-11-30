// Thin client for the local NeoForge processing engine.
let API_KEY = (() => { try { return localStorage.getItem('nf_api_key') || '' } catch { return '' } })()
export const setApiKey = (k: string) => { API_KEY = k; try { localStorage.setItem('nf_api_key', k) } catch { /* ignore */ } }
export const getApiKey = () => API_KEY

/** Build a URL (adds ?key= for <img>/<a> requests that cannot send headers). */
export function url(path: string): string {
  if (!API_KEY) return path
  return path + (path.includes('?') ? '&' : '?') + 'key=' + encodeURIComponent(API_KEY)
}

export class ApiError extends Error { status: number; constructor(m: string, s: number) { super(m); this.status = s } }

async function req<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as any) }
  if (API_KEY) headers['X-API-Key'] = API_KEY
  let body = opts.body
  if (opts.json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(opts.json) }
  let res: Response
  try { res = await fetch(path, { ...opts, headers, body }) }
  catch { throw new ApiError('Cannot reach the local processing engine. Is NeoForge still running?', 0) }
  if (!res.ok) {
    let msg = res.statusText
    try { const j = await res.json(); msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j) } catch { /* ignore */ }
    throw new ApiError(msg, res.status)
  }
  const ct = res.headers.get('content-type') || ''
  return (ct.includes('json') ? res.json() : res.text()) as Promise<T>
}

export const api = {
  get: <T = any>(p: string) => req<T>(p),
  post: <T = any>(p: string, json?: unknown) => req<T>(p, { method: 'POST', json: json ?? {} }),
  put: <T = any>(p: string, json?: unknown) => req<T>(p, { method: 'PUT', json }),
  patch: <T = any>(p: string, json?: unknown) => req<T>(p, { method: 'PATCH', json }),
  del: <T = any>(p: string) => req<T>(p, { method: 'DELETE' }),
  upload(file: File, fields: Record<string, string>) {
    const fd = new FormData()
    fd.append('file', file)
    Object.entries(fields).forEach(([k, v]) => fd.append(k, v))
    return req<any>('/api/datasets', { method: 'POST', body: fd })
  },
}

export const b64ToF32 = (s: string) => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return new Float32Array(u.buffer) }
export const b64ToU8 = (s: string) => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u }

export interface CloudData { positions: Float32Array; colors?: Uint8Array; labels?: Uint8Array; count: number; center?: number[] }
export async function fetchCloud(path: string): Promise<CloudData> {
  const j = await api.get(path)
  return { count: j.count, center: j.center, positions: b64ToF32(j.positions), colors: j.colors ? b64ToU8(j.colors) : undefined, labels: j.labels ? b64ToU8(j.labels) : undefined }
}

export async function downloadExport(id: string, name: string) {
  const a = document.createElement('a')
  a.href = url(`/api/exports/${id}/download`); a.download = name
  document.body.appendChild(a); a.click(); a.remove()
}
