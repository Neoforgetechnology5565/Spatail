import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Activity, ArrowRight, Boxes, Building2, CheckCircle2, CircleDot, FolderKanban, Gauge, Image as ImageIcon, LayoutDashboard, Ruler, Target } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { ago } from '../lib/units'
import { Badge, Card, DataTable, Empty, PageHeader, Spinner, Stat } from '../components/ui'

export const MODULES = {
  room: { to: '/room', title: 'Indoor Room Geometry', icon: Building2, color: '#4f95ff', text: 'Raw XYZ point cloud → walls, corners, ceiling and a dimensioned CAD floor plan (DXF / SVG / PNG / CSV).' },
  joints: { to: '/joints', title: 'Drywall Joint Detection', icon: Ruler, color: '#22d3ee', text: 'RGB + depth → vertical / horizontal drywall joints with calibrated 3D coordinates, length and orientation.' },
  screws: { to: '/screws', title: 'Screw Head Detection', icon: CircleDot, color: '#a78bfa', text: 'RGB + depth → screw-head centres (incl. partial heads) with depth and 3D coordinates; optional trainable ML.' },
} as const

export default function Dashboard() {
  const { projects, refreshProjects } = useApp()
  const nav = useNavigate()
  const [s, setS] = useState<any>(null)
  useEffect(() => { api.get('/api/stats').then(setS); refreshProjects() }, [])  // eslint-disable-line
  if (!s) return <Spinner label="Loading dashboard…" />
  const rate = s.jobs_total ? `${Math.round((s.jobs_succeeded / s.jobs_total) * 100)}% success rate` : 'No jobs yet'
  return (
    <div className="space-y-4">
      <PageHeader title="Overview Dashboard" icon={<LayoutDashboard size={18} />} subtitle="Local, offline engineering workstation for LiDAR, point-cloud and RGB-D analysis." />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Stat label="Projects" value={s.projects} icon={<FolderKanban size={16} />} sub={`${s.recent_projects.length ? 'Last: ' + s.recent_projects[0].name : 'Create your first project'}`} />
        <Stat label="Point clouds analysed" value={s.point_clouds} icon={<Boxes size={16} />} accent="bg-brand-500" sub="Room geometry jobs" />
        <Stat label="Images processed" value={s.images_processed} icon={<ImageIcon size={16} />} accent="bg-cyan-400" sub="RGB + depth images" />
        <Stat label="Successful jobs" value={`${s.jobs_succeeded}`} icon={<CheckCircle2 size={16} />} accent="bg-ok" sub={`${s.jobs_failed} failed · ${rate}`} />
        <Stat label="Measured accuracy" value={s.accuracy.length ? `${s.validated_runs} run${s.validated_runs > 1 ? 's' : ''}` : 'Not measured'} icon={<Target size={16} />} accent="bg-violet-400"
          sub={s.accuracy.length ? `Latest: ${s.accuracy[0].module} ${s.accuracy[0].metric} ${s.accuracy[0].value}` : 'Needs reference measurements'} />
      </div>
      <div className="grid gap-3 lg:grid-cols-3">
        {(Object.keys(MODULES) as (keyof typeof MODULES)[]).map(k => { const m = MODULES[k]; return (
          <Link key={k} to={m.to} className="card group p-4 hover:border-brand-500/50 transition-colors animate-fade relative overflow-hidden">
            <div className="absolute inset-x-0 top-0 h-px" style={{ background: `linear-gradient(90deg,transparent,${m.color},transparent)` }} />
            <div className="flex items-start justify-between"><div className="grid h-10 w-10 place-items-center rounded-lg border" style={{ borderColor: m.color + '55', background: m.color + '18', color: m.color }}><m.icon size={20} /></div>
              <Badge tone="neutral">{s.by_module[k]} job{s.by_module[k] === 1 ? '' : 's'}</Badge></div>
            <h3 className="mt-3 font-semibold text-[14px]">{m.title}</h3><p className="mt-1 text-mute text-[12px] leading-5">{m.text}</p>
            <div className="mt-3 flex items-center gap-1 text-brand-300 text-[12px] font-medium">Open workspace <ArrowRight size={13} className="transition-transform group-hover:translate-x-1" /></div>
          </Link>) })}
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.6fr),minmax(0,1fr)]">
        <Card title="Processing activity" icon={<Activity size={15} className="text-brand-300" />} actions={<span className="text-[11px] text-mute">jobs per day · last 30 days with activity</span>}>
          {s.activity.length === 0 ? <Empty icon={<Activity size={28} />} title="No processing activity yet">Run any module — or load a bundled sample dataset inside a module — to see activity here.</Empty> :
            <div className="h-64"><ResponsiveContainer><BarChart data={s.activity} margin={{ left: -18, right: 6, top: 6 }}>
              <CartesianGrid stroke="#1c2433" vertical={false} /><XAxis dataKey="date" tick={{ fill: '#8794a8', fontSize: 11 }} tickLine={false} axisLine={{ stroke: '#242c3a' }} />
              <YAxis allowDecimals={false} tick={{ fill: '#8794a8', fontSize: 11 }} tickLine={false} axisLine={false} />
              <Tooltip cursor={{ fill: 'rgba(79,149,255,.07)' }} contentStyle={{ background: '#141922', border: '1px solid #242c3a', borderRadius: 8, fontSize: 12 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="room" name="Room geometry" stackId="a" fill={MODULES.room.color} /><Bar dataKey="joints" name="Joints" stackId="a" fill={MODULES.joints.color} /><Bar dataKey="screws" name="Screws" stackId="a" fill={MODULES.screws.color} radius={[3, 3, 0, 0]} />
            </BarChart></ResponsiveContainer></div>}
        </Card>
        <Card title="Measured accuracy" icon={<Gauge size={15} className="text-violet-300" />}>
          {s.accuracy.length === 0 ? <Empty icon={<Target size={26} />} title="No validation data yet">Accuracy is only reported from your reference measurements. Open <Link to="/validation" className="text-brand-300 underline">Accuracy &amp; Validation</Link> to compare results with physical measurements.</Empty> :
            <ul className="divide-y divide-line-soft">{s.accuracy.slice(0, 6).map((a: any, i: number) => <li key={i} className="flex items-center justify-between py-2"><span className="capitalize">{a.module}<span className="text-mute"> · {a.metric}</span></span><span className="font-mono tabular-nums font-semibold">{a.value}{a.metric.includes('%') ? ' %' : ''}<span className="text-faint text-[11px]"> n={a.n}</span></span></li>)}</ul>}
        </Card>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Recent projects" pad={false} actions={<Link to="/projects" className="text-[12px] text-brand-300 hover:underline">All projects</Link>}>
          {projects.length === 0 ? <Empty icon={<FolderKanban size={26} />} title="No projects yet">Projects are created automatically when you upload data, or manage them under Projects &amp; Datasets.</Empty> :
            <DataTable maxH="max-h-72" head={['Project', 'Datasets', 'Jobs', 'Updated']}>{projects.slice(0, 6).map(p => <tr key={p.id} className="hover:bg-raised/60 cursor-pointer" onClick={() => nav('/projects')}><td className="td font-medium">{p.name}</td><td className="td num">{p.dataset_count}</td><td className="td num">{p.job_count}</td><td className="td text-mute">{ago(p.updated_at)}</td></tr>)}</DataTable>}
        </Card>
        <Card title="Recent jobs" pad={false} actions={<Link to="/history" className="text-[12px] text-brand-300 hover:underline">Full history</Link>}>
          {s.recent_jobs.length === 0 ? <Empty title="No jobs yet" /> :
            <DataTable maxH="max-h-72" head={['Module', 'Result', 'Project', 'When']}>{s.recent_jobs.map((j: any) => <tr key={j.id} className="hover:bg-raised/60 cursor-pointer" onClick={() => nav(`/${j.module}?job=${j.id}`)}>
              <td className="td"><Badge tone={j.status === 'succeeded' ? 'ok' : 'bad'}>{j.module}</Badge></td><td className="td max-w-[260px] truncate" title={j.summary?.headline}>{j.status === 'succeeded' ? j.summary?.headline : 'failed'}</td><td className="td text-mute">{j.project_name}</td><td className="td text-mute">{ago(j.created_at)}</td></tr>)}</DataTable>}
        </Card>
      </div>
    </div>
  )
}
