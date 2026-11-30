import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Download, FlaskConical, Save, Trash2, ClipboardCheck } from 'lucide-react'
import { api, downloadExport } from '../../lib/api'
import { ensureProject, useApp } from '../../lib/app'
import { Btn, Callout, Select } from '../ui'

export const FORMAT_INFO: Record<string, { label: string; hint: string }> = {
  dxf: { label: 'DXF', hint: 'Layered CAD floor plan with dimensions' }, svg: { label: 'SVG', hint: 'Vector floor plan' }, png: { label: 'PNG', hint: 'Image' },
  pdf: { label: 'PDF', hint: 'Technical assessment report' }, assessment: { label: 'Assessment', hint: 'Reliability + conclusions JSON' },
  csv: { label: 'CSV', hint: 'Coordinates table' }, json: { label: 'JSON', hint: 'Structured geometry + reliability (schema 2.0)' }, ply: { label: 'PLY', hint: 'Segmented point cloud' }, report: { label: 'Report', hint: 'Printable HTML report' },
}
export const MODULE_FORMATS: Record<string, string[]> = { room: ['dxf', 'json', 'pdf', 'assessment', 'svg', 'png', 'csv', 'ply', 'report'], joints: ['csv', 'json', 'png', 'report'], screws: ['csv', 'json', 'png', 'report'] }

export function ExportBar({ jobId, module, compact }: { jobId: string; module: string; compact?: boolean }) {
  const { unit, toast } = useApp()
  const [u, setU] = useState<string>(unit)
  const [busy, setBusy] = useState('')
  useEffect(() => setU(unit), [unit])
  const go = async (fmt: string) => {
    setBusy(fmt)
    try { const r = await api.post(`/api/jobs/${jobId}/export`, { format: fmt, unit: u }); await downloadExport(r.id, r.name); toast(`Exported ${r.name}`, 'ok') }
    catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2"><span className="label">Export results</span>
        {module === 'room' && <div className="flex items-center gap-1.5 text-mute text-[11px]">Units<Select className="!w-[72px] !py-0.5" value={u} onChange={setU} options={[{ v: 'm', l: 'm' }, { v: 'cm', l: 'cm' }, { v: 'mm', l: 'mm' }]} /></div>}
        {module !== 'room' && <div className="flex items-center gap-1.5 text-mute text-[11px]">Units<Select className="!w-[72px] !py-0.5" value={u} onChange={setU} options={[{ v: 'm', l: 'm' }, { v: 'cm', l: 'cm' }, { v: 'mm', l: 'mm' }]} /></div>}</div>
      <div className={compact ? 'flex flex-wrap gap-1.5' : 'grid grid-cols-2 gap-1.5'}>
        {MODULE_FORMATS[module].map(f => <Btn key={f} busy={busy === f} title={FORMAT_INFO[f].hint} onClick={() => go(f)} icon={<Download size={13} />} className="!justify-start">{FORMAT_INFO[f].label}<span className="ml-auto text-[10px] text-faint hidden xl:inline">{FORMAT_INFO[f].hint.split(' ')[0]}</span></Btn>)}
      </div>
    </div>
  )
}

export function ValidateLink({ jobId }: { jobId: string }) {
  const nav = useNavigate()
  return <Btn icon={<ClipboardCheck size={14} />} onClick={() => nav(`/validation?job=${jobId}`)} className="w-full">Validate against reference measurements</Btn>
}

export function SamplePicker({ module, onLoaded }: { module: string; onLoaded: (r: any) => void }) {
  const app = useApp()
  const [samples, setSamples] = useState<any[]>([])
  const [sel, setSel] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.get('/api/samples').then((s: any[]) => { const f = s.filter(x => x.module === module); setSamples(f); setSel(f[0]?.name ?? '') }).catch(() => undefined) }, [module])
  if (!samples.length) return null
  const cur = samples.find(s => s.name === sel)
  return (
    <div className="rounded-md border border-dashed border-cyan-400/30 bg-cyan-400/5 p-2.5 space-y-2">
      <div className="flex items-center gap-1.5 text-cyan-300 font-medium"><FlaskConical size={14} />Try a bundled sample</div>
      <Select value={sel} onChange={setSel} options={samples.map(s => ({ v: s.name, l: s.title }))} />
      {cur && <p className="text-[11px] text-mute leading-4">{cur.description}</p>}
      <Btn busy={busy} className="w-full" onClick={async () => {
        setBusy(true)
        try { const pid = await ensureProject(app, module); const r = await api.post(`/api/samples/${sel}/load`, { project_id: pid }); await app.refreshProjects(); onLoaded(r); app.toast(`Loaded sample “${cur?.title}”`, 'ok') }
        catch (e: any) { app.toast(e.message, 'err') } finally { setBusy(false) }
      }}>Load sample dataset</Btn>
    </div>
  )
}

/** Save / load named processing configurations inside the active project. */
export function ConfigManager({ module, params, onLoad }: { module: string; params: any; onLoad: (p: any) => void }) {
  const app = useApp()
  const saved: any[] = (app.project?.config?.saved_configs ?? []).filter((c: any) => c.module === module)
  const [sel, setSel] = useState('')
  if (!app.project) return <p className="text-[11px] text-faint">Select a project in the top bar to save named configurations.</p>
  const persist = async (list: any[]) => { await api.patch(`/api/projects/${app.project.id}`, { config: { saved_configs: [...(app.project.config.saved_configs ?? []).filter((c: any) => c.module !== module), ...list] } }); await app.refreshProjects() }
  return (
    <div className="flex items-center gap-1.5">
      <Select className="flex-1 !py-1" value={sel} onChange={v => { setSel(v); const c = saved.find(s => s.name === v); if (c) { onLoad(c.params); app.toast(`Loaded configuration “${v}”`, 'info') } }}
        options={[{ v: '', l: saved.length ? 'Saved configurations…' : 'No saved configurations' }, ...saved.map(s => ({ v: s.name, l: s.name }))]} />
      <Btn title="Save current parameters" icon={<Save size={13} />} onClick={async () => {
        const name = window.prompt('Configuration name')?.trim(); if (!name) return
        await persist([...saved.filter(s => s.name !== name), { name, module, params }]); setSel(name); app.toast('Configuration saved to project', 'ok') }} />
      {sel && <Btn variant="danger" title="Delete" icon={<Trash2 size={13} />} onClick={async () => { await persist(saved.filter(s => s.name !== sel)); setSel('') }} />}
    </div>
  )
}

export function Warnings({ items }: { items?: string[] }) {
  if (!items?.length) return null
  return <div className="space-y-1.5">{items.map((w, i) => <Callout key={i} kind="warn">{w}</Callout>)}</div>
}

/** Load a past job when the URL contains ?job=<id>. */
export function useJobParam(module: string, onJob: (job: any) => void) {
  const [sp, setSp] = useSearchParams()
  const jid = sp.get('job')
  const { toast } = useApp()
  useEffect(() => {
    if (!jid) return
    api.get(`/api/jobs/${jid}`).then(j => { if (j.module === module) onJob(j); else toast('That job belongs to a different module', 'err') }).catch(e => toast(e.message, 'err'))
    // eslint-disable-next-line
  }, [jid])
  return { jobParam: jid, clear: () => setSp({}) }
}

/** Camera profile selector (generic / Orbbec Gemini 335L), alignment mode and calibration JSON import. */
export function CameraProfile({ calib, setCalib }: { calib: any; setCalib: (c: any) => void }) {
  const [info, setInfo] = useState<any>(null)
  useEffect(() => { api.get('/api/camera/profiles').then(setInfo).catch(() => undefined) }, [])
  const prof = info?.profiles?.[calib.profile ?? 'generic']
  const tpl = JSON.stringify({ color: { fx: 0, fy: 0, cx: 0, cy: 0, width: 1280, height: 800 }, depth: { fx: 0, fy: 0, cx: 0, cy: 0, width: 1280, height: 800 }, extrinsics_depth_to_color: { R: [1, 0, 0, 0, 1, 0, 0, 0, 1], t_m: [0, 0, 0] }, depth_unit_m: 0.001 }, null, 2)
  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-[1fr,142px] items-center gap-2"><label className="text-mute">Camera profile</label>
        <Select value={calib.profile ?? 'generic'} onChange={v => setCalib({ ...calib, profile: v, ...(v === 'orbbec_gemini_335l' ? { depth_aligned: false } : {}) })}
          options={[{ v: 'generic', l: 'Generic RGB-D' }, { v: 'orbbec_gemini_335l', l: 'Orbbec Gemini 335L' }]} /></div>
      {prof && calib.profile === 'orbbec_gemini_335l' && <Callout kind="warn" title="Orbbec Gemini 335L">{prof.notes}<div className="mt-1 text-[11px] text-faint">Required: {prof.requires.join(' · ')}.</div><div className="mt-1 text-[11px] text-faint">{info.sdk_note}</div></Callout>}
      <div>
        <div className="mb-1 flex items-center justify-between"><span className="label">Calibration JSON (optional)</span>
          <span className="flex gap-1"><button className="text-[11px] text-brand-300 hover:underline" onClick={() => setCalib({ ...calib, calibration_json: tpl })}>template</button>
            <label className="cursor-pointer text-[11px] text-brand-300 hover:underline">import<input type="file" accept=".json" hidden onChange={async e => { const f = e.target.files?.[0]; if (f) setCalib({ ...calib, calibration_json: await f.text() }) }} /></label></span></div>
        <textarea className="input font-mono text-[11px]" rows={calib.calibration_json ? 6 : 2} placeholder='{"color":{...},"depth":{...},"extrinsics_depth_to_color":{...}}' value={calib.calibration_json ?? ''} onChange={e => setCalib({ ...calib, calibration_json: e.target.value })} />
        <p className="mt-1 text-[11px] text-faint">Overrides fx/fy/cx/cy and enables software depth→colour registration. Orbbec-style exports (rgbIntrinsic / depthIntrinsic / transform) are accepted; translation is read as millimetres.</p>
      </div>
    </div>)
}

/** Pixel-footprint feasibility for the buyer's working range. */
export function FeasibilityPanel({ fx }: { fx: number }) {
  const [screw, setScrew] = useState(9)
  const [rows, setRows] = useState<any[]>([])
  useEffect(() => { if (fx > 0) api.get(`/api/camera/feasibility?fx=${fx}&distances=0.7,1.5,2.743,3.0,3.658&screw_mm=${screw}`).then(r => setRows(r.rows)).catch(() => undefined) }, [fx, screw])
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-[1fr,110px] items-center gap-2"><label className="text-mute">Screw head diameter (mm)</label><input className="input font-mono" type="number" value={screw} min={3} max={30} onChange={e => setScrew(+e.target.value || 9)} /></div>
      <table className="w-full text-[11.5px]"><thead><tr className="text-mute"><th className="text-left font-medium py-1">Distance</th><th className="text-right font-medium">mm/px</th><th className="text-right font-medium">Head (px)</th><th className="text-right font-medium">Joint 4 mm</th></tr></thead>
        <tbody>{rows.map((r: any) => <tr key={r.distance_m} className="border-t border-line-soft"><td className="py-1 font-mono">{r.distance_m.toFixed(2)} m{r.distance_m >= 2.7 && r.distance_m <= 3.7 ? ' ★' : ''}</td><td className="text-right font-mono">{r.mm_per_pixel.toFixed(2)}</td>
          <td className={`text-right font-mono ${r.features.screw_head.plausible ? 'text-ok' : 'text-bad'}`}>{r.features.screw_head.pixels.toFixed(1)}</td><td className={`text-right font-mono ${r.features.joint_width.plausible ? 'text-ok' : 'text-warn'}`}>{r.features.joint_width.pixels.toFixed(1)} px</td></tr>)}</tbody></table>
      <p className="text-[11px] text-faint">★ = buyer working range 9–12 ft. Red: fewer than 6 px across a screw head — not reliably detectable at this focal length ({fx.toFixed(0)} px). Geometric estimate only; blur, noise and contrast reduce it further.</p>
    </div>)
}

/** Zoomed crop of the RGB image around a pixel (individual detection inspection). */
export function CropView({ src, w, h, cx, cy, zoom = 5, size = 168, ring }: { src: string; w: number; h: number; cx: number; cy: number; zoom?: number; size?: number; ring?: number }) {
  return (
    <div className="relative overflow-hidden rounded-md border border-line bg-black" style={{ width: size, height: size }}>
      <div style={{ position: 'absolute', width: w * zoom, height: h * zoom, left: size / 2 - cx * zoom, top: size / 2 - cy * zoom, backgroundImage: `url(${src})`, backgroundSize: '100% 100%', imageRendering: 'pixelated' }} />
      {ring != null && <div className="absolute rounded-full border border-cyan-300" style={{ width: ring * 2 * zoom, height: ring * 2 * zoom, left: size / 2 - ring * zoom, top: size / 2 - ring * zoom }} />}
      <div className="absolute left-1/2 top-0 h-full w-px bg-cyan-300/30" /><div className="absolute top-1/2 left-0 h-px w-full bg-cyan-300/30" />
    </div>)
}
