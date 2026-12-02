import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ClipboardCheck, Download, FileUp, Plus, Trash2 } from 'lucide-react'
import { api, url } from '../lib/api'
import { useApp } from '../lib/app'
import { ago, FACTOR } from '../lib/units'
import { Badge, Btn, Callout, Card, DataTable, Empty, FileDrop, NumInput, PageHeader, Select, Stat } from '../components/ui'

interface Row { id: string; name: string; value: number; x: string; y: string; z: string; unit: string }
const blank = (kind: 'scalar' | 'point', n: number): Row => ({ id: `${kind}${Date.now()}${n}`, name: kind === 'scalar' ? '' : `R${n}`, value: 0, x: '', y: '', z: '', unit: 'm' })

export default function Validation() {
  const app = useApp()
  const { unit } = app
  const [sp] = useSearchParams()
  const [jobs, setJobs] = useState<any[]>([])
  const [jobId, setJobId] = useState(sp.get('job') ?? '')
  const [q, setQ] = useState<any>(null)
  const [scalars, setScalars] = useState<Row[]>([])
  const [points, setPoints] = useState<Row[]>([])
  const [csv, setCsv] = useState<{ name: string; text: string } | null>(null)
  const [maxd, setMaxd] = useState(0.25)
  const [res, setRes] = useState<any>(null)
  const [past, setPast] = useState<any[]>([])
  const [busy, setBusy] = useState(false)
  const job = jobs.find(j => j.id === jobId)
  const mod = job?.module

  useEffect(() => { api.get('/api/jobs').then((l: any[]) => { const ok = l.filter(j => j.status === 'succeeded'); setJobs(ok); if (!jobId && ok[0]) setJobId(ok[0].id) }) }, [])  // eslint-disable-line
  const reloadPast = () => api.get('/api/validation').then(setPast)
  useEffect(() => { reloadPast() }, [])
  useEffect(() => { setRes(null); setQ(null); if (jobId) api.get(`/api/jobs/${jobId}/quantities`).then(setQ).catch(() => setQ(null)) }, [jobId])

  const upd = (set: any, rows: Row[], id: string, patch: Partial<Row>) => set(rows.map(r => r.id === id ? { ...r, ...patch } : r))
  const run = async () => {
    const references = [
      ...scalars.filter(r => r.name).map(r => ({ name: r.name, value: r.value, unit: r.unit })),
      ...points.filter(r => r.x !== '' || r.y !== '' || r.z !== '').map(r => ({ id: r.name, x: r.x, y: r.y, z: r.z, unit: r.unit })),
    ]
    setBusy(true)
    try { const v = await api.post('/api/validation', { job_id: jobId, references, csv: csv?.text, max_match_m: maxd }); setRes(v); reloadPast(); app.toast('Validation computed from your reference data', 'ok') }
    catch (e: any) { app.toast(e.message, 'err') } finally { setBusy(false) }
  }
  const rep = res?.report
  const s = rep?.summary ?? {}
  const f = (m: number | null | undefined, d = 2) => (m == null ? '—' : (m * FACTOR[unit]).toFixed(unit === 'mm' ? 1 : unit === 'cm' ? 2 : 4))
  const chart = useMemo(() => !rep ? [] : [
    ...rep.scalars.filter((r: any) => r.abs_error_m != null && !r.is_area).map((r: any) => ({ name: r.name, err: r.abs_error_m * FACTOR[unit] })),
    ...rep.points.filter((r: any) => r.distance_m != null).map((r: any) => ({ name: r.reference_id, err: r.distance_m * FACTOR[unit] })),
  ], [rep, unit])
  const keys: string[] = Object.keys(q?.scalars ?? {})

  return (
    <div className="space-y-4">
      <PageHeader title="Accuracy & Validation" icon={<ClipboardCheck size={18} />} subtitle="Compare algorithm output with physical reference measurements. Only measured results are shown — nothing is estimated or fabricated." />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr),minmax(0,1.15fr)]">
        <div className="space-y-4">
          <Card title="1 · Select processed result">
            {jobs.length === 0 ? <Empty title="No successful processing jobs">Run a module first, then return here to validate it.</Empty> : <>
              <Select value={jobId} onChange={setJobId} options={jobs.map(j => ({ v: j.id, l: `${j.module} · ${j.summary?.headline ?? j.id} · ${ago(j.created_at)}` }))} />
              {q && mod === 'room' && <div className="mt-3"><div className="label mb-1.5">Detected quantities available for comparison</div><div className="flex flex-wrap gap-1.5">{keys.map(k => <button key={k} className="rounded-full border border-line bg-surface px-2 py-0.5 font-mono text-[11px] text-cyan-300 hover:border-cyan-400/60" onClick={() => setScalars(r => [...r, { ...blank('scalar', r.length + 1), name: k }])} title={`${(q.scalars[k] * FACTOR[unit]).toFixed(3)} ${unit}`}>{k}</button>)}</div><p className="mt-1.5 text-[11px] text-faint">Click a name to add a reference row. Wall/corner numbering follows the Room Geometry tables.</p></div>}
              {q && mod !== 'room' && <p className="mt-3 text-[12px] text-mute">{q.points.length} detected item(s) with valid 3D coordinates are available for matching.</p>}</>}
          </Card>
          <Card title="2 · Reference measurements" actions={<><a className="btn !py-1 text-[11px]" href={url(`/api/validation-template?module=${mod ?? 'room'}`)} download><Download size={12} />Template</a></>}>
            <div className="space-y-4">
              {mod === 'room' && <div><div className="mb-1.5 flex items-center justify-between"><span className="label">Dimensions (manual)</span><Btn className="!py-0.5 text-[11px]" icon={<Plus size={12} />} onClick={() => setScalars(r => [...r, blank('scalar', r.length + 1)])}>Add</Btn></div>
                {scalars.length === 0 ? <p className="text-[12px] text-faint">e.g. room_length, room_width, ceiling_height, wall_1_length, area</p> :
                  <div className="space-y-1.5">{scalars.map(r => <div key={r.id} className="grid grid-cols-[1fr,96px,64px,28px] gap-1.5"><input list="qnames" className="input font-mono" value={r.name} placeholder="quantity" onChange={e => upd(setScalars, scalars, r.id, { name: e.target.value })} />
                    <NumInput value={r.value} onChange={v => upd(setScalars, scalars, r.id, { value: v })} step={0.001} /><Select value={r.unit} onChange={v => upd(setScalars, scalars, r.id, { unit: v })} options={['m', 'cm', 'mm', 'ft', 'in'].map(u => ({ v: u, l: u }))} />
                    <button className="btn-ghost btn !p-1" onClick={() => setScalars(scalars.filter(x => x.id !== r.id))} aria-label="Remove"><Trash2 size={13} /></button></div>)}<datalist id="qnames">{keys.map(k => <option key={k} value={k} />)}</datalist></div>}</div>}
              <div><div className="mb-1.5 flex items-center justify-between"><span className="label">{mod === 'room' ? 'Corner positions' : mod === 'joints' ? 'Joint reference coordinates' : 'Screw reference coordinates'} (manual)</span><Btn className="!py-0.5 text-[11px]" icon={<Plus size={12} />} onClick={() => setPoints(r => [...r, blank('point', r.length + 1)])}>Add</Btn></div>
                {points.length === 0 ? <p className="text-[12px] text-faint">Leave an axis blank to compare only on the axes you measured (e.g. X only). Joints are matched to their measured 3D line.</p> :
                  <div className="space-y-1.5">{points.map(r => <div key={r.id} className="grid grid-cols-[64px,repeat(3,1fr),64px,28px] gap-1.5">
                    <input className="input font-mono" value={r.name} onChange={e => upd(setPoints, points, r.id, { name: e.target.value })} />{(['x', 'y', 'z'] as const).map(a => <input key={a} className="input font-mono" placeholder={a.toUpperCase()} value={r[a]} onChange={e => upd(setPoints, points, r.id, { [a]: e.target.value })} />)}
                    <Select value={r.unit} onChange={v => upd(setPoints, points, r.id, { unit: v })} options={['m', 'cm', 'mm'].map(u => ({ v: u, l: u }))} /><button className="btn-ghost btn !p-1" onClick={() => setPoints(points.filter(x => x.id !== r.id))} aria-label="Remove"><Trash2 size={13} /></button></div>)}</div>}</div>
              <div><span className="label">Import from CSV</span><div className="mt-1.5"><FileDrop label="Import reference CSV" hint="columns: name,value,unit  — or —  id,x,y,z,unit" accept=".csv,.txt" icon={<FileUp size={15} />} file={csv?.name}
                onFile={async f => setCsv({ name: f.name, text: await f.text() })} />{csv && <button className="mt-1 text-[11px] text-bad hover:underline" onClick={() => setCsv(null)}>Remove CSV</button>}</div></div>
              <div className="grid grid-cols-[1fr,120px] items-center gap-2"><label className="text-mute">Max matching distance (m)<div className="text-[11px] text-faint">Detections farther than this from a reference count as missed.</div></label><NumInput value={maxd} onChange={setMaxd} step={0.01} min={0.001} /></div>
              <Btn variant="primary" className="w-full !py-2.5" busy={busy} disabled={!jobId} icon={<ClipboardCheck size={15} />} onClick={run}>Compute validation</Btn>
            </div>
          </Card>
        </div>

        <div className="space-y-4 min-w-0">
          {!rep ? <Card title="Results"><Empty icon={<ClipboardCheck size={30} />} title="No validation computed">Enter or import reference measurements and compute. Error metrics, coordinate deviations and a downloadable report will appear here.</Empty></Card> : <>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {s.scalar_count != null && <><Stat label="Mean abs. error" value={`${f(s.mean_abs_error_m)} ${unit}`} sub={`${s.scalar_count} dimension(s)`} /><Stat label="Mean % error" value={`${s.mean_pct_error?.toFixed(2)} %`} sub={`RMSE ${f(s.rmse_m)} ${unit}`} accent="bg-cyan-400" /></>}
              {s.matched != null && <><Stat label="Mean position error" value={s.mean_error_m != null ? `${f(s.mean_error_m)} ${unit}` : '—'} sub={`RMSE ${f(s.rmse_m)} · max ${f(s.max_error_m)} ${unit}`} /><Stat label="Matched / reference" value={`${s.matched} / ${s.reference_points}`} sub={`${s.missed} missed · ${s.unmatched_detections} unmatched detections`} accent="bg-cyan-400" />
                {s.f1 != null && <Stat label="Recall · Precision · F1" value={`${(s.recall * 100).toFixed(0)}% · ${s.precision != null ? (s.precision * 100).toFixed(0) + '%' : '—'} · ${s.f1.toFixed(2)}`} sub="valid only if reference list is exhaustive" accent="bg-violet-400" />}</>}
            </div>
            {rep.notes.map((n: string, i: number) => <Callout key={i} kind="info">{n}</Callout>)}
            {chart.length > 0 && <Card title={`Error per item (${unit})`}><div className="h-52"><ResponsiveContainer><BarChart data={chart} margin={{ left: -10, right: 6, top: 6 }}><CartesianGrid stroke="#1c2433" vertical={false} /><XAxis dataKey="name" tick={{ fill: '#8794a8', fontSize: 10 }} interval={0} angle={-30} textAnchor="end" height={50} /><YAxis width={58} tick={{ fill: '#8794a8', fontSize: 11 }} tickLine={false} axisLine={false} tickFormatter={(v: number) => v.toPrecision(2)} />
              <Tooltip cursor={{ fill: 'rgba(79,149,255,.07)' }} formatter={(v: number) => `${v.toFixed(3)} ${unit}`} contentStyle={{ background: '#141922', border: '1px solid #242c3a', borderRadius: 8, fontSize: 12 }} /><Bar dataKey="err" radius={[3, 3, 0, 0]}>{chart.map((_, i) => <Cell key={i} fill="#4f95ff" />)}</Bar></BarChart></ResponsiveContainer></div></Card>}
            {rep.scalars.length > 0 && <Card title="Dimension comparison" pad={false}><DataTable head={['Quantity', `Reference (${unit})`, `Detected (${unit})`, `Error (${unit})`, '% error', 'Status']}>{rep.scalars.map((r: any, i: number) => <tr key={i}><td className="td font-mono">{r.name}</td><td className="td num">{f(r.reference_m)}</td><td className="td num">{f(r.detected_m)}</td><td className="td num">{r.signed_error_m != null ? f(r.signed_error_m) : '—'}</td><td className="td num">{r.pct_error != null ? r.pct_error.toFixed(2) + ' %' : '—'}</td><td className="td"><Badge tone={r.status === 'compared' ? 'ok' : 'warn'}>{r.status}</Badge></td></tr>)}</DataTable></Card>}
            {rep.points.length > 0 && <Card title="Coordinate deviations" pad={false}><DataTable head={['Reference', 'Detected', `dX (${unit})`, `dY (${unit})`, `dZ (${unit})`, `Distance (${unit})`, 'Status']}>{rep.points.map((r: any, i: number) => <tr key={i}><td className="td font-mono">{r.reference_id}</td><td className="td font-mono text-cyan-300">{r.detected_id ?? '—'}</td><td className="td num">{f(r.dx_m)}</td><td className="td num">{f(r.dy_m)}</td><td className="td num">{f(r.dz_m)}</td><td className="td num font-semibold">{f(r.distance_m)}</td><td className="td"><Badge tone={r.status === 'matched' ? 'ok' : 'bad'}>{r.status.split(' (')[0]}</Badge></td></tr>)}</DataTable></Card>}
            <Card title="Validation report"><div className="flex flex-wrap gap-2">{['html', 'csv', 'json'].map(fmt => <a key={fmt} className="btn" href={url(`/api/validation/${res.id}/report?format=${fmt}`)} target={fmt === 'html' ? '_blank' : undefined} rel="noreferrer" download={fmt !== 'html' ? '' : undefined}><Download size={13} />{fmt.toUpperCase()}{fmt === 'html' ? ' report' : ''}</a>)}</div></Card>
          </>}
          <Card title="Validation history" pad={false}>{past.length === 0 ? <p className="p-4 text-mute">No validations recorded.</p> : <DataTable maxH="max-h-56" head={['Module', 'Project', 'Summary', 'When', '']}>{past.map(v => <tr key={v.id} className="hover:bg-raised/60"><td className="td"><Badge>{v.module}</Badge></td><td className="td text-mute">{v.project_name}</td>
            <td className="td font-mono text-[11.5px]">{v.report.summary?.mean_pct_error != null ? `mean ${v.report.summary.mean_pct_error.toFixed(2)} % error` : v.report.summary?.matched != null ? `${v.report.summary.matched}/${v.report.summary.reference_points} matched, RMSE ${(v.report.summary.rmse_m * 1000).toFixed(1)} mm` : '—'}</td><td className="td text-mute">{ago(v.created_at)}</td>
            <td className="td"><div className="flex gap-1"><Btn onClick={() => setRes(v)}>View</Btn><Btn variant="danger" aria-label="Delete" icon={<Trash2 size={12} />} onClick={async () => { await api.del(`/api/validation/${v.id}`); reloadPast() }} /></div></td></tr>)}</DataTable>}</Card>
        </div>
      </div>
    </div>
  )
}
