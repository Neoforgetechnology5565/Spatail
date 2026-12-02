import { useEffect, useMemo, useRef, useState } from 'react'
import { Maximize2, ZoomIn, ZoomOut } from 'lucide-react'
import { Tabs, Toggle } from '../ui'

export interface StageImage { id: string; label: string; src: string }
/** Zoomable image viewer with switchable layers (original / depth / processed / annotated) and a live SVG overlay. */
export default function ImageStage({ images, size, overlay, height = 520, emptyText }: { images: StageImage[]; size?: { w: number; h: number }; overlay?: (s: { scale: number; unit: number }) => React.ReactNode; height?: number; emptyText?: string }) {
  const [tab, setTab] = useState(images[0]?.id)
  const [live, setLive] = useState(true)
  const [t, setT] = useState({ k: 1, x: 0, y: 0 })
  const box = useRef<HTMLDivElement>(null), drag = useRef<{ x: number; y: number } | null>(null)
  useEffect(() => { if (!images.find(i => i.id === tab)) setTab(images[0]?.id) }, [images, tab])
  useEffect(() => {
    const el = box.current; if (!el) return
    const f = (e: WheelEvent) => { e.preventDefault(); const r = el.getBoundingClientRect(), k = e.deltaY > 0 ? 1 / 1.15 : 1.15
      setT(c => { const nk = Math.min(40, Math.max(0.5, c.k * k)), px = e.clientX - r.left - r.width / 2, py = e.clientY - r.top - r.height / 2
        return { k: nk, x: px - (px - c.x) * (nk / c.k), y: py - (py - c.y) * (nk / c.k) } }) }
    el.addEventListener('wheel', f, { passive: false }); return () => el.removeEventListener('wheel', f)
  }, [])
  const cur = images.find(i => i.id === tab)
  const aspect = size ? size.w / size.h : 4 / 3
  const unit = useMemo(() => (size ? Math.max(size.w, size.h) / 800 : 1), [size])
  if (!images.length) return <div className="grid place-items-center rounded-lg border border-line bg-[#070a0f] text-mute" style={{ height }}>{emptyText ?? 'Upload an RGB image to begin'}</div>
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Tabs tabs={images.map(i => ({ id: i.id, label: i.label }))} value={tab ?? ''} onChange={setTab} size="sm" />
        <div className="flex items-center gap-3 text-mute">
          {overlay && <label className="flex items-center gap-2 text-[11.5px]">Live markers<Toggle checked={live} onChange={setLive} /></label>}
          <div className="flex items-center gap-1"><button className="btn !p-1" onClick={() => setT(c => ({ ...c, k: Math.min(40, c.k * 1.3) }))} aria-label="Zoom in"><ZoomIn size={14} /></button><button className="btn !p-1" onClick={() => setT(c => ({ ...c, k: Math.max(0.5, c.k / 1.3) }))} aria-label="Zoom out"><ZoomOut size={14} /></button>
            <button className="btn !p-1" onClick={() => setT({ k: 1, x: 0, y: 0 })} aria-label="Fit"><Maximize2 size={14} /></button><span className="w-10 text-right font-mono text-[11px]">{Math.round(t.k * 100)}%</span></div>
        </div>
      </div>
      <div ref={box} className="relative overflow-hidden rounded-lg border border-line bg-[#070a0f] cursor-grab active:cursor-grabbing select-none" style={{ height }}
        onMouseDown={e => (drag.current = { x: e.clientX, y: e.clientY })} onMouseUp={() => (drag.current = null)} onMouseLeave={() => (drag.current = null)}
        onMouseMove={e => { if (!drag.current) return; const dx = e.clientX - drag.current.x, dy = e.clientY - drag.current.y; drag.current = { x: e.clientX, y: e.clientY }; setT(c => ({ ...c, x: c.x + dx, y: c.y + dy })) }}>
        <div className="absolute inset-0 flex items-center justify-center">
          <div style={{ transform: `translate(${t.x}px,${t.y}px) scale(${t.k})`, transformOrigin: 'center', aspectRatio: String(aspect), maxWidth: '100%', maxHeight: '100%', width: aspect >= 1 ? '100%' : 'auto', height: aspect < 1 ? '100%' : 'auto' }} className="relative">
            {cur && <img src={cur.src} alt={cur.label} draggable={false} className="absolute inset-0 h-full w-full object-fill" />}
            {overlay && live && size && <svg className="absolute inset-0 h-full w-full" viewBox={`0 0 ${size.w} ${size.h}`} preserveAspectRatio="none">{overlay({ scale: t.k, unit: unit / t.k })}</svg>}
          </div>
        </div>
        <div className="pointer-events-none absolute left-2 bottom-2 text-[10.5px] text-faint">Wheel: zoom · Drag: pan{size ? ` · ${size.w}×${size.h}px` : ''}</div>
      </div>
    </div>
  )
}
