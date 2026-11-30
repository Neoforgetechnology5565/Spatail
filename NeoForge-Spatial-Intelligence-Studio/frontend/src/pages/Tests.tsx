import { Fragment, useEffect, useState } from 'react'
import { CheckCircle2, ChevronRight, FlaskConical, Play, XCircle } from 'lucide-react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { ago } from '../lib/units'
import { Badge, Btn, Callout, Card, DataTable, Empty, PageHeader, Select } from '../components/ui'

const CAT_TONE: Record<string, 'brand' | 'cyan' | 'ok' | 'warn'> = { software_functionality: 'brand', synthetic_simulation: 'warn', real_world_dataset: 'cyan', physical_validation: 'ok' }
const CAT_LABEL: Record<string, string> = { software_functionality: 'Software functionality', synthetic_simulation: 'Synthetic simulation', real_world_dataset: 'Real-world dataset', physical_validation: 'Physical validation' }

export default function Tests() {
  const { toast } = useApp()
  const [cat, setCat] = useState<any>(null)
  const [sum, setSum] = useState<any>(null)
  const [run, setRun] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const load = () => { api.get('/api/tests/summary').then(setSum); api.get('/api/tests/runs?limit=1').then((r: any[]) => setRun(r[0] ?? null)) }
  useEffect(() => { api.get('/api/tests/catalog').then(setCat); load() }, [])
  const exec = async () => { setBusy(true); try { const r = await api.post('/api/tests/run', { suite: 'room' }); setRun(r); load(); const p = r.results.filter((x: any) => x.status === 'passed').length; toast(`${p} of ${r.results.length} scenarios passed`, p === r.results.length ? 'ok' : 'err') } catch (e: any) { toast(e.message, 'err') } finally { setBusy(false) } }
  const res: any[] = run?.results ?? []
  return (
    <div className="space-y-4">
      <PageHeader title="Test Dashboard" icon={<FlaskConical size={18} />} subtitle="Reproducible automated tests. Each result is labelled with what kind of evidence it is — simulations never count as real-world accuracy."
        actions={<Btn variant="primary" busy={busy} icon={<Play size={14} />} onClick={exec}>Run Project 1 scenario suite</Btn>} />
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {[['software_functionality', 'Software functionality tests', sum?.software_functionality?.note, 'Run `pytest` in backend/ (52+ tests: algorithms, exports, schemas, API workflows).'],
          ['synthetic_simulation', 'Synthetic simulation tests', sum ? `${sum.synthetic_simulation.passed} / ${sum.synthetic_simulation.run} passed (last run)` : '…', 'Known geometry; checks correctness, not real-world accuracy.'],
          ['real_world_dataset', 'Real-world dataset tests', sum ? (sum.real_world_dataset.run ? `${sum.real_world_dataset.run} run` : 'none supplied yet') : '…', sum?.real_world_dataset?.note],
          ['physical_validation', 'Physical reference validation', sum ? `${sum.physical_validation.runs} validation(s)` : '…', 'Computed only from reference measurements you enter (Stage 2).']].map(([k, t, v, n]: any) => (
          <Card key={k}><div className="flex items-center justify-between"><span className="label">{t}</span><Badge tone={CAT_TONE[k]}>{CAT_LABEL[k]}</Badge></div><div className="mt-2 text-lg font-semibold">{k === 'software_functionality' ? 'Automated (pytest)' : v}</div><p className="mt-1 text-[11.5px] text-mute">{k === 'software_functionality' ? v : n}</p></Card>))}
      </div>
      <Callout kind="info" title="How to read this page">Passing synthetic scenarios shows the algorithm is geometrically correct under the simulated conditions (furniture, occlusion, missing floor, diagonal walls…). It does <b>not</b> demonstrate the ±20 mm target on real scans — that requires Stage 2 physical reference validation on your point clouds.</Callout>
      <Card title="Project 1 — Room geometry scenarios" pad={false} actions={run && <span className="text-[11px] text-mute">last run {ago(run.created_at)}</span>}>
        {res.length === 0 ? <Empty icon={<FlaskConical size={28} />} title="No test run yet">Press “Run Project 1 scenario suite” to execute all {cat?.scenarios?.length ?? ''} scenarios on freshly generated data.</Empty> :
          <DataTable maxH="max-h-[60vh]" head={['', 'Test', 'Dataset', 'Evidence type', 'Status', 'Detected / expected', 'Localisation error', 'Reliability', 'Limitations identified']}>
            {res.map(r => <Fragment key={r.id}>
              <tr className="hover:bg-raised/60 cursor-pointer" onClick={() => setOpen(open === r.id ? null : r.id)}>
                <td className="td"><ChevronRight size={14} className={`transition-transform ${open === r.id ? 'rotate-90' : ''}`} /></td>
                <td className="td font-medium">{r.title}</td><td className="td text-mute max-w-[200px] truncate" title={r.dataset}>{r.dataset}</td>
                <td className="td"><Badge tone={CAT_TONE[r.kind]}>{CAT_LABEL[r.kind]}</Badge></td>
                <td className="td">{r.status === 'passed' ? <span className="inline-flex items-center gap-1 text-ok"><CheckCircle2 size={14} />passed</span> : <span className="inline-flex items-center gap-1 text-bad"><XCircle size={14} />failed</span>}</td>
                <td className="td num">{r.detected ? `${r.detected.walls}/${r.expected.walls} walls · ${r.detected.corners}/${r.expected.corners} corners` : '—'}</td>
                <td className="td num">{r.localization_error_mm != null ? `${r.localization_error_mm.toFixed(1)} mm (≤ ${r.expected.tolerance_mm})` : '—'}</td>
                <td className="td">{r.reliability ? <Badge tone={r.reliability.level === 'high' ? 'ok' : r.reliability.level === 'moderate' ? 'warn' : 'bad'}>{r.reliability.level}</Badge> : '—'}</td>
                <td className="td text-mute max-w-[320px] truncate" title={(r.limitations ?? []).join(' | ')}>{(r.limitations ?? []).length ? r.limitations[0] : 'none flagged'}</td></tr>
              {open === r.id && <tr><td className="td bg-surface/60" colSpan={9}><div className="grid gap-1 py-1 md:grid-cols-2">{r.checks.map((c: any, i: number) => <div key={i} className="flex items-start gap-2 text-[12px]">{c.passed ? <CheckCircle2 size={13} className="mt-0.5 text-ok shrink-0" /> : <XCircle size={13} className="mt-0.5 text-bad shrink-0" />}<span>{c.name}{c.detail && <span className="text-faint"> — {c.detail}</span>}</span></div>)}</div><p className="pb-1 text-[11px] text-faint">{r.description}</p></td></tr>}
            </Fragment>)}
          </DataTable>}
      </Card>
      <Card title="Projects 2 & 3 — joint and screw evaluation"><p className="text-mute">Precision / recall / F1 / localisation-error scenario suites for drywall joints and screw heads are part of the next milestone (see roadmap in the documentation). Until then, only the bundled sample validations and pytest checks exist for those modules.</p></Card>
    </div>
  )
}
