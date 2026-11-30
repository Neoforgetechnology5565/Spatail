import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Archive, Database, FolderKanban, FolderOpen, Pencil, Plus, Trash2 } from 'lucide-react'
import { api, downloadExport } from '../lib/api'
import { useApp } from '../lib/app'
import { ago, bytes } from '../lib/units'
import { Badge, Btn, Card, DataTable, Empty, Modal, PageHeader, Select, Spinner } from '../components/ui'

const MOD = [{ v: 'general', l: 'General (all modules)' }, { v: 'room', l: 'Indoor Room Geometry' }, { v: 'joints', l: 'Drywall Joint Detection' }, { v: 'screws', l: 'Screw Head Detection' }]

export default function Projects() {
  const app = useApp()
  const nav = useNavigate()
  const [create, setCreate] = useState(false)
  const [form, setForm] = useState({ name: '', module: 'general', description: '' })
  const [detail, setDetail] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const open = async (id: string) => { setDetail(await api.get(`/api/projects/${id}`)) }
  const del = async (p: any) => {
    if (!window.confirm(`Delete project “${p.name}” and ALL its datasets, results and exports? This cannot be undone.`)) return
    await api.del(`/api/projects/${p.id}`); if (app.project?.id === p.id) app.setProjectId(''); setDetail(null); await app.refreshProjects(); app.toast('Project deleted', 'ok')
  }
  return (
    <div>
      <PageHeader title="Projects & Datasets" icon={<FolderKanban size={18} />} subtitle="Everything is stored locally. Each project keeps datasets, intermediate files, results and exports in its own folder."
        actions={<Btn variant="primary" icon={<Plus size={14} />} onClick={() => setCreate(true)}>New project</Btn>} />
      <Card pad={false}>
        {app.projects.length === 0 ? <Empty icon={<FolderKanban size={30} />} title="No projects yet">Create a project, or simply upload data in a module — a “Quick Session” project is created automatically.</Empty> :
          <DataTable maxH="max-h-[70vh]" head={['Project', 'Module', 'Datasets', 'Jobs', 'Created', 'Updated', '']}>
            {app.projects.map(p => <tr key={p.id} className="hover:bg-raised/60">
              <td className="td"><button className="font-medium hover:text-brand-300" onClick={() => open(p.id)}>{p.name}</button>{app.project?.id === p.id && <Badge tone="brand"> active</Badge>}<div className="text-[11px] text-faint max-w-[340px] truncate">{p.description}</div></td>
              <td className="td"><Badge>{p.module}</Badge></td><td className="td num">{p.dataset_count}</td><td className="td num">{p.job_count}</td>
              <td className="td text-mute">{new Date(p.created_at * 1000).toLocaleDateString()}</td><td className="td text-mute">{ago(p.updated_at)}</td>
              <td className="td"><div className="flex justify-end gap-1.5"><Btn icon={<FolderOpen size={13} />} onClick={() => { app.setProjectId(p.id); open(p.id) }}>Open</Btn><Btn variant="danger" icon={<Trash2 size={13} />} onClick={() => del(p)} aria-label="Delete" /></div></td></tr>)}
          </DataTable>}
      </Card>

      <Modal open={create} onClose={() => setCreate(false)} title="New project">
        <form className="space-y-3" onSubmit={async e => { e.preventDefault(); if (!form.name.trim()) return; try { const p = await api.post('/api/projects', form); await app.refreshProjects(); app.setProjectId(p.id); setCreate(false); setForm({ name: '', module: 'general', description: '' }); app.toast(`Project “${p.name}” created and set active`, 'ok') } catch (er: any) { app.toast(er.message, 'err') } }}>
          <div><label className="label">Project name</label><input autoFocus className="input mt-1" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="e.g. Level 2 – East wing" /></div>
          <div><label className="label">Primary processing module</label><Select className="mt-1" value={form.module} onChange={v => setForm({ ...form, module: v })} options={MOD} /></div>
          <div><label className="label">Description</label><textarea className="input mt-1" rows={3} value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></div>
          <div className="flex justify-end gap-2"><Btn type="button" onClick={() => setCreate(false)}>Cancel</Btn><Btn variant="primary" type="submit">Create project</Btn></div>
        </form>
      </Modal>

      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail?.name ?? ''} wide>
        {detail ? <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <Btn icon={<Pencil size={13} />} onClick={async () => { const n = window.prompt('Rename project', detail.name)?.trim(); if (n) { await api.patch(`/api/projects/${detail.id}`, { name: n }); await app.refreshProjects(); open(detail.id) } }}>Rename</Btn>
            <Btn busy={busy} icon={<Archive size={13} />} onClick={async () => { setBusy(true); try { const r = await api.post(`/api/projects/${detail.id}/bundle`); await downloadExport(r.id, r.name); app.toast('Project bundle exported', 'ok') } catch (e: any) { app.toast(e.message, 'err') } finally { setBusy(false) } }}>Export all results (ZIP)</Btn>
            <Btn variant="danger" icon={<Trash2 size={13} />} onClick={() => del(detail)}>Delete project</Btn>
            <span className="text-[11px] text-faint ml-auto">Created {new Date(detail.created_at * 1000).toLocaleString()}</span>
          </div>
          <div><h4 className="label mb-2 flex items-center gap-1.5"><Database size={12} />Datasets ({detail.datasets.length})</h4>
            {detail.datasets.length === 0 ? <p className="text-mute">No datasets imported yet.</p> : <DataTable maxH="max-h-52" head={['Name', 'Kind', 'Size', 'Details', 'Imported', '']}>{detail.datasets.map((d: any) => <tr key={d.id}>
              <td className="td max-w-[240px] truncate" title={d.name}>{d.name}</td><td className="td"><Badge tone="cyan">{d.kind}</Badge></td><td className="td num">{bytes(d.size)}</td>
              <td className="td text-mute">{d.kind === 'pointcloud' ? `${d.meta.point_count?.toLocaleString()} pts` : d.meta.width ? `${d.meta.width}×${d.meta.height} ${d.meta.dtype}` : ''}</td><td className="td text-mute">{ago(d.created_at)}</td>
              <td className="td"><Btn variant="danger" className="!p-1" aria-label="Delete dataset" icon={<Trash2 size={12} />} onClick={async () => { await api.del(`/api/datasets/${d.id}`); open(detail.id); app.refreshProjects() }} /></td></tr>)}</DataTable>}</div>
          <div><h4 className="label mb-2">Processing results ({detail.jobs.length})</h4>
            {detail.jobs.length === 0 ? <p className="text-mute">No processing jobs yet.</p> : <DataTable maxH="max-h-52" head={['Module', 'Result', 'Duration', 'When', '']}>{detail.jobs.map((j: any) => <tr key={j.id} className="hover:bg-raised/60">
              <td className="td"><Badge tone={j.status === 'succeeded' ? 'ok' : 'bad'}>{j.module}</Badge></td><td className="td">{j.status === 'succeeded' ? j.summary?.headline : j.error}</td><td className="td num">{j.duration_s?.toFixed(1)} s</td><td className="td text-mute">{ago(j.created_at)}</td>
              <td className="td"><Btn disabled={j.status !== 'succeeded'} onClick={() => { app.setProjectId(detail.id); nav(`/${j.module}?job=${j.id}`) }}>Open</Btn></td></tr>)}</DataTable>}</div>
          <div><h4 className="label mb-2">Saved configurations</h4>{(detail.config?.saved_configs ?? []).length ? <div className="flex flex-wrap gap-2">{detail.config.saved_configs.map((c: any) => <Badge key={c.name + c.module} tone="brand">{c.module} · {c.name}</Badge>)}</div> : <p className="text-mute">None. Save parameter sets from any module page.</p>}</div>
        </div> : <Spinner />}
      </Modal>
    </div>
  )
}
