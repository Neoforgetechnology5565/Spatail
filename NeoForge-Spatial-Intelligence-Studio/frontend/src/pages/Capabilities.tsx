import { Link } from 'react-router-dom'
import { Briefcase, CheckCircle2, ShieldAlert } from 'lucide-react'
import { Badge, Callout, Card, PageHeader } from '../components/ui'
import { capabilities, verifiedProjects } from '../lib/portfolio'

export default function Capabilities() {
  return (
    <div className="space-y-4 max-w-6xl">
      <PageHeader title="Technical Capabilities & Research Portfolio" icon={<Briefcase size={18} />} subtitle="What this product demonstrably does today — and, just as importantly, what it does not yet claim." />
      <Callout kind="info" title="Honesty statement">
        No previous client projects, deployments, testimonials or performance results are listed on this page because none have been supplied and verified by NeoForge Technology.
        Everything below is a <b>technical capability</b> or <b>engineering prototype</b> that you can run and inspect in this application. Verified references can be added in <code className="font-mono">frontend/src/lib/portfolio.ts</code>.
      </Callout>
      <Card title={`Verified project references (${verifiedProjects.length})`}>
        {verifiedProjects.length === 0 ? <p className="text-mute">None supplied. This list is intentionally empty and will only contain real, verifiable projects provided by NeoForge Technology.</p> :
          <ul className="space-y-2">{verifiedProjects.map(p => <li key={p.name} className="rounded-md border border-line-soft p-3"><div className="font-medium">{p.name} <span className="text-faint">· {p.year}</span></div><div className="text-mute">{p.scope}</div><div>{p.outcome}</div></li>)}</ul>}
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        {capabilities.map(c => (
          <Card key={c.id} title={c.title}>
            <div className="space-y-3">
              <p className="text-mute">{c.summary}</p>
              <div><div className="label mb-1 flex items-center gap-1.5"><CheckCircle2 size={12} className="text-ok" />Implemented in this product</div><ul className="list-disc space-y-1 pl-4 text-[12px] text-ink/90">{c.implemented.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
              <div><div className="label mb-1 flex items-center gap-1.5"><ShieldAlert size={12} className="text-warn" />Not claimed</div><ul className="list-disc space-y-1 pl-4 text-[12px] text-mute">{c.notClaimed.map((x, i) => <li key={i}>{x}</li>)}</ul></div>
              <div className="flex flex-wrap gap-1.5">{c.evidence.map(e => <Link key={e.label} to={e.to}><Badge tone="brand">{e.label} →</Badge></Link>)}</div>
            </div>
          </Card>))}
      </div>
    </div>
  )
}
