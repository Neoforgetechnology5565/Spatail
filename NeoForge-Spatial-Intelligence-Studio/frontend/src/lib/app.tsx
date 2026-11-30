import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, ApiError } from './api'
import type { Unit } from './units'

export interface Toast { id: number; kind: 'ok' | 'err' | 'info'; msg: string }
interface Ctx {
  settings: any; defaults: any; unit: Unit; saveSettings: (patch: any) => Promise<any>
  projects: any[]; project: any | null; setProjectId: (id: string) => void; refreshProjects: () => Promise<void>
  online: boolean; system: any | null; toasts: Toast[]; toast: (msg: string, kind?: Toast['kind']) => void; dismiss: (id: number) => void
  needKey: boolean; reload: () => void
}
const C = createContext<Ctx>(null as any)
export const useApp = () => useContext(C)

export function AppProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<any>(null)
  const [defaults, setDefaults] = useState<any>(null)
  const [projects, setProjects] = useState<any[]>([])
  const [projectId, setPid] = useState<string>(() => { try { return localStorage.getItem('nf_project') || '' } catch { return '' } })
  const [online, setOnline] = useState(true)
  const [needKey, setNeedKey] = useState(false)
  const [system, setSystem] = useState<any>(null)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [tick, setTick] = useState(0)

  const toast = useCallback((msg: string, kind: Toast['kind'] = 'info') => {
    const id = Date.now() + Math.random()
    setToasts(t => [...t.slice(-3), { id, kind, msg }])
    setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), kind === 'err' ? 7000 : 3500)
  }, [])
  const dismiss = useCallback((id: number) => setToasts(t => t.filter(x => x.id !== id)), [])

  const refreshProjects = useCallback(async () => { setProjects(await api.get('/api/projects')) }, [])

  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const s = await api.get('/api/settings')
        if (!alive) return
        setSettings(s.settings); setDefaults(s.defaults); setOnline(true); setNeedKey(false)
        setSystem(await api.get('/api/system')); await refreshProjects()
      } catch (e) {
        if (!alive) return
        if (e instanceof ApiError && e.status === 401) setNeedKey(true)
        else setOnline(false)
      }
    })()
    const t = setInterval(async () => { try { await api.get('/api/health'); setOnline(true) } catch { setOnline(false) } }, 15000)
    return () => { alive = false; clearInterval(t) }
  }, [tick, refreshProjects])

  const saveSettings = useCallback(async (patch: any) => {
    const r = await api.put('/api/settings', patch); setSettings(r.settings); return r
  }, [])
  const setProjectId = useCallback((id: string) => { setPid(id); try { localStorage.setItem('nf_project', id) } catch { /* ignore */ } }, [])
  const project = useMemo(() => projects.find(p => p.id === projectId) ?? null, [projects, projectId])
  const unit: Unit = (settings?.units as Unit) || 'm'

  const value: Ctx = { settings, defaults, unit, saveSettings, projects, project, setProjectId, refreshProjects, online, system, toasts, toast, dismiss, needKey, reload: () => setTick(t => t + 1) }
  return <C.Provider value={value}>{children}</C.Provider>
}

/** Resolve (and lazily create) the active project id used for uploads. */
export async function ensureProject(app: Ctx, module: string): Promise<string> {
  if (app.project) return app.project.id
  const p = await api.post('/api/projects', { name: 'Quick Session', module: 'general', description: 'Automatically created for ad-hoc work.' }).catch(async () => null)
  await app.refreshProjects()
  if (p) { app.setProjectId(p.id); return p.id }
  throw new Error('Could not create a project for module ' + module)
}
