import { useEffect, useRef, type ReactNode } from 'react'
import { Activity, ArrowRight, ChevronLeft, ChevronRight, Database, Globe2, HeartPulse, Shield, Terminal, X } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Link } from 'react-router-dom'
import { formatAxis, formatDate, percentage, statusLabel, type Kind, type Period, type Point, type ServiceStatus } from './api'

export function Brand() {
  return <div className="brand"><span className="brand-icon"><Activity size={20} strokeWidth={2.6}/></span><span>Uptime<span className="brand-accent">Guard</span></span></div>
}
export function Head({ title, text, actions }: { title: string; text: string; actions?: ReactNode }) {
  return <header className="page-head"><div><h1>{title}</h1><p>{text}</p></div>{actions && <div className="actions">{actions}</div>}</header>
}
export function Panel({ title, description, actions, children, className = '' }: {
  title: string; description?: string; actions?: ReactNode; children: ReactNode; className?: string
}) {
  return <section className={`panel ${className}`}><div className="panel-head"><div><h2>{title}</h2>
    {description && <p>{description}</p>}</div>{actions}</div>{children}</section>
}
export function Badge({ status, children }: { status: string; children?: ReactNode }) {
  return <span className={`badge status-${status}`}><i/>{children || statusLabel[status as ServiceStatus] || status.replaceAll('_', ' ')}</span>
}
export function ServiceIcon({ kind }: { kind: Kind }) {
  const Icon = kind === 'ssl' ? Shield : kind === 'heartbeat' ? HeartPulse : kind === 'api' ? Terminal : Globe2
  return <span className={`service-icon kind-${kind}`}><Icon size={16}/></span>
}
export function Range({ period, onChange }: { period: Period; onChange: (value: Period) => void }) {
  return <div className="segmented" aria-label="Time range">{(['24h', '7d', '30d'] as const).map((item) =>
    <button key={item} aria-pressed={period === item} onClick={() => onChange(item)}>{item}</button>)}</div>
}
export function Timeline({ points, small = false }: { points: Pick<Point, 'at' | 'uptime'>[]; small?: boolean }) {
  return <div className={`timeline ${small ? 'timeline-small' : ''}`} aria-label="Availability by time bucket">
    {points.map((p) => <span key={p.at} className={p.uptime === null ? 'no-data' : p.uptime === 100 ? 'up' :
      p.uptime === 0 ? 'down' : 'mixed'} title={`${formatDate(p.at)} · ${p.uptime === null ? 'No data' : percentage(p.uptime)}`}/>)}
  </div>
}
export function Chart({ points, period, metric = 'latency_ms' }: {
  points: Point[]; period: Period; metric?: 'latency_ms' | 'uptime'
}) {
  if (!points.some((point) => point[metric] !== null)) return <Empty title="No measurements yet" text="Data will appear after the first recorded checks."/>
  const color = metric === 'latency_ms' ? 'var(--teal)' : 'var(--blue)'
  return <div className="chart" role="img" aria-label={metric === 'latency_ms' ? 'Average response time by time bucket' : 'Uptime by time bucket'}>
    <ResponsiveContainer width="100%" height="100%"><AreaChart data={points} margin={{ top: 8, right: 10, bottom: 0, left: -4 }}>
      <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 4"/>
      <XAxis dataKey="at" tickFormatter={(value) => formatAxis(value, period)} tickLine={false} axisLine={false}
        minTickGap={28} tick={{ fill: 'var(--muted)', fontSize: 11 }}/>
      <YAxis domain={metric === 'uptime' ? [0, 100] : [0, 'auto']} width={52} tickLine={false} axisLine={false}
        tickFormatter={(value) => metric === 'uptime' ? `${value}%` : `${value} ms`}
        tick={{ fill: 'var(--muted)', fontSize: 11 }}/>
      <Tooltip labelFormatter={(label) => formatDate(Number(label))} contentStyle={{ background: 'var(--panel)', borderColor: 'var(--border)', borderRadius: 8 }}
        formatter={(value) => [`${value}${metric === 'uptime' ? '%' : ' ms'}`, metric === 'uptime' ? 'Uptime' : 'Response time']}/>
      <Area type="linear" dataKey={metric} stroke={color} strokeWidth={2} fill={color} fillOpacity={0.1}
        dot={false} activeDot={{ r: 4 }} isAnimationActive={false} connectNulls={false}/>
    </AreaChart></ResponsiveContainer>
  </div>
}
export function Empty({ title, text, action }: { title: string; text?: string; action?: ReactNode }) {
  return <div className="empty"><Database size={21}/><strong>{title}</strong>{text && <p>{text}</p>}{action}</div>
}
export function Load({ error, retry }: { error?: string; retry: () => void }) {
  return error ? <div role="alert" className="panel"><Empty title="Could not load this view" text={error}
    action={<button className="btn" onClick={retry}>Try again</button>}/></div>
    : <div className="loading" aria-busy="true" aria-label="Loading"><div/><div/><div/></div>
}
export function More({ to, children }: { to: string; children: ReactNode }) {
  return <Link className="more" to={to}>{children}<ArrowRight size={14}/></Link>
}
export function Pager({ page, total, change, size = 25 }: {
  page: number; total: number; change: (page: number) => void; size?: number
}) {
  const pages = Math.max(1, Math.ceil(total / size))
  if (pages <= 1 && page === 1) return null
  return <div className="pager"><button className="btn icon-btn" aria-label="Previous page" disabled={page <= 1}
    onClick={() => change(page - 1)}><ChevronLeft size={16}/></button><span>Page {page} of {pages}</span>
    <button className="btn icon-btn" aria-label="Next page" disabled={page >= pages}
      onClick={() => change(page + 1)}><ChevronRight size={16}/></button></div>
}
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { dialog.current?.showModal() }, [])
  return <dialog ref={dialog} aria-label={title} onCancel={(event) => { event.preventDefault(); onClose() }}>
    <div className="panel-head"><h2>{title}</h2><button className="btn icon-btn" aria-label="Close" onClick={onClose}><X size={17}/></button></div>
    {children}
  </dialog>
}
