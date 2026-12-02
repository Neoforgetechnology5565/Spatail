import { useEffect, useMemo, useRef, useState } from 'react'
import { WALL_PALETTE } from './PointCloudViewer'
import { DEC, FACTOR, type Unit } from '../../lib/units'

/** Interactive dimensioned 2-D floor plan (SVG). Plan metres are mapped to SVG with Y flipped. */
export default function FloorPlan({ result, unit, highlight, onSelect, height = 520 }: { result: any; unit: Unit; highlight?: string | null; onSelect?: (id: string) => void; height?: number }) {
  const rooms: any[] = result?.rooms ?? []
  const ref = useRef<SVGSVGElement>(null)
  const [view, setView] = useState<{ x: number; y: number; w: number; h: number } | null>(null)
  const drag = useRef<{ x: number; y: number } | null>(null)
  const fit = useMemo(() => {
    if (!rooms.length) return { x: 0, y: 0, w: 10, h: 10 }
    const all = rooms.flatMap(r => r.polygon as number[][])
    const xs = all.map(p => p[0]), ys = all.map(p => p[1])
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 1), m = span * 0.13
    return { x: Math.min(...xs) - m, y: -Math.max(...ys) - m, w: Math.max(...xs) - Math.min(...xs) + 2 * m, h: Math.max(...ys) - Math.min(...ys) + 2 * m }
  }, [rooms])
  useEffect(() => setView(null), [fit])
  const v = view ?? fit
  const span = Math.max(fit.w, fit.h) / 1.26
  const fs = (span * 0.026) * (v.w / fit.w)
  useEffect(() => {
    const el = ref.current; if (!el) return
    const f = (e: WheelEvent) => {
      e.preventDefault()
      const r = el.getBoundingClientRect(), k = e.deltaY > 0 ? 1.15 : 1 / 1.15
      const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height
      setView(c => { const b = c ?? fit; const w = b.w * k, h = b.h * k; return { x: b.x + (b.w - w) * px, y: b.y + (b.h - h) * py, w, h } })
    }
    el.addEventListener('wheel', f, { passive: false }); return () => el.removeEventListener('wheel', f)
  }, [fit])
  const u = (m: number) => (m * FACTOR[unit]).toFixed(DEC[unit])
  const P = (p: number[]): [number, number] => [p[0], -p[1]]
  return (
    <div className="relative rounded-lg border border-line bg-[#0b1118] overflow-hidden" style={{ height }}>
      <svg ref={ref} className="h-full w-full cursor-grab active:cursor-grabbing select-none" viewBox={`${v.x} ${v.y} ${v.w} ${v.h}`} preserveAspectRatio="xMidYMid meet"
        onMouseDown={e => { drag.current = { x: e.clientX, y: e.clientY } }} onMouseUp={() => (drag.current = null)} onMouseLeave={() => (drag.current = null)}
        onMouseMove={e => { if (!drag.current || !ref.current) return; const r = ref.current.getBoundingClientRect(); const dx = (e.clientX - drag.current.x) / r.width * v.w, dy = (e.clientY - drag.current.y) / r.height * v.h; drag.current = { x: e.clientX, y: e.clientY }; setView({ ...v, x: v.x - dx, y: v.y - dy }) }}>
        <defs><pattern id="fpgrid" width={span / 10} height={span / 10} patternUnits="userSpaceOnUse"><path d={`M ${span / 10} 0 L 0 0 0 ${span / 10}`} fill="none" stroke="#17202e" strokeWidth={span * 0.0012} /></pattern></defs>
        <rect x={v.x - span * 20} y={v.y - span * 20} width={v.w + span * 40} height={v.h + span * 40} fill="url(#fpgrid)" />
        {rooms.map(room => {
          const poly: number[][] = room.polygon
          const [cx, cy] = room.label_point ?? [poly.reduce((s, p) => s + p[0], 0) / poly.length, poly.reduce((s, p) => s + p[1], 0) / poly.length]
          return (
            <g key={room.id}>
              <polygon points={poly.map(p => P(p).join(',')).join(' ')} fill="rgba(47,124,246,0.10)" stroke="#e7edf6" strokeWidth={span * 0.006} strokeLinejoin="miter" />
              {room.walls.map((w: any) => {
                const a = P(w.start), b = P(w.end), id = String(w.global_id ?? w.id), hi = highlight === id
                const dx = w.end[0] - w.start[0], dy = w.end[1] - w.start[1], L = Math.hypot(dx, dy) || 1
                const nx = dy / L, ny = -dx / L, off = span * 0.07  // outward (right of CCW edge)
                const a2: [number, number] = [a[0] + nx * off, a[1] - ny * off], b2: [number, number] = [b[0] + nx * off, b[1] - ny * off]
                const mid: [number, number] = [(a2[0] + b2[0]) / 2, (a2[1] + b2[1]) / 2]
                let ang = Math.atan2(b2[1] - a2[1], b2[0] - a2[0]) * 180 / Math.PI; if (ang > 90) ang -= 180; if (ang < -90) ang += 180
                const col = WALL_PALETTE[((w.global_id ?? w.id) - 1) % WALL_PALETTE.length]
                return (
                  <g key={w.id} onClick={() => onSelect?.(id)} className="cursor-pointer">
                    <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={col} strokeWidth={span * (hi ? 0.014 : 0.008)} strokeLinecap="round" opacity={hi ? 1 : 0.9} />
                    {(w.inferred_ranges ?? []).map((r: number[], k: number) => <line key={k} x1={a[0] + (b[0] - a[0]) * r[0] / L} y1={a[1] + (b[1] - a[1]) * r[0] / L} x2={a[0] + (b[0] - a[0]) * r[1] / L} y2={a[1] + (b[1] - a[1]) * r[1] / L} stroke="#fbbf24" strokeWidth={span * 0.011} strokeDasharray={`${span * 0.02} ${span * 0.014}`} />)}
                    <line x1={a[0]} y1={a[1]} x2={a2[0] + nx * span * 0.012} y2={a2[1] - ny * span * 0.012} stroke="#64748b" strokeWidth={span * 0.0014} />
                    <line x1={b[0]} y1={b[1]} x2={b2[0] + nx * span * 0.012} y2={b2[1] - ny * span * 0.012} stroke="#64748b" strokeWidth={span * 0.0014} />
                    <line x1={a2[0]} y1={a2[1]} x2={b2[0]} y2={b2[1]} stroke={hi ? '#67e8f9' : '#22d3ee'} strokeWidth={span * 0.0026} />
                    <circle cx={a2[0]} cy={a2[1]} r={span * 0.0055} fill="#22d3ee" /><circle cx={b2[0]} cy={b2[1]} r={span * 0.0055} fill="#22d3ee" />
                    <text x={mid[0]} y={mid[1] - fs * 0.35} fontSize={fs} fill={hi ? '#fff' : '#a5f3fc'} textAnchor="middle" transform={`rotate(${ang} ${mid[0]} ${mid[1]})`} fontFamily="ui-monospace,monospace" style={{ paintOrder: 'stroke' }} stroke="#0b1118" strokeWidth={fs * 0.25}>{u(w.length)} {unit}</text>
                    {!w.detected_plane && <text x={(a[0] + b[0]) / 2} y={(a[1] + b[1]) / 2} fontSize={fs * 0.7} fill="#fbbf24" textAnchor="middle" dy={-fs * 0.4}>inferred</text>}
                  </g>)
              })}
              {room.corners.map((c: any) => <g key={c.id}><circle cx={c.x} cy={-c.y} r={span * 0.0085} fill={c.inferred ? '#fbbf24' : '#ef4444'} stroke="#0b1118" strokeWidth={span * 0.002} /><text x={c.x + span * 0.012} y={-c.y - span * 0.012} fontSize={fs * 0.85} fill="#fca5a5" fontFamily="ui-monospace,monospace">C{c.id}</text></g>)}
              {(room.interior_walls ?? []).map((w: any) => <g key={'i' + w.id}><line x1={w.start[0]} y1={-w.start[1]} x2={w.end[0]} y2={-w.end[1]} stroke="#60a5fa" strokeWidth={span * 0.008} /><text x={(w.start[0] + w.end[0]) / 2} y={-(w.start[1] + w.end[1]) / 2 - fs * 0.5} fontSize={fs * 0.8} fill="#93c5fd" textAnchor="middle">INT{w.id} · {(w.length * FACTOR[unit]).toFixed(DEC[unit])} {unit}</text></g>)}
              {(room.junction_corners ?? []).map((j: any) => <rect key={'j' + j.id} x={j.x - span * 0.007} y={-j.y - span * 0.007} width={span * 0.014} height={span * 0.014} fill="#a78bfa" />)}
              <text x={cx} y={-cy} fontSize={fs * 1.35} fill="#e7edf6" textAnchor="middle" fontWeight={600}>Room {room.id}</text>
              <text x={cx} y={-cy + fs * 1.5} fontSize={fs} fill="#8794a8" textAnchor="middle">{(room.area * FACTOR[unit] ** 2).toFixed(unit === 'm' ? 2 : 0)} {unit}²</text>
            </g>)
        })}
      </svg>
      <div className="absolute right-2 top-2 flex gap-1"><button className="btn !py-0.5 !px-2 text-[11px]" onClick={() => setView(null)}>Fit</button></div>
      <div className="pointer-events-none absolute left-2 bottom-2 text-[10.5px] text-faint">Wheel: zoom · Drag: pan · Click a wall to highlight · <span style={{ color: '#fbbf24' }}>dashed = inferred (not observed)</span> · blue = interior wall</div>
    </div>
  )
}
