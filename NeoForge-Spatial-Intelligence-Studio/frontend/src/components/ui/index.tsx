import { useEffect, useRef, useState, type ReactNode, type ButtonHTMLAttributes } from 'react'
import { ChevronDown, Loader2, Upload, X, Info, CheckCircle2, AlertTriangle, XCircle } from 'lucide-react'
import type { Field } from '../../lib/schemas'

export const cx = (...a: (string | false | null | undefined)[]) => a.filter(Boolean).join(' ')

export function Card({ title, icon, actions, children, className, pad = true }: { title?: ReactNode; icon?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={cx('card animate-fade', className)}>
      {title && <header className="card-h"><h3 className="flex items-center gap-2 font-semibold text-ink">{icon}<span>{title}</span></h3><div className="flex items-center gap-1.5">{actions}</div></header>}
      <div className={pad ? 'p-4' : ''}>{children}</div>
    </section>
  )
}

export function Btn({ variant = 'default', busy, icon, children, className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'default' | 'primary' | 'ghost' | 'danger'; busy?: boolean; icon?: ReactNode }) {
  return (
    <button {...p} disabled={p.disabled || busy} className={cx('btn', variant === 'primary' && 'btn-primary', variant === 'ghost' && 'btn-ghost', variant === 'danger' && 'btn-danger', className)}>
      {busy ? <Loader2 size={14} className="animate-spin" /> : icon}{children}
    </button>
  )
}

export function Badge({ tone = 'neutral', children }: { tone?: 'neutral' | 'ok' | 'warn' | 'bad' | 'brand' | 'cyan'; children: ReactNode }) {
  const t = { neutral: 'bg-raised text-mute border-line', ok: 'bg-ok/10 text-ok border-ok/30', warn: 'bg-warn/10 text-warn border-warn/30', bad: 'bg-bad/10 text-bad border-bad/30', brand: 'bg-brand-500/10 text-brand-300 border-brand-500/30', cyan: 'bg-cyan-400/10 text-cyan-300 border-cyan-400/30' }[tone]
  return <span className={cx('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap', t)}>{children}</span>
}

export function Stat({ label, value, sub, icon, accent }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; accent?: string }) {
  return (
    <div className="card p-4 relative overflow-hidden animate-fade">
      <div className={cx('absolute -top-8 -right-8 h-24 w-24 rounded-full blur-2xl opacity-25', accent || 'bg-brand-500')} />
      <div className="flex items-center justify-between"><span className="label">{label}</span><span className="text-mute">{icon}</span></div>
      <div className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">{value}</div>
      {sub && <div className="mt-1 text-[11.5px] text-mute">{sub}</div>}
    </div>
  )
}

export function Spinner({ label }: { label?: string }) {
  return <div className="flex items-center gap-2 text-mute"><Loader2 size={16} className="animate-spin text-brand-400" />{label}</div>
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return <div className="flex flex-col items-center justify-center text-center gap-2 py-10 px-4 text-mute">{icon && <div className="text-faint">{icon}</div>}<div className="text-ink font-medium">{title}</div><div className="max-w-sm text-[12px]">{children}</div></div>
}

export function Tabs<T extends string>({ tabs, value, onChange, size = 'md' }: { tabs: { id: T; label: ReactNode; disabled?: boolean }[]; value: T; onChange: (v: T) => void; size?: 'sm' | 'md' }) {
  return (
    <div className="inline-flex rounded-md border border-line bg-surface p-0.5 gap-0.5 overflow-x-auto max-w-full">
      {tabs.map(t => (
        <button key={t.id} disabled={t.disabled} onClick={() => onChange(t.id)}
          className={cx('rounded px-3 font-medium transition-colors whitespace-nowrap disabled:opacity-30', size === 'sm' ? 'py-0.5 text-[11.5px]' : 'py-1', value === t.id ? 'bg-brand-500/20 text-brand-300 shadow-[inset_0_0_0_1px_rgba(79,149,255,.35)]' : 'text-mute hover:text-ink')}>
          {t.label}
        </button>
      ))}
    </div>
  )
}

export function Section({ title, children, defaultOpen = true, right }: { title: string; children: ReactNode; defaultOpen?: boolean; right?: ReactNode }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="border-b border-line-soft last:border-0">
      <button onClick={() => setOpen(!open)} className="w-full flex items-center justify-between py-2.5 text-left">
        <span className="label !text-ink/80">{title}</span>
        <span className="flex items-center gap-2">{right}<ChevronDown size={14} className={cx('text-mute transition-transform', open && 'rotate-180')} /></span>
      </button>
      {open && <div className="pb-3 space-y-2.5">{children}</div>}
    </div>
  )
}

export function Callout({ kind = 'info', children, title }: { kind?: 'info' | 'warn' | 'bad' | 'ok'; children: ReactNode; title?: string }) {
  const m = { info: ['border-brand-500/30 bg-brand-500/5', <Info size={14} className="text-brand-300" />], warn: ['border-warn/30 bg-warn/5', <AlertTriangle size={14} className="text-warn" />], bad: ['border-bad/30 bg-bad/5', <XCircle size={14} className="text-bad" />], ok: ['border-ok/30 bg-ok/5', <CheckCircle2 size={14} className="text-ok" />] }[kind]
  return <div className={cx('flex gap-2.5 rounded-md border px-3 py-2 text-[12px] leading-5', m[0] as string)}><span className="mt-0.5 shrink-0">{m[1]}</span><div className="min-w-0">{title && <div className="font-medium text-ink">{title}</div>}<div className="text-mute">{children}</div></div></div>
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  useEffect(() => { if (!open) return; const f = (e: KeyboardEvent) => e.key === 'Escape' && onClose(); window.addEventListener('keydown', f); return () => window.removeEventListener('keydown', f) }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm" onMouseDown={e => e.target === e.currentTarget && onClose()}>
      <div className={cx('card w-full max-h-[90vh] flex flex-col animate-fade', wide ? 'max-w-4xl' : 'max-w-lg')}>
        <header className="card-h"><h3 className="font-semibold">{title}</h3><button className="btn-ghost btn !p-1" onClick={onClose} aria-label="Close"><X size={16} /></button></header>
        <div className="p-4 overflow-auto">{children}</div>
      </div>
    </div>
  )
}

export function FileDrop({ label, hint, accept, onFile, busy, file, icon }: { label: string; hint?: string; accept?: string; onFile: (f: File) => void; busy?: boolean; file?: string | null; icon?: ReactNode }) {
  const [drag, setDrag] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  return (
    <div onClick={() => ref.current?.click()}
      onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
      onDrop={e => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files?.[0]; if (f) onFile(f) }}
      className={cx('cursor-pointer rounded-lg border border-dashed px-3 py-3 text-center transition-colors', drag ? 'border-cyan-400 bg-cyan-400/5' : file ? 'border-ok/40 bg-ok/5' : 'border-line hover:border-brand-500/60 bg-surface/60')}>
      <input ref={ref} type="file" accept={accept} hidden onChange={e => { const f = e.target.files?.[0]; if (f) onFile(f); e.currentTarget.value = '' }} />
      <div className="flex items-center justify-center gap-2 text-ink font-medium">{busy ? <Loader2 size={15} className="animate-spin text-brand-400" /> : icon ?? <Upload size={15} className="text-brand-300" />}{file ? <span className="truncate max-w-[220px]" title={file}>{file}</span> : label}</div>
      <div className="text-[11px] text-mute mt-0.5">{file ? 'Click or drop to replace' : hint}</div>
    </div>
  )
}

/* ---------- form controls ---------- */
export function NumInput({ value, onChange, min, max, step, className }: { value: number; onChange: (v: number) => void; min?: number; max?: number; step?: number; className?: string }) {
  const [txt, setTxt] = useState(String(value ?? ''))
  useEffect(() => { if (Number(txt) !== value) setTxt(String(value ?? '')) /* eslint-disable-next-line */ }, [value])
  return <input type="number" className={cx('input font-mono tabular-nums', className)} value={txt} min={min} max={max} step={step}
    onChange={e => { setTxt(e.target.value); const n = parseFloat(e.target.value); if (!Number.isNaN(n)) onChange(n) }} />
}

export function Toggle({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className={cx('relative h-5 w-9 rounded-full border transition-colors shrink-0', checked ? 'bg-brand-500 border-brand-400' : 'bg-surface border-line')}>
    <span className={cx('absolute top-0.5 h-3.5 w-3.5 rounded-full bg-white transition-all', checked ? 'left-[18px]' : 'left-0.5')} /></button>
}

export function FieldRow({ f, value, onChange }: { f: Field; value: any; onChange: (v: any) => void }) {
  return (
    <div className="grid grid-cols-[1fr,142px] gap-2 items-center" title={f.hint}>
      <label className="text-mute leading-4">{f.label}{f.unit && <span className="text-faint"> ({f.unit})</span>}</label>
      {f.type === 'number' && <NumInput value={value} onChange={onChange} min={f.min} max={f.max} step={f.step} />}
      {f.type === 'optnum' && <input type="number" className="input font-mono tabular-nums" placeholder="not set" value={value ?? ''} step="any" onChange={e => onChange(e.target.value === '' ? null : parseFloat(e.target.value))} />}
      {f.type === 'select' && <select className="input !py-1.5" value={value} onChange={e => onChange(e.target.value)}>{f.options!.map(o => <option key={o.v} value={o.v}>{o.l}</option>)}</select>}
      {f.type === 'bool' && <div className="justify-self-end"><Toggle checked={!!value} onChange={onChange} /></div>}
    </div>
  )
}

export function ParamForm({ fields, values, onChange, showAdvanced = false }: { fields: Field[]; values: any; onChange: (v: any) => void; showAdvanced?: boolean }) {
  const [adv, setAdv] = useState(showAdvanced)
  const basic = fields.filter(f => !f.advanced), advanced = fields.filter(f => f.advanced)
  const row = (f: Field) => <FieldRow key={f.key} f={f} value={values?.[f.key]} onChange={v => onChange({ ...values, [f.key]: v })} />
  return (
    <div className="space-y-2.5">
      {basic.map(row)}
      {advanced.length > 0 && <button className="text-[11.5px] text-brand-300 hover:underline" onClick={() => setAdv(!adv)}>{adv ? 'Hide' : 'Show'} advanced ({advanced.length})</button>}
      {adv && advanced.map(row)}
    </div>
  )
}

export function Select({ value, onChange, options, className }: { value: string; onChange: (v: string) => void; options: { v: string; l: string }[]; className?: string }) {
  return <select className={cx('input', className)} value={value} onChange={e => onChange(e.target.value)}>{options.map(o => <option key={o.v} value={o.v}>{o.l}</option>)}</select>
}

export function KV({ rows, dense }: { rows: [ReactNode, ReactNode][]; dense?: boolean }) {
  return <dl className={cx('grid grid-cols-[auto,1fr] gap-x-4', dense ? 'gap-y-0.5' : 'gap-y-1.5')}>{rows.map(([k, v], i) => <div key={i} className="contents"><dt className="text-mute">{k}</dt><dd className="text-right font-mono tabular-nums text-ink">{v}</dd></div>)}</dl>
}

export function DataTable({ head, children, maxH = 'max-h-72', className }: { head: ReactNode[]; children: ReactNode; maxH?: string; className?: string }) {
  return <div className={cx('overflow-auto rounded-md border border-line-soft', maxH, className)}><table className="w-full border-collapse"><thead><tr>{head.map((h, i) => <th key={i} className="th">{h}</th>)}</tr></thead><tbody>{children}</tbody></table></div>
}

export function PageHeader({ title, subtitle, actions, icon }: { title: string; subtitle?: ReactNode; actions?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 mb-4">
      <div className="flex items-center gap-3"><div className="grid h-9 w-9 place-items-center rounded-lg bg-gradient-to-br from-brand-500/25 to-cyan-400/20 border border-brand-500/30 text-brand-300">{icon}</div>
        <div><h1 className="text-lg font-semibold tracking-tight">{title}</h1>{subtitle && <p className="text-mute text-[12px]">{subtitle}</p>}</div></div>
      <div className="flex items-center gap-2 flex-wrap">{actions}</div>
    </div>
  )
}

export function ConfidenceBar({ v }: { v: number | null | undefined }) {
  if (v === null || v === undefined) return <span className="text-faint">—</span>
  const c = v >= 0.8 ? 'bg-ok' : v >= 0.6 ? 'bg-cyan-400' : v >= 0.4 ? 'bg-warn' : 'bg-bad'
  return <span className="inline-flex items-center gap-2"><span className="h-1.5 w-12 rounded bg-surface overflow-hidden"><span className={cx('block h-full', c)} style={{ width: `${Math.round(v * 100)}%` }} /></span><span className="font-mono tabular-nums">{v.toFixed(2)}</span></span>
}
