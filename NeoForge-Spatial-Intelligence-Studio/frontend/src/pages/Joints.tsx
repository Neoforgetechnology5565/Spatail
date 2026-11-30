import { Ruler } from 'lucide-react'
import { ConfidenceBar, Card, DataTable, Badge } from '../components/ui'
import RgbdWorkspace, { type RgbdConfig } from '../components/module/RgbdWorkspace'
import { JOINT_FIELDS } from '../lib/schemas'
import { len, fmt } from '../lib/units'
import { url } from '../lib/api'
import { CropView } from '../components/module/common'
import { KV } from '../components/ui'

const cfg: RgbdConfig = {
  module: 'joints', title: 'Drywall Joint Detection', icon: <Ruler size={18} />, fields: JOINT_FIELDS,
  subtitle: 'Detect vertical and horizontal drywall joints in RGB-D images and compute their calibrated 3D coordinates.',
  items: r => r.joints,
  inspector: ({ result, sel, job }) => {
    const j = [...result.joints, ...(result.uncertain_joints ?? [])].find((x: any) => x.id === sel)
    if (!j) return <Card title="Joint inspection"><p className="text-mute text-[12px]">Click a joint in the image or table to inspect its evidence and 3D coordinates.</p></Card>
    const f = (v: any, d = 3) => (v == null ? '—' : Number(v).toFixed(d))
    return (
      <Card title={`Inspect ${j.id}`} actions={<Badge tone={j.status === 'uncertain' ? 'warn' : 'ok'}>{j.status}</Badge>}>
        <div className="space-y-3">
          <CropView src={url(`/api/jobs/${job.id}/artifact/rgb`)} w={result.image.width} h={result.image.height} cx={j.pixel_x} cy={j.pixel_y} zoom={4} />
          <KV dense rows={[['Orientation', `${j.orientation} (tilt ${f(j.tilt_deg, 2)}° from axis)`], ['Centre pixel', `${f(j.pixel_x, 1)}, ${f(j.pixel_y, 1)}`], ['Start px', j.start_px.map((v: number) => v.toFixed(0)).join(', ')], ['End px', j.end_px.map((v: number) => v.toFixed(0)).join(', ')],
            ['3D centre (m)', j.coordinate_valid ? `${f(j.spatial_x)}, ${f(j.spatial_y)}, ${f(j.spatial_z)}` : 'no valid depth'], ['3D start (m)', j.start_3d ? j.start_3d.map((v: number) => v.toFixed(3)).join(', ') : '—'], ['3D end (m)', j.end_3d ? j.end_3d.map((v: number) => v.toFixed(3)).join(', ') : '—'],
            ['Length', j.length_m != null ? `${f(j.length_m)} m` : '—'], ['Valid depth along joint', `${(j.valid_depth_fraction * 100).toFixed(0)}% (${j.depth_samples_valid} samples)`],
            ['Edge coverage', `${(j.cues?.coverage * 100).toFixed(0)}%`], ['RGB contrast (z)', f(j.cues?.rgb_contrast_z, 1)], ['Depth ridge', j.cues?.depth_ridge_mm != null ? `${j.cues.depth_ridge_mm} mm` : 'none measured'], ['Quality score', f(j.confidence, 2)]]} />
          <p className="text-[11.5px] text-mute">{j.basis}</p>
        </div>
      </Card>)
  },
  summary: r => [['Joints detected', r.summary.joints], ['Uncertain observations', r.summary.uncertain ?? 0], ['Vertical / horizontal', `${r.summary.vertical} / ${r.summary.horizontal}`], ['With valid 3D coordinates', `${r.summary.with_valid_3d} / ${r.summary.joints}`], ['Mean quality score', r.summary.mean_quality_score ?? '—']],
  overlay: (r, sel, onSelect) => ({ unit }) => <>{(r.uncertain_joints ?? []).map((j: any) => <line key={j.id} x1={j.start_px[0]} y1={j.start_px[1]} x2={j.end_px[0]} y2={j.end_px[1]} stroke="#9ca3af" strokeWidth={unit * 1.2} strokeDasharray={`${unit * 8} ${unit * 6}`} onClick={() => onSelect(j.id)} style={{ pointerEvents: 'all', cursor: 'pointer' }} />)}{r.joints.map((j: any) => {
    const col = j.orientation === 'vertical' ? '#ffdc28' : '#28a0ff', hi = sel === j.id
    return <g key={j.id} onClick={() => onSelect(j.id)} className="cursor-pointer" style={{ pointerEvents: 'all' }}>
      <line x1={j.start_px[0]} y1={j.start_px[1]} x2={j.end_px[0]} y2={j.end_px[1]} stroke="transparent" strokeWidth={unit * 14} />
      <line x1={j.start_px[0]} y1={j.start_px[1]} x2={j.end_px[0]} y2={j.end_px[1]} stroke={col} strokeWidth={unit * (hi ? 4 : 2)} opacity={hi ? 1 : 0.85} />
      {j.samples_3d.filter((_: any, i: number) => i % 3 === 0).map((s: number[], i: number) => <circle key={i} cx={s[0]} cy={s[1]} r={unit * 2.2} fill="#50ff78" />)}
      <circle cx={j.pixel_x} cy={j.pixel_y} r={unit * 5} fill="none" stroke="#fff" strokeWidth={unit * 1.5} />
      <text x={j.pixel_x + unit * 9} y={j.pixel_y - unit * 7} fontSize={unit * 15} fill={col} stroke="#000" strokeWidth={unit * 3} paintOrder="stroke" fontFamily="ui-monospace,monospace">{j.id}</text>
    </g>
  })}</>,
  markers: (r, sel) => ({
    markers: r.joints.filter((j: any) => j.coordinate_valid).map((j: any) => ({ id: j.id, pos: [j.spatial_x, j.spatial_y, j.spatial_z], label: j.id, color: j.orientation === 'vertical' ? '#ffdc28' : '#28a0ff' })),
    polylines: r.joints.filter((j: any) => j.coordinate_valid).map((j: any) => ({ id: j.id, pts: [j.start_3d, j.end_3d], color: j.orientation === 'vertical' ? '#ffdc28' : '#28a0ff' })),
  }),
  table: ({ result, sel, setSel, unit }) => (
    <Card title={`Detected joints${result ? ` (${result.joints.length})` : ''}`} pad={false}>
      {!result ? <p className="p-4 text-mute text-[12px]">No results yet.</p> :
        <DataTable maxH="max-h-80" head={['ID', 'Type', 'Pixel (x, y)', `X (${unit})`, `Y (${unit})`, `Z (${unit})`, 'Angle', `Len (${unit})`, 'Quality']}>
          {result.joints.map((j: any) => (
            <tr key={j.id} onClick={() => setSel(j.id)} className={`cursor-pointer hover:bg-raised/60 ${sel === j.id ? 'bg-brand-500/10' : ''}`}>
              <td className="td font-mono text-cyan-300">{j.id}</td>
              <td className="td"><Badge tone={j.orientation === 'vertical' ? 'warn' : 'brand'}>{j.orientation}</Badge></td>
              <td className="td num">{fmt(j.pixel_x, 0)}, {fmt(j.pixel_y, 0)}</td>
              <td className="td num">{j.coordinate_valid ? len(j.spatial_x, unit, false) : '—'}</td><td className="td num">{j.coordinate_valid ? len(j.spatial_y, unit, false) : '—'}</td><td className="td num">{j.coordinate_valid ? len(j.spatial_z, unit, false) : '—'}</td>
              <td className="td num">{fmt(j.angle_deg, 1)}</td><td className="td num">{j.length_m != null ? len(j.length_m, unit, false) : '—'}</td>
              <td className="td"><ConfidenceBar v={j.confidence} /></td>
            </tr>))}
          {!result.joints.length && <tr><td className="td text-mute" colSpan={9}>No joints passed the quality threshold.</td></tr>}
        </DataTable>}
      {result && (result.uncertain_joints ?? []).length > 0 && <div className="border-t border-line-soft"><div className="px-4 pt-2 label flex items-center gap-2">Uncertain observations <Badge tone="warn">not confirmed joints</Badge></div>
        <DataTable maxH="max-h-40" head={['ID', 'Type', 'Pixel (x, y)', 'Evidence score']}>{result.uncertain_joints.map((j: any) => <tr key={j.id} onClick={() => setSel(j.id)} className={`cursor-pointer hover:bg-raised/60 ${sel === j.id ? 'bg-brand-500/10' : ''}`}><td className="td font-mono text-faint">{j.id}</td><td className="td"><Badge>{j.orientation}</Badge></td><td className="td num">{fmt(j.pixel_x, 0)}, {fmt(j.pixel_y, 0)}</td><td className="td"><ConfidenceBar v={j.confidence} /></td></tr>)}</DataTable>
        <p className="px-4 pb-2 text-[11px] text-faint">Weak evidence below the detection threshold. It is shown for review only and is never counted or exported as a detected joint.</p></div>}
      {result && <p className="px-4 py-2 text-[11px] text-faint border-t border-line-soft">Quality score is a heuristic combining edge coverage, contrast and length — not a probability or measured accuracy. Validate with reference coordinates in the Accuracy &amp; Validation center.</p>}
    </Card>),
}
export default function Joints() { return <RgbdWorkspace cfg={cfg} /> }
