import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { Boxes, Briefcase, Building2, FlaskConical, Camera, CircleDot, ClipboardCheck, FolderKanban, History, LayoutDashboard, Menu, PackageOpen, Ruler, Settings, X, CheckCircle2, AlertTriangle, XCircle, Info, KeyRound } from 'lucide-react'
import { useApp } from '../../lib/app'
import { Btn, cx } from '../ui'
import { api, setApiKey } from '../../lib/api'

export const Logo = ({ size = 28 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 32 32" aria-label="NeoForge">
    <defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#4f95ff" /><stop offset="1" stopColor="#22d3ee" /></linearGradient></defs>
    <path d="M16 3 28 9.5v13L16 29 4 22.5v-13z" fill="rgba(47,124,246,.12)" stroke="url(#lg)" strokeWidth="2" strokeLinejoin="round" />
    <path d="M16 3v26M4 9.5l24 13M28 9.5 4 22.5" stroke="url(#lg)" strokeWidth="1.1" opacity=".5" />
    <circle cx="16" cy="16" r="2.6" fill="url(#lg)" />
  </svg>
)

const NAV = [
  { to: '/', label: 'Overview Dashboard', icon: LayoutDashboard, end: true },
  { sep: 'Modules' },
  { to: '/room', label: 'Indoor Room Geometry', icon: Building2 },
  { to: '/joints', label: 'Drywall Joint Detection', icon: Ruler },
  { to: '/screws', label: 'Screw Head Detection', icon: CircleDot },
  { sep: 'Workspace' },
  { to: '/projects', label: 'Projects & Datasets', icon: FolderKanban },
  { to: '/history', label: 'Processing History', icon: History },
  { to: '/validation', label: 'Accuracy & Validation', icon: ClipboardCheck },
  { to: '/tests', label: 'Test Dashboard', icon: FlaskConical },
  { to: '/export', label: 'Export Center', icon: PackageOpen },
  { to: '/capabilities', label: 'Capabilities & Portfolio', icon: Briefcase },
  { to: '/settings', label: 'Settings', icon: Settings },
] as const

function Sidebar({ onNav }: { onNav?: () => void }) {
  const { online, system } = useApp()
  return (
    <aside className="flex h-full w-[248px] shrink-0 flex-col border-r border-line bg-surface/95">
      <div className="flex items-center gap-2.5 px-4 h-14 border-b border-line">
        <Logo />
        <div className="leading-tight"><div className="font-semibold tracking-tight">NeoForge</div><div className="text-[9.5px] uppercase tracking-[0.08em] text-cyan-300/80 whitespace-nowrap">Spatial Intelligence Studio</div></div>
      </div>
      <nav className="flex-1 overflow-y-auto px-2.5 py-3 space-y-0.5">
        {NAV.map((n, i) => 'sep' in n
          ? <div key={i} className="label px-2.5 pt-4 pb-1.5 !text-faint">{n.sep}</div>
          : <NavLink key={n.to} to={n.to} end={'end' in n ? n.end : false} onClick={onNav}
              className={({ isActive }) => cx('group flex items-center gap-2.5 rounded-md px-2.5 py-2 transition-colors', isActive ? 'bg-brand-500/15 text-brand-300 shadow-[inset_2px_0_0_#4f95ff]' : 'text-mute hover:bg-raised hover:text-ink')}>
              <n.icon size={16} className="shrink-0" /><span className="truncate">{n.label}</span>
            </NavLink>)}
      </nav>
      <div className="border-t border-line px-4 py-3 text-[11px] text-mute space-y-1">
        <div className="flex items-center gap-2"><span className={cx('h-2 w-2 rounded-full', online ? 'bg-ok shadow-[0_0_8px_#34d399]' : 'bg-bad')} />{online ? 'Local engine online' : 'Engine unreachable'}</div>
        <div className="text-faint">v{system?.version ?? '—'} · NeoForge Technology</div>
      </div>
    </aside>
  )
}

function ProjectSwitcher() {
  const { projects, project, setProjectId, toast, refreshProjects } = useApp()
  const nav = useNavigate()
  return (
    <div className="flex items-center gap-2">
      <FolderKanban size={15} className="text-mute hidden sm:block" />
      <select className="input !py-1 max-w-[220px]" value={project?.id ?? ''} aria-label="Active project"
        onChange={async e => {
          if (e.target.value === '__new') {
            const name = window.prompt('New project name')?.trim()
            if (name) { try { const p = await api.post('/api/projects', { name, module: 'general' }); await refreshProjects(); setProjectId(p.id); toast(`Project “${p.name}” created`, 'ok') } catch (er: any) { toast(er.message, 'err') } }
          } else if (e.target.value === '__all') nav('/projects')
          else setProjectId(e.target.value)
        }}>
        <option value="">Quick Session (auto)</option>
        {projects.filter(p => p.name !== 'Quick Session').map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
        <option value="__new">＋ New project…</option><option value="__all">Manage projects…</option>
      </select>
    </div>
  )
}

function Toasts() {
  const { toasts, dismiss } = useApp()
  const icon = { ok: <CheckCircle2 size={15} className="text-ok" />, err: <XCircle size={15} className="text-bad" />, info: <Info size={15} className="text-brand-300" /> }
  return <div className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 w-[min(380px,calc(100vw-2rem))]">
    {toasts.map(t => <div key={t.id} className="card flex items-start gap-2.5 px-3 py-2.5 animate-fade border-l-2" style={{ borderLeftColor: t.kind === 'ok' ? '#34d399' : t.kind === 'err' ? '#f87171' : '#4f95ff' }}>
      <span className="mt-0.5">{icon[t.kind]}</span><span className="flex-1 break-words">{t.msg}</span><button onClick={() => dismiss(t.id)} className="text-mute hover:text-ink"><X size={14} /></button></div>)}
  </div>
}

function KeyGate() {
  const { reload } = useApp()
  const [k, setK] = useState('')
  return <div className="min-h-screen grid place-items-center p-6"><div className="card p-6 w-full max-w-sm space-y-3"><div className="flex items-center gap-2"><Logo /><h1 className="font-semibold">Access key required</h1></div>
    <p className="text-mute">This NeoForge instance is protected by an access key (<code className="font-mono">NEOFORGE_API_KEY</code>).</p>
    <input className="input" type="password" placeholder="Access key" value={k} onChange={e => setK(e.target.value)} onKeyDown={e => e.key === 'Enter' && (setApiKey(k), reload())} />
    <Btn variant="primary" icon={<KeyRound size={14} />} onClick={() => { setApiKey(k); reload() }}>Unlock</Btn></div></div>
}

export default function Shell() {
  const { online, needKey, settings } = useApp()
  const [open, setOpen] = useState(false)
  if (needKey) return <KeyGate />
  return (
    <div className="flex h-screen overflow-hidden">
      <div className="hidden lg:block"><Sidebar /></div>
      {open && <div className="fixed inset-0 z-40 lg:hidden flex"><div className="shadow-2xl"><Sidebar onNav={() => setOpen(false)} /></div><div className="flex-1 bg-black/60" onClick={() => setOpen(false)} /></div>}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-line bg-surface/80 px-4 backdrop-blur">
          <div className="flex items-center gap-3 min-w-0">
            <button className="btn-ghost btn lg:hidden !p-1.5" onClick={() => setOpen(true)} aria-label="Menu"><Menu size={18} /></button>
            <div className="min-w-0 hidden md:block"><div className="font-semibold tracking-tight truncate">NeoForge Spatial Intelligence Studio</div>
              <div className="text-[11px] text-mute truncate">Advanced Point Cloud Processing, Spatial Computer Vision &amp; 3D Geometry Reconstruction</div></div>
          </div>
          <div className="flex items-center gap-3"><span className="hidden sm:inline-flex items-center gap-1.5 text-[11px] text-mute border border-line rounded-md px-2 py-1"><Boxes size={12} />Units: <b className="text-ink">{settings?.units ?? 'm'}</b></span><ProjectSwitcher /></div>
        </header>
        {!online && <div className="flex items-center gap-2 bg-bad/10 border-b border-bad/30 px-4 py-2 text-bad"><AlertTriangle size={14} />Cannot reach the local processing engine. Start it with Launch_NeoForge.sh and refresh.</div>}
        <main className="flex-1 overflow-y-auto"><div className="mx-auto max-w-[1700px] p-4 lg:p-5"><Outlet /></div></main>
      </div>
      <Toasts />
    </div>
  )
}
