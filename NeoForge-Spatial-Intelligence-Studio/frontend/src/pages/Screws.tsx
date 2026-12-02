import { useState } from 'react'
import { Brain, Check, CircleDot, X } from 'lucide-react'
import { Badge, Btn, Callout, Card, ConfidenceBar, DataTable, KV, Toggle } from '../components/ui'
import RgbdWorkspace, { type RgbdConfig } from '../components/module/RgbdWorkspace'
import { SCREW_FIELDS } from '../lib/schemas'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { fmt, len } from '../lib/units'
import { url } from '../lib/api'
import { CropView } from '../components/module/common'
import { useEffect } from 'react'

function MlPanel({ job, result }: { job: any; result: any }) {
  const { toast } = useApp()
  const [st, setSt] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [assume, setAssume] = useState(true)
  const refresh = () => api.get('/api/screws/model').then(setSt).catch(() => undefined)
  useEffect(() => { refresh() }, [])
  const review = job.review ?? {}
  const train = async () => {
    const labels: Record<string, boolean> = {}
    result.detections.forEach((d: any) => { if (review[d.id] === 'reject') labels[d.id] = false; else if (review[d.id] === 'accept' || assume) labels[d.id] = true })
    result.candidates.forEach((d: any) => { if (review[d.id] === 'accept') labels[d.id] = true; else if (review[d.id] === 'reject') labels[d.id] = false })
    setBusy(true)
    try { const r = await api.post('/api/screws/train', { job_id: job.id, labels }); setSt(r); toast(r.trained ? 'Model trained' : (r.message ?? 'Samples added'), r.trained ? 'ok' : 'info') } catch (e: any) { toast(e.message, 'err') } finally { setBusy(false) }
  }
  const nrev = Object.keys(review).length
  return (
    <Card title="Optional ML refinement" icon={<Brain size={15} className="text-cyan-300" />}>
      <div className="space-y-2.5 text-[12px]">
        <p className="text-mute">If classical detection is not reliable on your wall finish, review results (✓ / ✗ in the table, including rejected candidates) and train a local random-forest classifier. Enable “Use trained ML re-scoring” in the parameters and re-run.</p>
        <KV dense rows={[['Reviewed in this job', nrev], ['Model', st?.trained ? <Badge tone="ok">trained</Badge> : <Badge>not trained</Badge>], ['Training samples', st ? `${st.samples} (${st.positives}+ / ${st.negatives}−)` : '—'], ['Cross-validated accuracy', st?.cv_accuracy != null ? st.cv_accuracy.toFixed(3) : '—']]} />
        <label className="flex items-center justify-between gap-2 text-mute">Count unreviewed detections as correct<Toggle checked={assume} onChange={setAssume} /></label>
        <div className="flex gap-2"><Btn busy={busy} onClick={train} className="flex-1">Train from reviewed results</Btn><Btn variant="danger" onClick={async () => { await api.del('/api/screws/model'); refresh() }}>Reset</Btn></div>
        {st?.message && <p className="text-[11px] text-faint">{st.message}</p>}
        <p className="text-[11px] text-faint">Accuracy is estimated only from your own labels; no accuracy is claimed without them.</p>
      </div>
    </Card>)
}

const cfg: RgbdConfig = {
  module: 'screws', title: 'Screw Head Detection', icon: <CircleDot size={18} />, fields: SCREW_FIELDS,
  subtitle: 'Detect drywall screw heads (including partially visible ones) and lift their centres to calibrated 3D coordinates.',
  items: r => r.detections,
  summary: r => [['Screw heads detected', r.summary.screws], ['With valid 3D coordinates', `${r.summary.with_valid_3d} / ${r.summary.screws}`], ['Rejected candidates', r.summary.candidates_rejected], ['Mean confidence', r.summary.mean_confidence ?? '—'], ['ML scoring', r.summary.ml_used ? 'on' : 'off']],
  overlay: (r, sel, onSelect, review) => ({ unit }) => <>{[...r.detections, ...(sel?.startsWith('C') ? r.candidates.filter((c: any) => c.id === sel) : [])].map((d: any) => {
    const rev = review?.[d.id], col = rev === 'reject' ? '#f87171' : d.coordinate_valid ? '#50dc50' : '#ff5050', hi = sel === d.id, rr = d.radius_px + 3
    return <g key={d.id} onClick={() => onSelect(d.id)} className="cursor-pointer" style={{ pointerEvents: 'all' }}>
      <circle cx={d.pixel_x} cy={d.pixel_y} r={Math.max(rr, unit * 8)} fill="transparent" />
      <circle cx={d.pixel_x} cy={d.pixel_y} r={rr} fill="none" stroke={col} strokeWidth={unit * (hi ? 3.5 : 1.8)} />
      <rect x={d.pixel_x - rr} y={d.pixel_y - rr} width={rr * 2} height={rr * 2} fill="none" stroke="#ffdc28" strokeWidth={unit * 1.1} opacity={hi ? 1 : 0.6} />
      <path d={`M${d.pixel_x - rr * 0.6} ${d.pixel_y}H${d.pixel_x + rr * 0.6}M${d.pixel_x} ${d.pixel_y - rr * 0.6}V${d.pixel_y + rr * 0.6}`} stroke="#fff" strokeWidth={unit * 1.2} />
      {(hi || r.detections.length <= 60) && <text x={d.pixel_x + rr + unit * 3} y={d.pixel_y - rr} fontSize={unit * 12} fill="#fff" stroke="#000" strokeWidth={unit * 2.6} paintOrder="stroke" fontFamily="ui-monospace,monospace">{d.id}</text>}
    </g>
  })}</>,
  markers: (r) => ({ markers: r.detections.filter((d: any) => d.coordinate_valid).map((d: any) => ({ id: d.id, pos: [d.spatial_x, d.spatial_y, d.spatial_z], label: d.id, color: '#34d399' })), polylines: [] }),
  inspector: ({ result, sel, job }) => {
    const d = [...result.detections, ...result.candidates].find((x: any) => x.id === sel)
    if (!d) return <Card title="Screw inspection"><p className="text-mute text-[12px]">Click a screw head in the image or table to inspect its detection evidence and 3D localisation.</p></Card>
    const f = (v: any, k = 3) => (v == null ? '—' : Number(v).toFixed(k))
    return (
      <Card title={`Inspect ${d.id}`} actions={<Badge tone={d.accepted ? 'ok' : 'neutral'}>{d.accepted ? 'detected' : 'rejected candidate'}</Badge>}>
        <div className="space-y-3">
          <CropView src={url(`/api/jobs/${job.id}/artifact/rgb`)} w={result.image.width} h={result.image.height} cx={d.pixel_x} cy={d.pixel_y} zoom={Math.max(3, Math.min(10, 70 / Math.max(d.radius_px, 4)))} ring={d.radius_px} />
          <KV dense rows={[['Pixel centre', `${f(d.pixel_x, 2)}, ${f(d.pixel_y, 2)} (r ${f(d.radius_px, 1)} px${d.partial ? ', partial' : ''})`], ['3D position (m)', d.coordinate_valid ? `${f(d.spatial_x)}, ${f(d.spatial_y)}, ${f(d.spatial_z)}` : 'not available'], ['Depth', d.depth_m != null ? `${f(d.depth_m)} m` : '—'],
            ['Localisation method', (d.localization_method ?? '—').replace('_', ' ')], ['Localisation σ (1σ)', d.localization_sigma_mm != null ? `±${f(d.localization_sigma_mm, 1)} mm` : '—'], ['Localisation confidence', f(d.localization_confidence, 2)],
            ['Valid depth at head', d.depth_valid_fraction != null ? `${(d.depth_valid_fraction * 100).toFixed(0)}%` : '—'], ['Wall-plane RMS', d.plane_rms_mm != null ? `${f(d.plane_rms_mm, 2)} mm` : '—'], ['View angle to wall', d.incidence_deg != null ? `${f(d.incidence_deg, 0)}°` : '—'], ['Head recess', d.recess_mm != null ? `${f(d.recess_mm, 2)} mm` : '—'],
            ['Detectors (votes)', `${(d.detectors ?? []).join(', ')} (${d.votes})`], ['Symmetry / contrast', `${f(d.symmetry, 2)} / ${f(d.contrast_z, 1)}`], ['Detection confidence', f(d.confidence, 2)]]} />
          {(d.flags ?? []).length > 0 && <div className="flex flex-wrap gap-1.5">{d.flags.map((x: string) => <Badge key={x} tone="warn">{x.replace(/_/g, ' ')}</Badge>)}</div>}
        </div>
      </Card>)
  },
  extra: ({ job, result }) => <MlPanel job={job} result={result} />,
  table: function ScrewTable({ result, job, sel, setSel, unit, patchJob }) {
    const [showC, setShowC] = useState(false)
    const { toast } = useApp()
    if (!result) return <Card title="Detected screw heads"><p className="text-mute text-[12px]">No results yet.</p></Card>
    const review = job.review ?? {}
    const mark = async (id: string, v: 'accept' | 'reject') => {
      const next = review[id] === v ? null : v
      try { const r = await api.put(`/api/jobs/${job.id}/review`, { [id]: next }); patchJob({ review: r.review }) } catch (e: any) { toast(e.message, 'err') }
    }
    const rows = showC ? [...result.detections, ...result.candidates] : result.detections
    return (
      <Card title={`Detected screw heads (${result.detections.length})`} pad={false} actions={<label className="flex items-center gap-2 text-[11.5px] text-mute">Show rejected candidates ({result.candidates.length})<Toggle checked={showC} onChange={setShowC} /></label>}>
        <DataTable maxH="max-h-96" head={['ID', 'Pixel (x, y)', `X (${unit})`, `Y (${unit})`, `Z (${unit})`, '±σ mm', 'Conf.', 'Loc.', 'Review']}>
          {rows.map((d: any) => (
            <tr key={d.id} onClick={() => setSel(d.id)} className={`cursor-pointer hover:bg-raised/60 ${sel === d.id ? 'bg-brand-500/10' : ''} ${d.accepted ? '' : 'opacity-60'}`}>
              <td className="td font-mono text-cyan-300">{d.id}{d.partial && <span title="partially visible" className="ml-1 text-warn">◐</span>}</td>
              <td className="td num">{fmt(d.pixel_x, 0)}, {fmt(d.pixel_y, 0)}</td>
              <td className="td num">{d.coordinate_valid ? len(d.spatial_x, unit, false) : '—'}</td><td className="td num">{d.coordinate_valid ? len(d.spatial_y, unit, false) : '—'}</td><td className="td num">{d.coordinate_valid ? len(d.spatial_z, unit, false) : '—'}</td>
              <td className="td num">{d.localization_sigma_mm != null ? d.localization_sigma_mm.toFixed(1) : '—'}</td>
              <td className="td"><ConfidenceBar v={d.confidence} /></td>
              <td className="td" title={(d.flags ?? []).join(', ')}><Badge tone={d.validity === 'valid' ? 'ok' : d.validity === 'valid_surround_only' ? 'warn' : 'bad'}>{d.validity === 'valid' ? (d.localization_method === 'plane_intersection' ? 'plane' : 'valid') : d.validity === 'valid_surround_only' ? 'surround' : 'none'}{(d.flags ?? []).length > 0 ? ' ⚑' : ''}</Badge></td>
              <td className="td"><span className="inline-flex gap-1" onClick={e => e.stopPropagation()}>
                <button className={`btn !p-1 ${review[d.id] === 'accept' ? '!border-ok !text-ok' : ''}`} onClick={() => mark(d.id, 'accept')} aria-label="Mark correct"><Check size={12} /></button>
                <button className={`btn !p-1 ${review[d.id] === 'reject' ? '!border-bad !text-bad' : ''}`} onClick={() => mark(d.id, 'reject')} aria-label="Mark incorrect"><X size={12} /></button></span></td>
            </tr>))}
          {!rows.length && <tr><td className="td text-mute" colSpan={9}>No screw heads passed the thresholds.</td></tr>}
        </DataTable>
        <p className="px-4 py-2 text-[11px] text-faint border-t border-line-soft">Confidence is a heuristic score from detector agreement, radial symmetry and contrast (blended with ML probability when enabled) — not measured accuracy. ◐ = partially visible head. Review marks are stored with the job and exported in the CSV.</p>
      </Card>)
  },
}
export default function Screws() { return <RgbdWorkspace cfg={cfg} /> }
