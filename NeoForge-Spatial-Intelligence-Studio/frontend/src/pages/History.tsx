import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { GitCompare, History as HistoryIcon, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { ago } from '../lib/units'
import { Badge, Btn, Card, DataTable, Empty, Modal, PageHeader, Select } from '../components/ui'

export default function HistoryPage() {
  const app = useApp()
  const nav = useNavigate()
  const [jobs, setJobs] = useState<any[]>([])
  const [mod, setMod] = useState('')
  const [status, setStatus] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const [cmp, setCmp] = useState<any[] | null>(null)
  const load = () => api.get(`/api/jobs${mod ? `?module=${mod}` : ''}`).then(setJobs)
  useEffect(() => { load() }, [mod])  // eslint-disable-line
  const rows = useMemo(() => jobs.filter(j => !status || j.status === status), [jobs, status])
  const flat = (o: any, p = ''): Record<string, any> => Object.entries(o ?? {}).reduce((a: any, [k, v]) => (v && typeof v === 'object' && !Array.isArray(v) ? { ...a, ...flat(v, p + k + '.') } : { ...a, [p + k]: Array.isArray(v) ? JSON.stringify(v) : v }), {})
  return (
    <div>
      <PageHeader title="Processing History" icon={<HistoryIcon size={18} />} subtitle="Every processing run with its parameters. Select 2–4 runs of the same module to compare results and settings."
        actions={<><Select className="!w-40" value={mod} onChange={setMod} options={[{ v: '', l: 'All modules' }, { v: 'room', l: 'Room geometry' }, { v: 'joints', l: 'Drywall joints' }, { v: 'screws', l: 'Screw heads' }]} />
          <Select className="!w-36" value={status} onChange={setStatus} options={[{ v: '', l: 'Any status' }, { v: 'succeeded', l: 'Succeeded' }, { v: 'failed', l: 'Failed' }]} />
          <Btn icon={<GitCompare size={14} />} disabled={picked.length < 2} onClick={async () => setCmp(await api.get(`/api/compare?ids=${picked.join(',')}`))}>Compare ({picked.length})</Btn></>} />
      <Card pad={false}>
        {rows.length === 0 ? <Empty icon={<HistoryIcon size={30} />} title="No processing history">Run a module to see results listed here.</Empty> :
          <DataTable maxH="max-h-[72vh]" head={['', 'Module', 'Status', 'Result', 'Project', 'Duration', 'When', '']}>
            {rows.map(j => <tr key={j.id} className="hover:bg-raised/60">
              <td className="td"><input type="checkbox" className="accent-brand-500" disabled={j.status !== 'succeeded'} checked={picked.includes(j.id)} onChange={e => setPicked(p => e.target.checked ? [...p, j.id].slice(-4) : p.filter(x => x !== j.id))} /></td>
              <td className="td"><Badge tone="brand">{j.module}</Badge></td><td className="td"><Badge tone={j.status === 'succeeded' ? 'ok' : 'bad'}>{j.status}</Badge></td>
              <td className="td max-w-[380px] truncate" title={j.status === 'succeeded' ? j.summary?.headline : j.error}>{j.status === 'succeeded' ? j.summary?.headline : j.error}</td>
              <td className="td text-mute">{j.project_name}</td><td className="td num">{j.duration_s?.toFixed(1)} s</td><td className="td text-mute">{ago(j.created_at)}</td>
              <td className="td"><div className="flex gap-1.5"><Btn disabled={j.status !== 'succeeded'} onClick={() => { app.setProjectId(j.project_id); nav(`/${j.module}?job=${j.id}`) }}>Open</Btn>
                <Btn variant="danger" aria-label="Delete job" icon={<Trash2 size={13} />} onClick={async () => { if (window.confirm('Delete this job and its results?')) { await api.del(`/api/jobs/${j.id}`); setPicked(p => p.filter(x => x !== j.id)); load() } }} /></div></td></tr>)}
          </DataTable>}
      </Card>
      <Modal open={!!cmp} onClose={() => setCmp(null)} title="Compare processing results" wide>
        {cmp && (() => {
          const cols = cmp.map(c => ({ id: c.id, sum: flat(c.summary), par: flat(c.params), res: flat(c.result?.summary) }))
          const keys = (k: 'sum' | 'par' | 'res') => Array.from(new Set(cols.flatMap(c => Object.keys(c[k])))).filter(k2 => !k2.startsWith('_') && k2 !== 'headline')
          const table = (title: string, k: 'sum' | 'par' | 'res', diffOnly = false) => <div><h4 className="label mb-1.5">{title}</h4><DataTable maxH="max-h-64" head={['Quantity', ...cols.map(c => c.id.slice(-6))]}>
            {keys(k).filter(key => !diffOnly || new Set(cols.map(c => String(c[k][key]))).size > 1).map(key => <tr key={key}><td className="td text-mute">{key}</td>{cols.map(c => { const v = c[k][key]; return <td key={c.id} className="td num">{typeof v === 'number' ? +v.toFixed(4) : String(v ?? '—')}</td> })}</tr>)}</DataTable></div>
          return <div className="space-y-4">{table('Result summary', 'sum')}{table('Detailed metrics', 'res')}{table('Parameters that differ', 'par', true)}</div>
        })()}
      </Modal>
    </div>
  )
}
