export type Unit = 'm' | 'cm' | 'mm'
export const FACTOR: Record<Unit, number> = { m: 1, cm: 100, mm: 1000 }
export const DEC: Record<Unit, number> = { m: 3, cm: 1, mm: 0 }

export function len(m: number | null | undefined, u: Unit, withUnit = true): string {
  if (m === null || m === undefined || Number.isNaN(m)) return '—'
  const v = (m * FACTOR[u]).toFixed(DEC[u])
  return withUnit ? `${v} ${u}` : v
}
export function area(m2: number | null | undefined, u: Unit): string {
  if (m2 === null || m2 === undefined) return '—'
  return `${(m2 * FACTOR[u] ** 2).toFixed(u === 'm' ? 2 : 0)} ${u}²`
}
export const fmt = (v: number | null | undefined, d = 3) => (v === null || v === undefined || Number.isNaN(v) ? '—' : v.toFixed(d))
export const pct = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(d)}%`)
export const ago = (t: number) => {
  const s = Math.max(0, Date.now() / 1000 - t)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return new Date(t * 1000).toLocaleDateString()
}
export const bytes = (n: number) => (n > 1e9 ? `${(n / 1e9).toFixed(2)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`)
