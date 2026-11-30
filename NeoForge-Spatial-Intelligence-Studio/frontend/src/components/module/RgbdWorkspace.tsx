import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Boxes, Image as ImageIcon, Play, ScanLine } from 'lucide-react'
import { api, fetchCloud, url, type CloudData } from '../../lib/api'
import { ensureProject, useApp } from '../../lib/app'
import type { Field } from '../../lib/schemas'
import { CAMERA_FIELDS } from '../../lib/schemas'
import { Btn, Callout, Card, FileDrop, KV, PageHeader, ParamForm, Section, Tabs } from '../ui'
import ImageStage, { type StageImage } from '../viz/ImageStage'
import PointCloudViewer, { type Marker, type Poly } from '../viz/PointCloudViewer'
import { CameraProfile, ConfigManager, ExportBar, FeasibilityPanel, SamplePicker, ValidateLink, Warnings, useJobParam } from './common'

export interface RgbdConfig {
  module: 'joints' | 'screws'; title: string; subtitle: string; icon: ReactNode; fields: Field[]
  items: (r: any) => any[]
  overlay: (r: any, sel: string | null, onSelect: (id: string) => void, review: any) => (s: { scale: number; unit: number }) => ReactNode
  markers: (r: any, sel: string | null) => { markers: Marker[]; polylines: Poly[] }
  table: (p: { result: any; job: any; sel: string | null; setSel: (id: string) => void; unit: any; patchJob: (p: any) => void }) => ReactNode
  extra?: (p: { job: any; result: any; params: any }) => ReactNode
  inspector?: (p: { result: any; sel: string | null; job: any }) => ReactNode
  summary: (r: any) => [ReactNode, ReactNode][]
}

export default function RgbdWorkspace({ cfg }: { cfg: RgbdConfig }) {
  const app = useApp()
  const { settings, unit, toast } = app
  const [rgb, setRgb] = useState<any>(null)
  const [depth, setDepth] = useState<any>(null)
  const [params, setParams] = useState<any>({ ...settings[cfg.module] })
  const [calib, setCalib] = useState<any>({ ...settings.camera })
  const [job, setJob] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [up, setUp] = useState('')
  const [view, setView] = useState<'image' | '3d'>('image')
  const [cloud, setCloud] = useState<CloudData | null>(null)
  const [sel, setSel] = useState<string | null>(null)
  const result = job?.status === 'succeeded' ? job.result : null
  const Table = cfg.table

  const loadJob = async (j: any) => {
    setJob(j); setSel(null); setCloud(null)
    if (j.status === 'succeeded') {
      setParams((p: any) => ({ ...p, ...j.params })); setCalib((c: any) => ({ ...c, ...(j.params?._calibration ?? {}) }))
      if (j.result.depth) fetchCloud(`/api/jobs/${j.id}/cloud?view=depth`).then(setCloud).catch(() => undefined)
    }
  }
  const { jobParam } = useJobParam(cfg.module, loadJob)

  const upload = async (f: File, kind: 'rgb' | 'depth') => {
    setUp(kind)
    try {
      const pid = await ensureProject(app, cfg.module)
      const ds = await api.upload(f, { kind, project_id: pid })
      kind === 'rgb' ? setRgb(ds) : setDepth(ds); await app.refreshProjects()
      toast(`${kind === 'rgb' ? 'RGB' : 'Depth'} image uploaded (${ds.meta.width}×${ds.meta.height}, ${ds.meta.dtype})`, 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setUp('') }
  }
  const run = async () => {
    if (!rgb) return toast('Upload an RGB image first', 'err')
    setBusy(true); setSel(null)
    try {
      const j = await api.post(`/api/${cfg.module}/process`, { rgb_id: rgb.id, depth_id: depth?.id, params, calibration: calib })
      setJob(j); setCloud(null)
      if (j.status === 'succeeded') {
        toast(j.summary.headline, 'ok')
        if (j.result.depth) fetchCloud(`/api/jobs/${j.id}/cloud?view=depth`).then(setCloud).catch(() => undefined)
      } else toast(j.error, 'err')
      await app.refreshProjects()
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy(false) }
  }
  const sampleLoaded = (r: any) => { setRgb(r.datasets.rgb); setDepth(r.datasets.depth); if (r.sample.calibration) setCalib((c: any) => ({ ...c, ...r.sample.calibration })); setJob(null); setCloud(null) }

  useEffect(() => { if (!jobParam) return }, [jobParam])
  const images: StageImage[] = useMemo(() => {
    if (result) return [{ id: 'rgb', label: 'Original RGB', src: url(`/api/jobs/${job.id}/artifact/rgb`) }, ...(result.images.includes('depth') ? [{ id: 'depth', label: 'Depth map', src: url(`/api/jobs/${job.id}/artifact/depth`) }] : []),
      { id: 'processed', label: 'Processed (evidence)', src: url(`/api/jobs/${job.id}/artifact/processed`) }, { id: 'overlay', label: 'Annotated', src: url(`/api/jobs/${job.id}/artifact/overlay`) }]
    const l: StageImage[] = []
    if (rgb) l.push({ id: 'rgb', label: 'Original RGB', src: url(`/api/datasets/${rgb.id}/file`) })
    if (depth) l.push({ id: 'depth', label: 'Depth map', src: url(`/api/datasets/${depth.id}/thumbnail`) })
    return l
  }, [result, job, rgb, depth])
  const size = result ? { w: result.image.width, h: result.image.height } : rgb ? { w: rgb.meta.width, h: rgb.meta.height } : undefined
  const mk = useMemo(() => (result ? cfg.markers(result, sel) : { markers: [], polylines: [] }), [result, sel])

  return (
    <div>
      <PageHeader title={cfg.title} subtitle={cfg.subtitle} icon={cfg.icon}
        actions={result && <Tabs tabs={[{ id: 'image', label: <span className="flex items-center gap-1.5"><ImageIcon size={13} />Image</span> }, { id: '3d', label: <span className="flex items-center gap-1.5"><Boxes size={13} />3D coordinates</span>, disabled: !result.depth }]} value={view} onChange={setView} />} />
      <div className="grid gap-4 xl:grid-cols-[320px,minmax(0,1fr),380px] lg:grid-cols-[320px,minmax(0,1fr)]">
        {/* ------------------------------ inputs */}
        <div className="space-y-4">
          <Card title="1 · Input data" icon={<ScanLine size={15} className="text-brand-300" />}>
            <div className="space-y-2.5">
              <FileDrop label="Upload RGB image" hint="PNG · JPG · BMP · TIFF · WEBP" accept="image/*,.tif,.tiff" busy={up === 'rgb'} file={rgb?.name} onFile={f => upload(f, 'rgb')} />
              <FileDrop label="Upload depth image" hint="16-bit PNG / TIFF / .npy aligned to RGB" accept="image/*,.tif,.tiff,.npy" busy={up === 'depth'} file={depth?.name} onFile={f => upload(f, 'depth')} />
              {rgb && depth && (rgb.meta.width !== depth.meta.width || rgb.meta.height !== depth.meta.height) && <Callout kind="warn">RGB is {rgb.meta.width}×{rgb.meta.height} and depth is {depth.meta.width}×{depth.meta.height}. Same aspect ratio → depth is resized; otherwise processing is refused.</Callout>}
              {depth && depth.meta.dtype === 'uint8' && <Callout kind="warn">8-bit depth has very low precision; use 16-bit or float depth for metric coordinates.</Callout>}
              {!depth && rgb && <Callout kind="info">Without a depth image, detections are 2-D only (no spatial coordinates).</Callout>}
              <SamplePicker module={cfg.module} onLoaded={sampleLoaded} />
            </div>
          </Card>
          <Card title="2 · Camera & depth" pad={false}>
            <div className="px-4 pb-1"><Section title="Profile · registration · calibration JSON" defaultOpen={false}><CameraProfile calib={calib} setCalib={setCalib} /></Section>
              <Section title="Intrinsics · depth scale · working range" defaultOpen={false}>
              <ParamForm fields={CAMERA_FIELDS} values={calib} onChange={setCalib} />
              <p className="text-[11px] text-faint">Defaults come from Settings. fx = fy = 0 → intrinsics assumed from the field of view.</p></Section></div>
          </Card>
          <Card title="Working range & pixel footprint" pad={false}><div className="px-4 py-3"><FeasibilityPanel fx={result?.camera?.fx ?? (calib.fx > 0 ? calib.fx : ((rgb?.meta?.width ?? 1280) / 2) / Math.tan((calib.hfov_deg * Math.PI) / 360))} /></div></Card>
          <Card title="3 · Detection parameters" pad={false}>
            <div className="px-4 py-3 space-y-3"><ParamForm fields={cfg.fields} values={params} onChange={setParams} /><ConfigManager module={cfg.module} params={params} onLoad={p => setParams((c: any) => ({ ...c, ...p }))} /></div>
          </Card>
          <Btn variant="primary" className="w-full !py-2.5" busy={busy} icon={<Play size={15} />} onClick={run} disabled={!rgb}>{busy ? 'Detecting…' : 'Start detection'}</Btn>
          {job?.status === 'failed' && <Callout kind="bad" title="Processing failed">{job.error}</Callout>}
        </div>

        {/* ------------------------------ visual */}
        <div className="space-y-4 min-w-0">
          {view === 'image' || !result
            ? <Card pad><ImageStage images={images} size={size} height={560} overlay={result ? cfg.overlay(result, sel, setSel, job.review) : undefined} emptyText="Upload an RGB image (and depth) or load a sample to begin" /></Card>
            : <Card pad>
                <PointCloudViewer cloud={cloud} colorMode="rgb" frame="camera" pointSize={0.012} plan={null} overlays={{ walls: false, corners: false, ceiling: false, floor: false, grid: false }} markers={mk.markers} polylines={mk.polylines} highlightId={sel} height={560} />
                <p className="mt-2 text-[11px] text-faint">Back-projected RGB-D cloud with detections placed at their calculated 3D coordinates ({result.camera.frame}).</p>
              </Card>}
          <Table result={result} job={job} sel={sel} setSel={(id: string) => setSel(s => s === id ? null : id)} unit={unit} patchJob={(p: any) => setJob((j: any) => ({ ...j, ...p }))} />
        </div>

        {/* ------------------------------ results */}
        <div className="space-y-4 xl:col-span-1 lg:col-span-2 xl:block">
          {result ? <>
            <Card title="Results"><KV rows={cfg.summary(result)} />
              {result.alignment && <div className="mt-3"><Callout kind={result.alignment.status === 'possible_misalignment' ? 'warn' : 'info'} title={`RGB / depth alignment: ${result.alignment.status.replace('_', ' ')}`}>{result.alignment.estimated_shift_px ? `Estimated shift ${result.alignment.estimated_shift_px.join(', ')} px. ` : result.alignment.reason ? `${result.alignment.reason}. ` : ''}{result.alignment.note}</Callout></div>}
              <div className="mt-3 space-y-2">
                <KV dense rows={[['Camera frame', result.camera.frame], ['Intrinsics', result.camera.intrinsics_assumed ? <span className="text-warn">assumed</span> : <span className="text-ok">calibrated</span>], ['Valid depth', result.depth ? `${(result.depth.valid_fraction * 100).toFixed(0)}%` : 'n/a']]} />
              </div></Card>
            <Warnings items={result.warnings} />
            {cfg.inspector?.({ result, sel, job })}
            {cfg.extra?.({ job, result, params })}
            <Card><div className="space-y-3"><ExportBar jobId={job.id} module={cfg.module} /><ValidateLink jobId={job.id} /></div></Card>
          </> : <Card title="Results"><p className="text-mute text-[12px]">Run detection to see detected items, 3D coordinates, quality scores and export options here.</p></Card>}
        </div>
      </div>
    </div>
  )
}
