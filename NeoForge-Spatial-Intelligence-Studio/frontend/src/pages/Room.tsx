import { useEffect, useMemo, useState } from 'react'
import { Boxes, Building2, Layers, Play, RotateCcw, ScanLine, Square, Box, Eye } from 'lucide-react'
import { api, fetchCloud, type CloudData } from '../lib/api'
import { ensureProject, useApp } from '../lib/app'
import { ROOM_FIELDS } from '../lib/schemas'
import { area, bytes, fmt, len } from '../lib/units'
import { Badge, Btn, Callout, Card, DataTable, FileDrop, KV, PageHeader, ParamForm, Spinner, Tabs, Toggle } from '../components/ui'
import PointCloudViewer, { type Overlays, type ViewCmd } from '../components/viz/PointCloudViewer'
import FloorPlan from '../components/viz/FloorPlan'
import { ConfigManager, ExportBar, SamplePicker, ValidateLink, Warnings, useJobParam } from '../components/module/common'
import { AssessmentCard, ElevationsCard, ReliabilityCard, Stage2Panel } from '../components/module/RoomAssessment'

type Tab = 'raw' | 'original' | 'cleaned' | 'segmented' | 'plan'
const OFF: Overlays = { walls: false, corners: false, ceiling: false, floor: false, grid: true }

export default function Room() {
  const app = useApp()
  const { settings, unit, toast } = app
  const [ds, setDs] = useState<any>(null)
  const [params, setParams] = useState<any>({ ...settings.room })
  const [job, setJob] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [up, setUp] = useState(false)
  const [tab, setTab] = useState<Tab>('raw')
  const [clouds, setClouds] = useState<Partial<Record<Tab, CloudData>>>({})
  const [ov, setOv] = useState<Overlays>(OFF)
  const [ptSize, setPtSize] = useState(0.025)
  const [cmd, setCmd] = useState<ViewCmd | undefined>()
  const [sel, setSel] = useState<string | null>(null)
  const result = job?.status === 'succeeded' ? job.result : null

  const loadClouds = async (j: any) => {
    const [o, c] = await Promise.all([fetchCloud(`/api/jobs/${j.id}/cloud?view=original`), fetchCloud(`/api/jobs/${j.id}/cloud?view=cleaned`)])
    setClouds(cur => ({ ...cur, original: o, cleaned: c, segmented: c }))
  }
  const showJob = async (j: any) => {
    setJob(j); setSel(null)
    if (j.status === 'succeeded') { setParams((p: any) => ({ ...p, ...j.params })); await loadClouds(j); setTab('segmented'); setOv({ walls: true, corners: true, ceiling: true, floor: true, grid: true }) }
  }
  useJobParam('room', showJob)

  const loadPreview = async (d: any) => {
    try { const p = await fetchCloud(`/api/datasets/${d.id}/preview`); setClouds({ raw: p }); setTab('raw'); setOv(OFF) } catch (e: any) { toast(e.message, 'err') }
  }
  const setDataset = (d: any) => { setDs(d); setJob(null); setSel(null); loadPreview(d) }
  const upload = async (f: File) => {
    setUp(true)
    try { const pid = await ensureProject(app, 'room'); const d = await api.upload(f, { kind: 'pointcloud', project_id: pid }); setDataset(d); await app.refreshProjects(); toast(`Imported ${d.name}: ${d.meta.point_count.toLocaleString()} points`, 'ok') }
    catch (e: any) { toast(e.message, 'err') } finally { setUp(false) }
  }
  const run = async () => {
    if (!ds) return toast('Upload a point cloud first', 'err')
    setBusy(true)
    try {
      const j = await api.post('/api/room/process', { dataset_id: ds.id, params })
      if (j.status === 'succeeded') { toast(j.summary.headline, 'ok'); await showJob(j) } else { setJob(j); toast(j.error, 'err') }
      await app.refreshProjects()
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy(false) }
  }
  const pick = (t: Tab) => {
    setTab(t)
    if (t === 'segmented') setOv({ walls: true, corners: true, ceiling: true, floor: true, grid: true })
    else if (t === 'cleaned') setOv(o => ({ ...OFF, grid: o.grid, corners: true }))
    else setOv(o => ({ ...OFF, grid: o.grid }))
  }
  const cloud = tab === 'plan' ? null : tab === 'raw' ? clouds.raw : clouds[tab]
  const meta = ds?.meta ?? result?.meta
  const room = result?.rooms?.[0]
  const tabs = useMemo(() => result
    ? [{ id: 'original' as Tab, label: 'Original' }, { id: 'cleaned' as Tab, label: 'Cleaned' }, { id: 'segmented' as Tab, label: 'Walls · Corners · Ceiling' }, { id: 'plan' as Tab, label: '2-D Floor plan' }]
    : [{ id: 'raw' as Tab, label: 'Uploaded preview' }], [result])
  useEffect(() => { if (!result && tab !== 'raw') setTab('raw') }, [result, tab])

  return (
    <div>
      <PageHeader title="Indoor Room Geometry" icon={<Building2 size={18} />}
        subtitle="Reconstruct walls, corners, ceiling and a dimensioned CAD floor plan from a raw LiDAR / XYZ point cloud." />
      <div className="grid gap-4 xl:grid-cols-[320px,minmax(0,1fr),380px] lg:grid-cols-[320px,minmax(0,1fr)]">
        <div className="space-y-4">
          <Card title="1 · Import point cloud" icon={<ScanLine size={15} className="text-brand-300" />}>
            <div className="space-y-2.5">
              <FileDrop label="Upload point cloud" hint="XYZ · CSV · NPZ · BIN · PLY · PCD · LAS · LAZ" accept=".xyz,.txt,.csv,.pts,.xyzn,.asc,.ply,.pcd,.las,.laz,.npz,.npy,.bin" busy={up} file={ds?.name} onFile={upload} />
              {ds && <div className="rounded-md border border-line-soft bg-surface/60 p-2.5"><KV dense rows={[
                ['Format', ds.meta.format], ['Points', ds.meta.point_count.toLocaleString()], ['File size', bytes(ds.size)],
                ['Bounding box (X·Y·Z)', ds.meta.bbox_size.map((v: number) => v.toFixed(2)).join(' · ')],
                ['X range', `${fmt(ds.meta.min[0], 2)} → ${fmt(ds.meta.max[0], 2)}`], ['Y range', `${fmt(ds.meta.min[1], 2)} → ${fmt(ds.meta.max[1], 2)}`], ['Z range', `${fmt(ds.meta.min[2], 2)} → ${fmt(ds.meta.max[2], 2)}`], ['Colour', ds.meta.has_colors ? 'yes' : 'no']]} />
                {ds.meta.warnings.map((w: string, i: number) => <div key={i} className="mt-2"><Callout kind="warn">{w}</Callout></div>)}</div>}
              <SamplePicker module="room" onLoaded={r => setDataset(r.datasets.pointcloud)} />
            </div>
          </Card>
          <Card title="2 · Processing parameters" pad={false}>
            <div className="px-4 py-3 space-y-3"><ParamForm fields={ROOM_FIELDS} values={params} onChange={setParams} />
              <ConfigManager module="room" params={params} onLoad={p => setParams((c: any) => ({ ...c, ...p }))} />
              <Btn onClick={() => setParams({ ...settings.room })} icon={<RotateCcw size={13} />} className="w-full">Reset to Settings defaults</Btn></div>
          </Card>
          <Btn variant="primary" className="w-full !py-2.5" busy={busy} disabled={!ds} icon={<Play size={15} />} onClick={run}>{busy ? 'Reconstructing…' : 'Start geometry reconstruction'}</Btn>
          {job?.status === 'failed' && <Callout kind="bad" title="Reconstruction failed">{job.error}</Callout>}
        </div>

        <div className="space-y-4 min-w-0">
          <Card pad>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <Tabs tabs={tabs} value={tab} onChange={pick} />
              {tab !== 'plan' && <div className="flex items-center gap-1.5">
                {(['reset', 'top', 'front', 'iso'] as const).map((t, i) => <Btn key={t} className="!px-2 !py-1 text-[11px]" onClick={() => setCmd({ type: t === 'iso' ? 'reset' : t, n: Date.now() + i })}>{{ reset: 'Fit', top: 'Top', front: 'Front', iso: 'Iso' }[t]}</Btn>)}</div>}
            </div>
            {busy ? <div className="grid place-items-center h-[520px] rounded-lg border border-line bg-[#070a0f]"><Spinner label="Cleaning, segmenting planes and reconstructing the floor plan…" /></div>
              : tab === 'plan' && result ? <FloorPlan result={result} unit={unit} highlight={sel} onSelect={id => setSel(s => s === id ? null : id)} />
              : <PointCloudViewer cloud={cloud} colorMode={tab === 'segmented' ? 'label' : tab === 'original' && cloud?.colors ? 'rgb' : 'height'} frame="plan" pointSize={ptSize} plan={tab === 'segmented' || tab === 'cleaned' || ov.walls || ov.corners ? result : null} overlays={ov} highlightId={sel} cmd={cmd} fitKey={`${job?.id}-${tab}-${ds?.id}`} />}
            {tab !== 'plan' && <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-mute">
              <label className="flex items-center gap-2">Point size<input type="range" min={0.005} max={0.08} step={0.002} value={ptSize} onChange={e => setPtSize(+e.target.value)} className="accent-brand-500" /></label>
              {(['walls', 'corners', 'ceiling', 'floor', 'grid'] as const).map(k => <label key={k} className="flex items-center gap-2 capitalize">{k}<Toggle checked={ov[k]} onChange={v => setOv({ ...ov, [k]: v })} /></label>)}
              {tab === 'raw' && cloud && <Badge tone="brand">{cloud.count.toLocaleString()} preview points (raw coordinates, centred)</Badge>}</div>}
          </Card>
          {room && <div className="grid gap-4 md:grid-cols-2">
            <Card title="Walls" pad={false}><DataTable maxH="max-h-72" head={['#', `Length (${unit})`, '±1σ mm', 'Orient.', 'Status', 'Obs.']}>
              {room.walls.map((w: any) => <tr key={w.id} onClick={() => setSel(s => s === String(w.global_id) ? null : String(w.global_id))} className={`cursor-pointer hover:bg-raised/60 ${sel === String(w.global_id) ? 'bg-brand-500/10' : ''}`}>
                <td className="td font-mono text-cyan-300">W{w.id}{w.diagonal && <span title="diagonal / oblique wall" className="ml-1 text-violet-300">⟋</span>}</td>
                <td className="td num font-semibold">{len(w.length, unit, false)}</td><td className="td num">{w.uncertainty_mm.toFixed(1)}</td><td className="td num">{fmt(w.orientation_deg, 1)}°</td>
                <td className="td"><Badge tone={w.status === 'measured' ? 'ok' : w.status === 'inferred' ? 'bad' : 'warn'}>{w.status === 'partially_inferred' ? 'partial' : w.status}</Badge></td><td className="td num">{(w.observed_fraction * 100).toFixed(0)}%</td></tr>)}</DataTable></Card>
            <Card title="Corners" pad={false}><DataTable maxH="max-h-72" head={['#', `X (${unit})`, `Y (${unit})`, 'Angle', '±1σ mm']}>
              {room.corners.map((c: any) => <tr key={c.id} className="hover:bg-raised/60"><td className="td font-mono text-red-300">C{c.id}</td><td className="td num">{len(c.x, unit, false)}</td><td className="td num">{len(c.y, unit, false)}</td>
                <td className="td num">{fmt(c.interior_angle_deg, 1)}° <span className={c.type === 'reflex' ? 'text-warn' : 'text-faint'}>{c.angle_class}</span></td><td className="td num">{c.uncertainty_mm.toFixed(1)}{c.inferred && <span title="extrapolated corner" className="ml-1 text-warn">*</span>}</td></tr>)}</DataTable></Card>
            {(room.interior_walls.length > 0 || room.junction_corners.length > 0) && <Card title="Interior walls & internal junctions" pad={false} className="md:col-span-2"><DataTable maxH="max-h-56" head={['Item', 'Detail', `Length (${unit})`, 'Position', '±1σ mm']}>
              {room.interior_walls.map((w: any) => <tr key={'i' + w.id}><td className="td font-mono text-blue-300">INT{w.id}</td><td className="td text-mute">{w.note}</td><td className="td num">{len(w.length, unit, false)}</td><td className="td num">{len(w.start[0], unit, false)}, {len(w.start[1], unit, false)} → {len(w.end[0], unit, false)}, {len(w.end[1], unit, false)}</td><td className="td">—</td></tr>)}
              {room.junction_corners.map((j: any) => <tr key={'j' + j.id}><td className="td font-mono text-violet-300">J{j.id}</td><td className="td text-mute">interior wall {j.interior_wall} meets W{j.boundary_wall}{j.inferred ? ` (extrapolated ${(j.extrapolation_m * 1000).toFixed(0)} mm)` : ''}</td><td className="td">—</td><td className="td num">{len(j.x, unit, false)}, {len(j.y, unit, false)}</td><td className="td num">{j.uncertainty_mm.toFixed(1)}</td></tr>)}</DataTable></Card>}
          </div>}
          {result && <AssessmentCard result={result} jobId={job.id} />}
          {result && <Stage2Panel result={result} jobId={job.id} unit={unit} />}
        </div>

        <div className="space-y-4 xl:col-span-1 lg:col-span-2">
          {result ? <>
            <Card title="Room dimensions" icon={<Square size={15} className="text-brand-300" />}>
              <div className="grid grid-cols-2 gap-2.5">
                {[['Length', len(result.summary.length, unit)], ['Width', len(result.summary.width, unit)], ['Ceiling height', len(result.summary.ceiling_height, unit)], ['Floor area', area(result.summary.area, unit)], ['Perimeter', len(result.summary.perimeter, unit)], ['Shape', result.summary.shape]].map(([k, v]) =>
                  <div key={k} className="rounded-md border border-line-soft bg-surface/60 px-3 py-2"><div className="label">{k}</div><div className="mt-0.5 text-[15px] font-semibold tabular-nums">{v}</div></div>)}</div>
              <div className="mt-3"><KV dense rows={[['Rooms detected', result.summary.room_count], ['Walls / corners / interior', `${result.summary.wall_count} / ${result.summary.corner_count} / ${result.summary.interior_wall_count}`], ['Objects rejected as furniture', result.stats.objects_rejected],
                ['Ceiling plane', result.ceiling.detected ? <Badge tone="ok">detected</Badge> : <Badge tone="warn">estimated</Badge>], ['Floor plane', result.floor.detected ? <Badge tone="ok">detected</Badge> : <Badge tone="warn">not observed</Badge>]]} /></div>
            </Card>
            <ElevationsCard result={result} unit={unit} />
            <ReliabilityCard result={result} />
            <Warnings items={result.warnings} />
            <Card title="Processing summary" icon={<Layers size={15} className="text-brand-300" />}>
              <KV dense rows={[['Engine', result.stats.engine], ['Up axis', result.orientation.up_axis], ['Tilt corrected', `${fmt(result.orientation.tilt_corrected_deg, 2)}°`], ['Plan rotated (yaw)', `${fmt(result.orientation.yaw_alignment_deg, 2)}°`],
                ['Raw points', result.stats.points_raw.toLocaleString()], ['After voxel filter', result.stats.points_after_voxel.toLocaleString()], ['After outlier removal', result.stats.points_clean.toLocaleString()],
                ['Outliers removed', result.stats.outliers_removed.toLocaleString()], ['Voxel size', `${result.stats.voxel_used.toFixed(3)} m`], ['Planes found', result.stats.planes_found], ['Floor RMS', result.floor.rms != null ? `${(result.floor.rms * 1000).toFixed(1)} mm` : '—'], ['Ceiling RMS', result.ceiling.rms != null ? `${(result.ceiling.rms * 1000).toFixed(1)} mm` : '—'], ['Duration', `${result.duration_s.toFixed(2)} s`]]} />
            </Card>
            <Card><div className="space-y-3"><ExportBar jobId={job.id} module="room" /><ValidateLink jobId={job.id} />
              <p className="text-[11px] text-faint">Plan frame: origin at the lower-left of the footprint, floor Z = 0. The raw→plan transform is stored in the JSON export.</p></div></Card>
          </> : <Card title="Results"><div className="space-y-2 text-mute text-[12px]"><p>Import a point cloud, review its metadata and 3D preview, then start reconstruction. Results (dimensions, walls, corners, ceiling, floor plan) appear here.</p>
            <Callout kind="info">All processing runs locally. Dimensions are only as accurate as the scan — verify with physical reference measurements in <b>Accuracy &amp; Validation</b>.</Callout></div></Card>}
        </div>
      </div>
    </div>
  )
}
