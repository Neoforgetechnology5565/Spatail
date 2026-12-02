import { Suspense, useEffect, useMemo, useRef } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { Html, Line, OrbitControls } from '@react-three/drei'
import * as THREE from 'three'
import type { CloudData } from '../../lib/api'

export const WALL_PALETTE = ['#38bdf8', '#fb923c', '#a78bfa', '#34d399', '#f472b6', '#facc15', '#60a5fa', '#f87171', '#2dd4bf', '#a3e635']
export const labelColor = (l: number): string => l === 0 ? '#6e7682' : l === 1 ? '#4a5568' : l === 2 ? '#94a3b8' : l === 3 ? '#d97706' : WALL_PALETTE[(l - 10 - 1) % WALL_PALETTE.length]
const hex = (c: string) => { const n = parseInt(c.slice(1), 16); return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255] }

export type ColorMode = 'rgb' | 'height' | 'label'
export interface Overlays { walls: boolean; corners: boolean; ceiling: boolean; floor: boolean; grid: boolean }
export interface Marker { pos: [number, number, number]; label?: string; color?: string; id?: string }
export interface Poly { pts: [number, number, number][]; color: string; id?: string }
export type ViewCmd = { type: 'reset' | 'top' | 'front' | 'iso'; n: number }
type P3 = [number, number, number]

const T = (frame: 'plan' | 'camera', p: P3): P3 => (frame === 'plan' ? p : [p[0], -p[1], -p[2]])

function ramp(t: number): [number, number, number] {  // blue → cyan → green → yellow → orange
  const stops = [[0.12, 0.3, 0.9], [0.1, 0.8, 0.9], [0.35, 0.9, 0.5], [0.98, 0.85, 0.25], [0.98, 0.5, 0.2]]
  const x = Math.min(0.9999, Math.max(0, t)) * (stops.length - 1), i = Math.floor(x), f = x - i
  return [0, 1, 2].map(k => stops[i][k] * (1 - f) + stops[i + 1][k] * f) as [number, number, number]
}

function Scene(p: ViewerProps & { bounds: { c: THREE.Vector3; r: number } }) {
  const { cloud, colorMode, frame, pointSize, plan, overlays, markers, polylines, highlightId, bounds } = p
  const geo = useMemo(() => {
    if (!cloud) return null
    const n = cloud.count, pos = new Float32Array(n * 3), col = new Float32Array(n * 3)
    let zmin = Infinity, zmax = -Infinity
    for (let i = 0; i < n; i++) {
      const q = T(frame, [cloud.positions[3 * i], cloud.positions[3 * i + 1], cloud.positions[3 * i + 2]])
      pos[3 * i] = q[0]; pos[3 * i + 1] = q[1]; pos[3 * i + 2] = q[2]
      const h = frame === 'plan' ? q[2] : q[1]; if (h < zmin) zmin = h; if (h > zmax) zmax = h
    }
    const lc: Record<number, number[]> = {}
    for (let i = 0; i < n; i++) {
      let c: number[]
      if (colorMode === 'rgb' && cloud.colors) c = [cloud.colors[3 * i] / 255, cloud.colors[3 * i + 1] / 255, cloud.colors[3 * i + 2] / 255]
      else if (colorMode === 'label' && cloud.labels) { const l = cloud.labels[i]; c = lc[l] ??= hex(labelColor(l)) }
      else c = ramp(((frame === 'plan' ? pos[3 * i + 2] : pos[3 * i + 1]) - zmin) / Math.max(zmax - zmin, 1e-6))
      col[3 * i] = c[0]; col[3 * i + 1] = c[1]; col[3 * i + 2] = c[2]
    }
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('color', new THREE.BufferAttribute(col, 3))
    return g
  }, [cloud, colorMode, frame])

  const rooms: any[] = plan?.rooms ?? [], H: number = plan?.ceiling_height ?? 0
  const sr = bounds.r * 0.012
  return (
    <>
      <ambientLight intensity={0.8} />
      {geo && <points geometry={geo}><pointsMaterial size={pointSize} sizeAttenuation vertexColors transparent opacity={0.95} depthWrite={false} /></points>}
      {overlays.grid && frame === 'plan' && <gridHelper args={[Math.ceil(bounds.r * 3), Math.ceil(bounds.r * 3), '#2b3a55', '#1b2536']} position={[bounds.c.x, bounds.c.y, 0]} rotation={[Math.PI / 2, 0, 0]} />}
      <axesHelper args={[bounds.r * 0.25]} />
      {rooms.map((room: any) => {
        const poly: number[][] = room.polygon
        const shape = new THREE.Shape(poly.map(([x, y]) => new THREE.Vector2(x, y)))
        return (
          <group key={room.id}>
            {overlays.floor && <mesh position={[0, 0, 0.002]}><shapeGeometry args={[shape]} /><meshBasicMaterial color="#4f95ff" transparent opacity={0.12} side={THREE.DoubleSide} depthWrite={false} /></mesh>}
            {overlays.ceiling && H > 0 && <>
              <mesh position={[0, 0, H]}><shapeGeometry args={[shape]} /><meshBasicMaterial color="#22d3ee" transparent opacity={0.14} side={THREE.DoubleSide} depthWrite={false} /></mesh>
              <Line points={[...poly, poly[0]].map(([x, y]) => [x, y, H] as P3)} color="#22d3ee" lineWidth={1.6} />
              <Html position={[poly[0][0], poly[0][1], H]} style={{ pointerEvents: 'none' }}><span className="rounded bg-cyan-400/20 border border-cyan-400/50 text-cyan-200 px-1.5 py-0.5 text-[11px] whitespace-nowrap -translate-y-4 inline-block">Ceiling z = {H.toFixed(3)} m</span></Html>
            </>}
            {room.walls.map((w: any) => {
              const [x1, y1] = w.start, [x2, y2] = w.end
              const col = WALL_PALETTE[((w.global_id ?? w.id) - 1) % WALL_PALETTE.length]
              const hi = highlightId === String(w.global_id ?? w.id)
              const g = new Float32Array([x1, y1, 0, x2, y2, 0, x2, y2, H, x1, y1, H])
              return overlays.walls ? (
                <group key={w.id}>
                  <mesh><bufferGeometry><bufferAttribute attach="attributes-position" array={g} count={4} itemSize={3} /><bufferAttribute attach="index" array={new Uint16Array([0, 1, 2, 0, 2, 3])} count={6} itemSize={1} /></bufferGeometry>
                    <meshBasicMaterial color={col} transparent opacity={hi ? 0.5 : 0.16} side={THREE.DoubleSide} depthWrite={false} /></mesh>
                  <Line points={[[x1, y1, 0], [x2, y2, 0], [x2, y2, H], [x1, y1, H], [x1, y1, 0]]} color={col} lineWidth={hi ? 3 : 1.2} />
                </group>) : null
            })}
            {overlays.walls && (room.interior_walls ?? []).map((w: any) => <group key={'i' + w.id}><Line points={[[w.start[0], w.start[1], 0], [w.end[0], w.end[1], 0], [w.end[0], w.end[1], H], [w.start[0], w.start[1], H], [w.start[0], w.start[1], 0]]} color="#60a5fa" lineWidth={1.6} /></group>)}
            {overlays.corners && room.corners.map((c: any) => (
              <group key={c.id}>
                <mesh position={[c.x, c.y, 0]}><sphereGeometry args={[sr, 14, 14]} /><meshBasicMaterial color="#ef4444" /></mesh>
                {H > 0 && <mesh position={[c.x, c.y, H]}><sphereGeometry args={[sr * 0.8, 12, 12]} /><meshBasicMaterial color="#fca5a5" /></mesh>}
                {H > 0 && <Line points={[[c.x, c.y, 0], [c.x, c.y, H]]} color="#ef4444" lineWidth={1} dashed dashSize={0.1} gapSize={0.08} />}
                <Html position={[c.x, c.y, 0]} style={{ pointerEvents: 'none' }}><span className="rounded bg-black/70 border border-red-400/50 text-red-200 px-1 py-px text-[10.5px] whitespace-nowrap -translate-y-3 inline-block">C{c.id}</span></Html>
              </group>))}
          </group>)
      })}
      {(polylines ?? []).map((l, i) => <Line key={i} points={l.pts.map(q => T(frame, q))} color={l.color} lineWidth={highlightId === l.id ? 4 : 2.2} />)}
      {(markers ?? []).map((m, i) => {
        const q = T(frame, m.pos), hi = highlightId === m.id
        return <group key={i} position={q}><mesh><sphereGeometry args={[bounds.r * (hi ? 0.018 : 0.01), 14, 14]} /><meshBasicMaterial color={hi ? '#ffffff' : m.color ?? '#22d3ee'} /></mesh>
          {(hi || (markers?.length ?? 0) <= 40) && m.label && <Html style={{ pointerEvents: 'none' }}><span className="rounded bg-black/70 text-cyan-200 px-1 text-[10px] whitespace-nowrap -translate-y-4 inline-block">{m.label}</span></Html>}</group>
      })}
    </>
  )
}

function CameraRig({ bounds, frame, cmd, fitKey }: { bounds: { c: THREE.Vector3; r: number }; frame: 'plan' | 'camera'; cmd?: ViewCmd; fitKey: any }) {
  const { camera, controls } = useThree() as any
  useEffect(() => {
    const { c, r } = bounds, d = r * 2.1
    const up = frame === 'plan' ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0)
    camera.up.copy(up)
    let pos: THREE.Vector3
    const t = cmd?.type ?? 'reset'
    if (frame === 'plan') pos = t === 'top' ? new THREE.Vector3(c.x, c.y - 0.001, c.z + d * 1.5) : t === 'front' ? new THREE.Vector3(c.x, c.y - d * 1.4, c.z + r * 0.2) : new THREE.Vector3(c.x + d * 0.75, c.y - d * 0.95, c.z + d * 0.7)
    else pos = t === 'top' ? new THREE.Vector3(c.x, c.y + d * 1.4, c.z + 0.001) : t === 'front' ? new THREE.Vector3(c.x, c.y, c.z + d * 1.5) : new THREE.Vector3(c.x + d * 0.7, c.y + d * 0.5, c.z + d * 1.1)
    camera.position.copy(pos); camera.near = r / 500; camera.far = r * 60; camera.updateProjectionMatrix()
    if (controls) { controls.target.copy(c); controls.update() } else camera.lookAt(c)
    // eslint-disable-next-line
  }, [fitKey, cmd?.n, frame, controls])
  return null
}

export interface ViewerProps {
  cloud?: CloudData | null; colorMode: ColorMode; frame: 'plan' | 'camera'; pointSize: number; plan?: any; overlays: Overlays
  markers?: Marker[]; polylines?: Poly[]; highlightId?: string | null; cmd?: ViewCmd; height?: number | string; legend?: boolean; fitKey?: any
}

export default function PointCloudViewer(props: ViewerProps) {
  const { cloud, frame, plan, markers, polylines, cmd } = props
  const bounds = useMemo(() => {
    const box = new THREE.Box3()
    if (cloud && cloud.count) {
      const step = Math.max(1, Math.floor(cloud.count / 4000))
      for (let i = 0; i < cloud.count; i += step) box.expandByPoint(new THREE.Vector3(...T(frame, [cloud.positions[3 * i], cloud.positions[3 * i + 1], cloud.positions[3 * i + 2]])))
    }
    ;(plan?.rooms ?? []).forEach((r: any) => r.polygon.forEach(([x, y]: number[]) => { box.expandByPoint(new THREE.Vector3(x, y, 0)); box.expandByPoint(new THREE.Vector3(x, y, plan.ceiling_height)) }))
    ;(markers ?? []).forEach(m => box.expandByPoint(new THREE.Vector3(...T(frame, m.pos))))
    ;(polylines ?? []).forEach(l => l.pts.forEach(q => box.expandByPoint(new THREE.Vector3(...T(frame, q)))))
    if (box.isEmpty()) box.set(new THREE.Vector3(-1, -1, -1), new THREE.Vector3(1, 1, 1))
    const c = box.getCenter(new THREE.Vector3()), r = Math.max(0.5, box.getSize(new THREE.Vector3()).length() / 2)
    return { c, r }
  }, [cloud, plan, markers, polylines, frame])
  const labels = useMemo(() => cloud?.labels ? Array.from(new Set(Array.from(cloud.labels))).sort((a, b) => a - b) : [], [cloud])
  const labelName = (l: number) => l === 0 ? 'Unassigned / clutter' : l === 1 ? 'Floor' : l === 2 ? 'Ceiling' : l === 3 ? 'Other planar' : `Wall ${l - 10}`
  return (
    <div className="relative w-full rounded-lg overflow-hidden border border-line bg-[#070a0f]" style={{ height: props.height ?? 520 }}>
      <Canvas key={frame} camera={{ fov: 45, near: 0.01, far: 5000, up: frame === 'plan' ? [0, 0, 1] : [0, 1, 0], position: [5, -5, 5] }} dpr={[1, 2]} gl={{ antialias: true, powerPreference: 'high-performance' }}>
        <color attach="background" args={['#070a0f']} />
        <Suspense fallback={null}>
          <Scene {...props} bounds={bounds} />
          <OrbitControls makeDefault enableDamping dampingFactor={0.12} zoomSpeed={0.9} />
          <CameraRig bounds={bounds} frame={frame} cmd={cmd} fitKey={props.fitKey ?? cloud} />
        </Suspense>
      </Canvas>
      <div className="pointer-events-none absolute left-2 bottom-2 text-[10.5px] text-faint">Drag: rotate · Right-drag: pan · Wheel: zoom</div>
      {props.colorMode === 'label' && props.legend !== false && labels.length > 0 && (
        <div className="absolute right-2 top-2 rounded-md border border-line bg-black/55 backdrop-blur px-2.5 py-2 text-[11px] space-y-0.5 max-h-[60%] overflow-auto">
          {labels.map(l => <div key={l} className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: labelColor(l) }} />{labelName(l)}</div>)}
        </div>)}
      {!cloud && !((plan?.rooms ?? []).length) && <div className="absolute inset-0 grid place-items-center text-mute pointer-events-none">No data to display</div>}
    </div>
  )
}
