import { useEffect, useState } from 'react'
import { Camera, Cog, Info, KeyRound, RotateCcw, Save } from 'lucide-react'
import { setApiKey, getApiKey } from '../lib/api'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import { CAMERA_FIELDS, EXTRINSIC_FIELDS, JOINT_FIELDS, ROOM_FIELDS, SCREW_FIELDS } from '../lib/schemas'
import { Badge, Btn, Callout, Card, KV, PageHeader, ParamForm, Select, Tabs, Toggle } from '../components/ui'

type Tab = 'general' | 'room' | 'camera' | 'joints' | 'screws' | 'about'

export default function SettingsPage() {
  const app = useApp()
  const [tab, setTab] = useState<Tab>('general')
  const [d, setD] = useState<any>(() => JSON.parse(JSON.stringify(app.settings)))
  const [storage, setStorage] = useState<string>(app.system?.storage_dir_configured ?? app.system?.storage_dir ?? '')
  const [key, setKey] = useState(getApiKey())
  useEffect(() => setD(JSON.parse(JSON.stringify(app.settings))), [app.settings])
  const save = async (patch: any) => { try { const r = await app.saveSettings(patch); app.toast(r.restart_required ? 'Saved. Restart NeoForge to use the new storage directory.' : 'Settings saved', 'ok') } catch (e: any) { app.toast(e.message, 'err') } }
  const sys = app.system
  return (
    <div className="max-w-5xl">
      <PageHeader title="Settings" icon={<Cog size={18} />} subtitle="Defaults used by every module. Individual runs can override them on the module pages."
        actions={<Tabs value={tab} onChange={setTab} tabs={[{ id: 'general', label: 'General' }, { id: 'room', label: 'Point cloud' }, { id: 'camera', label: 'Camera & depth' }, { id: 'joints', label: 'Joint detection' }, { id: 'screws', label: 'Screw detection' }, { id: 'about', label: 'Application' }]} />} />
      {tab === 'general' && <div className="grid gap-4 md:grid-cols-2">
        <Card title="Measurement units">
          <div className="space-y-3"><div className="grid grid-cols-[1fr,140px] items-center gap-2"><label className="text-mute">Display &amp; export unit</label><Select value={d.units} onChange={v => setD({ ...d, units: v })} options={[{ v: 'm', l: 'Metres (m)' }, { v: 'cm', l: 'Centimetres (cm)' }, { v: 'mm', l: 'Millimetres (mm)' }]} /></div>
            <p className="text-[11px] text-faint">Processing is always done in metres internally; this only affects display, DXF/SVG/CSV exports and reports.</p>
            <Btn variant="primary" icon={<Save size={14} />} onClick={() => save({ units: d.units })}>Save units</Btn></div>
        </Card>
        <Card title="Processing preferences">
          <div className="space-y-3"><div className="grid grid-cols-[1fr,auto] items-center gap-2"><label className="text-mute">Auto-open results after processing</label><Toggle checked={d.preferences.auto_open_results} onChange={v => setD({ ...d, preferences: { ...d.preferences, auto_open_results: v } })} /></div>
            <div className="grid grid-cols-[1fr,120px] items-center gap-2"><label className="text-mute">Max 3-D preview points</label><input className="input font-mono" type="number" min={5000} max={300000} step={5000} value={d.preferences.max_preview_points} onChange={e => setD({ ...d, preferences: { ...d.preferences, max_preview_points: +e.target.value } })} /></div>
            <Btn variant="primary" icon={<Save size={14} />} onClick={() => save({ preferences: d.preferences })}>Save preferences</Btn></div>
        </Card>
        <Card title="Local storage directory" className="md:col-span-2">
          <div className="space-y-2"><input className="input font-mono" value={storage} onChange={e => setStorage(e.target.value)} placeholder="/home/you/NeoForge_Data" />
            <p className="text-[11px] text-faint">Currently in use: <code className="font-mono text-mute">{sys?.storage_dir}</code>. Projects, datasets, intermediate files, results and exports are stored here. Changing it takes effect after restarting NeoForge (existing data is not moved automatically).</p>
            <Btn icon={<Save size={14} />} onClick={() => save({ storage_dir: storage })}>Save storage directory</Btn></div>
        </Card>
        <Card title="Access key (optional)" icon={<KeyRound size={15} className="text-brand-300" />} className="md:col-span-2">
          <div className="space-y-2"><p className="text-mute">NeoForge needs <b>no API keys, accounts or cloud services</b>. For shared machines you may protect the local API by starting it with <code className="font-mono">NEOFORGE_API_KEY=&lt;secret&gt;</code>. Enter that secret here so this browser can authenticate.</p>
            <div className="flex gap-2"><input className="input font-mono" type="password" value={key} onChange={e => setKey(e.target.value)} placeholder="not required" /><Btn onClick={() => { setApiKey(key); app.reload(); app.toast('Access key stored in this browser', 'ok') }}>Apply</Btn></div>
            <Badge tone={sys?.api_key_required ? 'warn' : 'ok'}>{sys?.api_key_required ? 'Server requires a key' : 'Server open (localhost only)'}</Badge></div>
        </Card>
      </div>}
      {tab === 'room' && <Card title="Point cloud processing defaults"><div className="max-w-xl space-y-3"><ParamForm showAdvanced fields={ROOM_FIELDS} values={d.room} onChange={v => setD({ ...d, room: v })} />
        <div className="flex gap-2"><Btn variant="primary" icon={<Save size={14} />} onClick={() => save({ room: d.room })}>Save</Btn><Btn icon={<RotateCcw size={14} />} onClick={() => setD({ ...d, room: app.defaults.room })}>Restore defaults</Btn></div></div></Card>}
      {tab === 'camera' && <div className="grid gap-4 md:grid-cols-2">
        <Card title="Camera intrinsics, depth scale" icon={<Camera size={15} className="text-brand-300" />}><div className="space-y-3"><ParamForm showAdvanced fields={CAMERA_FIELDS} values={d.camera} onChange={v => setD({ ...d, camera: v })} />
          <Callout kind="warn">Spatial accuracy depends on correct calibration. With fx = fy = 0, intrinsics are <b>assumed</b> from the field of view and results are flagged as such.</Callout></div></Card>
        <Card title="Camera extrinsics (camera → world)"><div className="space-y-3"><ParamForm showAdvanced fields={EXTRINSIC_FIELDS} values={d.camera} onChange={v => setD({ ...d, camera: v })} />
          <p className="text-[11px] text-faint">When non-zero, joint/screw coordinates are reported in the world frame: p_world = R(rz·ry·rx)·p_cam + t. Otherwise in the camera frame (X right, Y down, Z forward).</p>
          <div className="flex gap-2"><Btn variant="primary" icon={<Save size={14} />} onClick={() => save({ camera: d.camera })}>Save camera settings</Btn><Btn icon={<RotateCcw size={14} />} onClick={() => setD({ ...d, camera: app.defaults.camera })}>Restore defaults</Btn></div></div></Card></div>}
      {tab === 'joints' && <Card title="Joint detection defaults (preprocessing + thresholds)"><div className="max-w-xl space-y-3"><ParamForm showAdvanced fields={JOINT_FIELDS} values={d.joints} onChange={v => setD({ ...d, joints: v })} />
        <div className="flex gap-2"><Btn variant="primary" icon={<Save size={14} />} onClick={() => save({ joints: d.joints })}>Save</Btn><Btn icon={<RotateCcw size={14} />} onClick={() => setD({ ...d, joints: app.defaults.joints })}>Restore defaults</Btn></div></div></Card>}
      {tab === 'screws' && <Card title="Screw detection defaults"><div className="max-w-xl space-y-3"><ParamForm showAdvanced fields={SCREW_FIELDS} values={d.screws} onChange={v => setD({ ...d, screws: v })} />
        <div className="flex gap-2"><Btn variant="primary" icon={<Save size={14} />} onClick={() => save({ screws: d.screws })}>Save</Btn><Btn icon={<RotateCcw size={14} />} onClick={() => setD({ ...d, screws: app.defaults.screws })}>Restore defaults</Btn></div></div></Card>}
      {tab === 'about' && <div className="grid gap-4 md:grid-cols-2">
        <Card title="Application information" icon={<Info size={15} className="text-brand-300" />}>{sys && <KV rows={[['Product', sys.app], ['Vendor', sys.vendor], ['Version', sys.version], ['Python', sys.python], ['Platform', sys.platform], ['CPU cores', sys.cpu_count], ['Storage', <span className="font-mono text-[11px]">{sys.storage_dir}</span>]]} />}</Card>
        <Card title="Processing libraries">{sys && <KV rows={Object.entries(sys.libs).map(([k, v]) => [k, <span className={String(v).startsWith('unavail') ? 'text-warn' : ''}>{String(v)}</span>])} />}
          <p className="mt-3 text-[11px] text-faint">Everything runs locally; no data leaves this computer.</p></Card>
        <Card title="Factory reset" className="md:col-span-2"><div className="flex items-center justify-between gap-3"><p className="text-mute">Restore every default (units, thresholds, camera). Projects and data are not affected.</p><Btn variant="danger" icon={<RotateCcw size={14} />} onClick={async () => { if (window.confirm('Reset all settings to factory defaults?')) { const r = await api.post('/api/settings/reset'); await app.saveSettings(r.settings); app.toast('Settings reset', 'ok') } }}>Reset all settings</Btn></div></Card></div>}
    </div>
  )
}
