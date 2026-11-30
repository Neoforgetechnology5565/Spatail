import { useEffect, useState } from 'react'
import { Archive, Download, FolderOpen, PackageOpen, Trash2 } from 'lucide-react'
import { api, downloadExport } from '../lib/api'
import { useApp } from '../lib/app'
import { ago, bytes } from '../lib/units'
import { Badge, Btn, Callout, Card, DataTable, Empty, PageHeader, Select } from '../components/ui'
import { ExportBar } from '../components/module/common'

export default function ExportCenter() {
  const app = useApp()
  const [jobs, setJobs] = useState<any[]>([])
  const [jobId, setJobId] = useState('')
  const [files, setFiles] = useState<any[]>([])
  const [folder, setFolder] = useState('')
  const [filter, setFilter] = useState('')
  const load = () => api.get('/api/exports').then(setFiles)
  useEffect(() => { api.get('/api/jobs').then((l: any[]) => { const ok = l.filter(j => j.status === 'succeeded'); setJobs(ok); if (ok[0]) setJobId(ok[0].id) }); load(); api.get('/api/exports-folder').then(r => setFolder(r.path)) }, [])
  const job = jobs.find(j => j.id === jobId)
  useEffect(() => { const t = setInterval(load, 4000); return () => clearInterval(t) }, [])
  const shown = files.filter(f => !filter || f.module === filter || (filter === 'zip' && f.format === 'zip'))
  return (
    <div>
      <PageHeader title="Export Center" icon={<PackageOpen size={18} />} subtitle="Generate CAD floor plans, coordinate tables, annotated images, point-cloud results and reports in one place." />
      <div className="grid gap-4 xl:grid-cols-[400px,minmax(0,1fr)]">
        <div className="space-y-4">
          <Card title="Create export">
            {jobs.length === 0 ? <Empty title="Nothing to export yet">Run a module to generate exportable results.</Empty> : <div className="space-y-3">
              <div><label className="label">Processing result</label><Select className="mt-1" value={jobId} onChange={setJobId} options={jobs.map(j => ({ v: j.id, l: `${j.module} · ${j.summary?.headline ?? j.id}` }))} /></div>
              {job && <ExportBar jobId={job.id} module={job.module} />}
              <Callout kind="info">Files are named <code className="font-mono text-[11px]">NF_&lt;Type&gt;_&lt;Project&gt;_&lt;Job&gt;_&lt;timestamp&gt;.&lt;ext&gt;</code> and stored per project under <code className="font-mono text-[11px]">exports/&lt;job&gt;/</code>.</Callout></div>}
          </Card>
          <Card title="Project bundle" icon={<Archive size={15} className="text-brand-300" />}>
            <p className="mb-2 text-mute">One ZIP with DXF/CSV/JSON/PNG/report for every successful job in the active project.</p>
            <Btn className="w-full" disabled={!app.project} icon={<Archive size={14} />} onClick={async () => { try { const r = await api.post(`/api/projects/${app.project.id}/bundle`); await downloadExport(r.id, r.name); load(); app.toast('Bundle exported', 'ok') } catch (e: any) { app.toast(e.message, 'err') } }}>
              {app.project ? `Export “${app.project.name}”` : 'Select a project in the top bar'}</Btn>
          </Card>
        </div>
        <Card title={`Exported files (${shown.length})`} pad={false} actions={<><Select className="!w-36 !py-1" value={filter} onChange={setFilter} options={[{ v: '', l: 'All modules' }, { v: 'room', l: 'Room geometry' }, { v: 'joints', l: 'Joints' }, { v: 'screws', l: 'Screws' }, { v: 'zip', l: 'Bundles' }]} /></>}>
          {shown.length === 0 ? <Empty icon={<PackageOpen size={30} />} title="No exports yet" /> :
            <DataTable maxH="max-h-[68vh]" head={['File', 'Format', 'Project', 'Size', 'Created', '']}>{shown.map(f => <tr key={f.id} className="hover:bg-raised/60">
              <td className="td max-w-[360px] truncate font-mono text-[11.5px]" title={f.name}>{f.name}</td><td className="td"><Badge tone="cyan">{f.format}</Badge></td><td className="td text-mute">{f.project_name}</td><td className="td num">{bytes(f.size)}</td><td className="td text-mute">{ago(f.created_at)}</td>
              <td className="td"><div className="flex gap-1.5"><Btn icon={<Download size={13} />} onClick={() => downloadExport(f.id, f.name)}>Download</Btn><Btn variant="danger" aria-label="Delete" icon={<Trash2 size={13} />} onClick={async () => { await api.del(`/api/exports/${f.id}`); load() }} /></div></td></tr>)}</DataTable>}
          <div className="flex items-center gap-2 border-t border-line-soft px-4 py-2 text-[11px] text-faint"><FolderOpen size={13} />Local export folders live under <code className="font-mono text-mute">{folder}/&lt;project&gt;/exports</code></div>
        </Card>
      </div>
    </div>
  )
}
