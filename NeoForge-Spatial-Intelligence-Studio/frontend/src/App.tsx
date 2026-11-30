import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import Shell from './components/layout/Shell'
import { Spinner } from './components/ui'
import { useApp } from './lib/app'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const Room = lazy(() => import('./pages/Room'))
const Joints = lazy(() => import('./pages/Joints'))
const Screws = lazy(() => import('./pages/Screws'))
const Projects = lazy(() => import('./pages/Projects'))
const HistoryPage = lazy(() => import('./pages/History'))
const Validation = lazy(() => import('./pages/Validation'))
const ExportCenter = lazy(() => import('./pages/ExportCenter'))
const Capabilities = lazy(() => import('./pages/Capabilities'))
const Tests = lazy(() => import('./pages/Tests'))
const SettingsPage = lazy(() => import('./pages/Settings'))

export default function App() {
  const { settings, needKey, online } = useApp()
  if (!settings && !needKey && !online) return <div className="min-h-screen grid place-items-center p-6"><div className="card p-6 max-w-md space-y-2"><h1 className="font-semibold text-[15px]">Local engine not running</h1><p className="text-mute">NeoForge could not reach its processing engine on this computer. Start it with <code className="font-mono text-cyan-300">Launch_NeoForge.sh</code> (or <code className="font-mono text-cyan-300">python -m neoforge</code>) and reload this page.</p><button className="btn btn-primary" onClick={() => location.reload()}>Retry</button></div></div>
  if (!settings && !needKey) return <div className="min-h-screen grid place-items-center"><Spinner label="Connecting to the local engine…" /></div>
  return (
    <Suspense fallback={<div className="p-10"><Spinner label="Loading…" /></div>}>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Dashboard />} />
          <Route path="room" element={<Room />} />
          <Route path="joints" element={<Joints />} />
          <Route path="screws" element={<Screws />} />
          <Route path="projects" element={<Projects />} />
          <Route path="history" element={<HistoryPage />} />
          <Route path="validation" element={<Validation />} />
          <Route path="export" element={<ExportCenter />} />
          <Route path="capabilities" element={<Capabilities />} />
          <Route path="tests" element={<Tests />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<Dashboard />} />
        </Route>
      </Routes>
    </Suspense>
  )
}
