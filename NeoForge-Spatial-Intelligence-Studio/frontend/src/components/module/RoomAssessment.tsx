import { useEffect, useState } from 'react'
import { AlertTriangle, ClipboardCheck, FileText, Gauge, Ruler, ShieldCheck } from 'lucide-react'
import { api, downloadExport } from '../../lib/api'
import { useApp } from '../../lib/app'
import { Badge, Btn, Callout, Card, DataTable, KV, NumInput } from '../ui'
import { len } from '../../lib/units'

const sevTone = (s: string) => (s === 'critical' ? 'bad' : s === 'warning' ? 'warn' : 'neutral') as 'bad' | 'warn' | 'neutral'
const lvlTone = (l: string) => (l === 'high' ? 'ok' : l === 'moderate' ? 'warn' : 'bad') as 'ok' | 'warn' | 'bad'

export function ElevationsCard({ result, unit }: { result: any; unit: any }) {
  const el = result.elevations
  const row = (name: string, e: any, value: string) => (
    <div className="flex items-center justify-between gap-2 py-1.5 border-t border-line-soft first:border-0">
      <div><div className="font-medium">{name}</div><div className="text-[11px] text-faint">{e.source ?? e.basis}</div></div>
      <div className="text-right"><div className="font-mono tabular-nums font-semibold">{value}</div>
        <div className="flex items-center justify-end gap-1.5 text-[11px]"><Badge tone={e.measured ? 'ok' : 'warn'}>{e.measured ? 'measured' : 'estimated'}</Badge><span className="text-mute font-mono">±{e.uncertainty_mm.toFixed(0)} mm</span></div></div>
    </div>)
  return (
    <Card title="Elevations & vertical reference" icon={<Ruler size={15} className="text-brand-300" />}>
      {row('Ceiling height', el.height, len(el.height.value_m, unit))}
      {row('Ceiling elevation (scan Z)', el.ceiling, `${(el.ceiling.elevation_scan_m * 1000).toFixed(0)} mm`)}
      {row('Floor elevation (scan Z)', el.floor, `${(el.floor.elevation_scan_m * 1000).toFixed(0)} mm`)}
      <p className="mt-2 text-[11px] text-faint">Uncertainties are statistical 1σ values (fit residual, observed extent, extrapolation). They exclude systematic scanner error. Without a floor reference you can enter a floor elevation or room height in the parameters.</p>
    </Card>)
}

export function ReliabilityCard({ result }: { result: any }) {
  const r = result.reliability, m = r.metrics
  const pct = (v: number | null) => (v == null ? '—' : `${(v * 100).toFixed(0)}%`)
  return (
    <Card title="Data reliability assessment" icon={<ShieldCheck size={15} className="text-cyan-300" />} actions={<Badge tone={lvlTone(r.level)}>{r.level.toUpperCase()} · {r.score.toFixed(2)}</Badge>}>
      <div className="space-y-3">
        {result.consistency && <Callout kind={result.consistency.accepted ? 'ok' : 'bad'} title={`Consistency check (${result.consistency.runs} runs): ${result.consistency.decision}`}>Wall counts {result.consistency.wall_counts.join(', ')} · perimeter spread {result.consistency.perimeter_spread_mm.toFixed(1)} mm{result.consistency.reasons.length > 0 && <ul className="mt-1 list-disc pl-4">{result.consistency.reasons.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>}</Callout>}
        <div className="h-1.5 rounded bg-surface overflow-hidden"><div className={`h-full ${r.level === 'high' ? 'bg-ok' : r.level === 'moderate' ? 'bg-warn' : 'bg-bad'}`} style={{ width: `${r.score * 100}%` }} /></div>
        <KV dense rows={[
          ['Median wall density', m.point_density.wall_density_pts_m2_median != null ? `${m.point_density.wall_density_pts_m2_median.toFixed(0)} pts/m²` : '—'],
          ['Wall surface completeness (mean / min)', `${pct(m.missing_data.wall_surface_completeness_mean)} / ${pct(m.missing_data.wall_surface_completeness_min)}`],
          ['Ceiling coverage of footprint', pct(m.missing_data.ceiling_coverage)], ['Floor returns present', m.missing_data.floor_returns_present ? 'yes' : 'no'],
          ['Walls with extrapolated sections', m.missing_data.walls_with_extrapolated_sections],
          ['Wall residual RMS (median / max)', m.noise.wall_rms_mm_median != null ? `${m.noise.wall_rms_mm_median.toFixed(1)} / ${m.noise.wall_rms_mm_max.toFixed(1)} mm` : '—'],
          ['Ceiling residual RMS', m.noise.ceiling_rms_mm != null ? `${m.noise.ceiling_rms_mm.toFixed(1)} mm` : '—'],
          ['Outliers removed', `${m.outliers.removed_points.toLocaleString()} (${(m.outliers.fraction * 100).toFixed(1)}%)`],
          ['Confidence walls / corners / ceiling', `${m.confidence.walls_mean.toFixed(2)} / ${m.confidence.corners_mean.toFixed(2)} / ${m.confidence.ceiling.toFixed(2)}`]]} />
        <div>
          <div className="label mb-1.5 flex items-center gap-1.5"><AlertTriangle size={12} />Anomalies & warnings ({r.anomalies.length})</div>
          {r.anomalies.length === 0 ? <Callout kind="ok">No anomalies flagged by the automatic checks.</Callout> :
            <ul className="space-y-1.5 max-h-72 overflow-auto pr-1">{r.anomalies.map((a: any, i: number) => (
              <li key={i} className="rounded-md border border-line-soft bg-surface/60 p-2"><div className="flex items-start gap-2"><Badge tone={sevTone(a.severity)}>{a.severity}</Badge><span className="leading-5">{a.message}</span></div>
                {a.recommendation && <div className="mt-1 pl-1 text-[11.5px] text-mute">→ {a.recommendation}</div>}</li>))}</ul>}
        </div>
        <p className="text-[11px] text-faint">{r.note} Suspicious measurements are reported, never silently corrected.</p>
      </div>
    </Card>)
}

export function AssessmentCard({ result, jobId }: { result: any; jobId: string }) {
  const ta = result.technical_assessment
  const { toast } = useApp()
  const [busy, setBusy] = useState('')
  const dl = async (fmt: string) => { setBusy(fmt); try { const r = await api.post(`/api/jobs/${jobId}/export`, { format: fmt }); await downloadExport(r.id, r.name) } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') } }
  return (
    <Card title="Technical conclusions & recommendations" icon={<FileText size={15} className="text-brand-300" />}
      actions={<><Btn className="!py-0.5 text-[11px]" busy={busy === 'pdf'} onClick={() => dl('pdf')}>PDF</Btn><Btn className="!py-0.5 text-[11px]" busy={busy === 'assessment'} onClick={() => dl('assessment')}>JSON</Btn></>}>
      <div className="space-y-3 text-[12px]">
        <div><div className="label mb-1">Conclusions</div><ul className="list-disc pl-4 space-y-1 text-mute">{ta.conclusions.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></div>
        <div><div className="label mb-1">Recommendations to improve the scan</div><ul className="list-disc pl-4 space-y-1 text-mute">{ta.recommendations.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></div>
        <div><div className="label mb-1">Limitations (missing / occluded data)</div><ul className="list-disc pl-4 space-y-1 text-mute">{ta.limitations.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></div>
        <Callout kind="warn" title={`±${ta.accuracy_target.target_mm} mm target: not validated`}>{ta.accuracy_target.statement}</Callout>
      </div>
    </Card>)
}

/** Stage 2: enter physical reference dimensions, evaluate against the ±target. */
export function Stage2Panel({ result, jobId, unit }: { result: any; jobId: string; unit: any }) {
  const { toast } = useApp()
  const room = result.rooms[0]
  const target = result.params.accuracy_target_mm ?? 20
  const keys = [...room.walls.map((w: any) => ({ k: `wall_${w.id}_length`, label: `Wall W${w.id}`, det: w.length })), { k: 'ceiling_height', label: 'Ceiling height', det: result.ceiling_height }]
  const [vals, setVals] = useState<Record<string, string>>({})
  const [res, setRes] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { setVals({}); setRes(null) }, [jobId])
  const run = async () => {
    const references = keys.filter(x => vals[x.k] !== undefined && vals[x.k] !== '').map(x => ({ name: x.k, value: parseFloat(vals[x.k]), unit: 'mm' }))
    if (!references.length) return toast('Enter at least one physical reference dimension (mm)', 'err')
    setBusy(true)
    try { const v = await api.post('/api/validation', { job_id: jobId, references, tolerance_mm: target }); setRes(v.report) } catch (e: any) { toast(e.message, 'err') } finally { setBusy(false) }
  }
  const s = res?.summary
  return (
    <Card title={`Stage 2 · Physical reference validation (target ±${target} mm)`} icon={<ClipboardCheck size={15} className="text-violet-300" />}>
      <div className="space-y-3">
        <p className="text-mute text-[12px]">Enter dimensions measured on site (millimetres). Measurements outside the target are flagged; the ±{target} mm target is never assumed to be met.</p>
        <div className="grid gap-x-4 gap-y-1.5 sm:grid-cols-2">
          {keys.map(x => (
            <div key={x.k} className="grid grid-cols-[1fr,110px] items-center gap-2"><label className="text-mute">{x.label} <span className="text-faint font-mono text-[11px]">({(x.det * 1000).toFixed(0)} mm detected)</span></label>
              <input className="input font-mono" placeholder="reference mm" value={vals[x.k] ?? ''} onChange={e => setVals({ ...vals, [x.k]: e.target.value })} inputMode="decimal" /></div>))}
        </div>
        <Btn variant="primary" busy={busy} onClick={run} icon={<Gauge size={14} />}>Compare with physical measurements</Btn>
        {res && <div className="space-y-3">
          {s?.target_status && <Callout kind={s.target_status === 'target_not_met' ? 'bad' : 'ok'} title={s.target_status === 'target_not_met' ? `Target NOT met: ${s.outside_tolerance} of ${s.tolerance_checked} outside ±${s.tolerance_mm} mm` : `All ${s.tolerance_checked} compared measurements are within ±${s.tolerance_mm} mm on this scan`}>{res.notes[0]}</Callout>}
          <DataTable maxH="max-h-72" head={['Quantity', 'Reference', 'Detected', 'Error', '%', 'Uncert. 1σ', 'Target']}>
            {res.scalars.map((r: any, i: number) => <tr key={i}><td className="td font-mono">{r.name}</td><td className="td num">{r.reference_m != null ? (r.reference_m * 1000).toFixed(1) : '—'}</td><td className="td num">{r.detected_m != null ? (r.detected_m * 1000).toFixed(1) : '—'}</td>
              <td className="td num">{r.signed_error_m != null ? (r.signed_error_m * 1000).toFixed(1) : '—'}</td><td className="td num">{r.pct_error != null ? r.pct_error.toFixed(2) : '—'}</td>
              <td className="td num">{r.reconstruction_uncertainty_mm != null ? `±${r.reconstruction_uncertainty_mm.toFixed(0)}` : '—'}</td>
              <td className="td">{r.within_tolerance == null ? <Badge>n/a</Badge> : r.within_tolerance ? <Badge tone="ok">within</Badge> : <Badge tone="bad">outside</Badge>}</td></tr>)}
          </DataTable>
          {res.recommendations?.length > 0 && <div><div className="label mb-1">Recommended algorithm / acquisition adjustments</div><ul className="list-disc pl-4 space-y-1 text-mute text-[12px]">{res.recommendations.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></div>}
          <p className="text-[11px] text-faint">Units shown in millimetres. A validation report (HTML/CSV/JSON) is available in the Accuracy &amp; Validation page.</p>
        </div>}
      </div>
    </Card>)
}
