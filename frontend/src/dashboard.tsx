import { useState } from 'react'
import { Activity, Bell, CheckCircle2, CircleAlert, Gauge, PauseCircle, Plus, ShieldCheck, Timer } from 'lucide-react'
import { Link } from 'react-router-dom'
import { formatDate, kindLabel, percentage, useResource, type DashboardData, type Period, type User } from './api'
import { Badge, Chart, Empty, Head, Load, More, Panel, Range, ServiceIcon, Timeline } from './ui'

export function Dashboard({ user, add }: { user: User; add: () => void }) {
  const [period, setPeriod] = useState<Period>('24h')
  const { data, error, refresh } = useResource<DashboardData>(`/dashboard?period=${period}`, 15000)
  const counts = data?.counts
  const metrics = data?.metrics
  const cards = counts && metrics && [
    { label: 'Total monitors', value: counts.total, icon: Activity, tone: 'cyan', sub: `${counts.paused} paused` },
    { label: 'Operational', value: counts.healthy, icon: CheckCircle2, tone: 'green', sub: 'Healthy services' },
    { label: 'Active incidents', value: counts.active, icon: CircleAlert, tone: 'red', sub: `${counts.resolved} resolved in range` },
    { label: 'Overall uptime', value: percentage(metrics.uptime), icon: Gauge, tone: 'teal', sub: `Last ${period}` },
  ]
  return <>
    <Head title="Overview" text="Monitor health, performance, and incidents across your services." actions={<>
      <Range period={period} onChange={setPeriod}/>{!user.preferences.demo && <button className="btn primary" onClick={add}><Plus size={17}/>New monitor</button>}
    </>}/>
    {!data || !cards || !metrics || !counts ? <Load error={error} retry={refresh}/> : <>
      <div className="metric-grid">{cards.map(({ label, value, icon: Icon, tone, sub }) => <section className="metric" key={label}>
        <div className="metric-top"><span>{label}</span><span className={`metric-icon ${tone}`}><Icon size={17}/></span></div>
        <strong>{value}</strong><span className="metric-sub">{sub}</span>
      </section>)}</div>
      <div className="chart-grid">
        <Panel title="Response time" description="Average request latency over time" actions={<span className="inline-stat"><Timer size={14}/>{metrics.latency_ms === null ? '—' : `${metrics.latency_ms} ms avg`}</span>}>
          <Chart points={metrics.series} period={period}/>
        </Panel>
        <Panel title="Service health" description="Current monitor status" className="health-panel">
          <div className="health-ring" style={{ '--healthy': `${counts.total ? counts.healthy / counts.total * 100 : 0}%` } as React.CSSProperties}>
            <div><strong>{counts.healthy}<small> / {counts.total}</small></strong><span>operational</span></div>
          </div>
          <div className="health-list"><span><CircleAlert size={14} className="red-text"/>Down<strong>{counts.down}</strong></span>
            <span><PauseCircle size={14}/>Paused<strong>{counts.paused}</strong></span>
            <span><ShieldCheck size={14} className="amber-text"/>SSL warnings<strong>{counts.warnings}</strong></span></div>
        </Panel>
      </div>
      <Panel title="Service availability" description="Availability by sampled time period" actions={<More to="/monitors">All monitors</More>}>
        {!data.monitors.length ? <Empty title="Add your first monitor" text="Start tracking a website, API, certificate, or scheduled job."
          action={<button className="btn primary" onClick={add}>New monitor</button>}/> :
          <div className="table-wrap"><table className="availability-table"><thead><tr><th>Service</th><th>Status</th><th>Availability</th><th>Uptime</th></tr></thead><tbody>
            {data.monitors.map((monitor) => {
              const points = metrics.timelines[monitor.id] || []
              const total = points.reduce((count, p) => count + p.checks, 0)
              const up = points.reduce((count, p) => count + (p.uptime || 0) * p.checks, 0)
              return <tr key={monitor.id}><td><Link className="service-name" to={`/monitors/${monitor.id}`}><ServiceIcon kind={monitor.kind}/>
                <span>{monitor.name}<small>{monitor.target_host || kindLabel[monitor.kind]}</small></span></Link></td>
                <td><Badge status={monitor.status}/></td><td className="availability-cell"><Timeline points={points} small/></td>
                <td className="mono">{percentage(total ? up / total : null)}</td></tr>
            })}
          </tbody></table></div>}
        <div className="legend"><span><i className="up"/>Operational</span><span><i className="mixed"/>Degraded</span>
          <span><i className="down"/>Downtime</span><span><i className="no-data"/>No data</span></div>
      </Panel>
      <div className="chart-grid recent-grid"><Panel title="Recent incidents" actions={<More to="/incidents">All incidents</More>}>
        {data.incidents.length ? <ul className="activity-list">{data.incidents.map((entry) => <li key={entry.id}>
          <Link to={`/incidents/${entry.id}`}>{entry.monitor_name}<small>{formatDate(entry.started_at)}</small></Link><Badge status={entry.state}/></li>)}</ul>
          : <Empty title="No recent incidents"/>}
      </Panel><Panel title="Recent activity" actions={<More to="/notifications">Notifications</More>}>
        {data.activity.length ? <ul className="activity-list">{data.activity.map((entry) => <li key={entry.id}><Bell size={15}/>
          <span>{entry.title}<small>{entry.monitor_name} · {formatDate(entry.timestamp)}</small></span></li>)}</ul>
          : <Empty title="No recent activity"/>}
      </Panel></div>
    </>}
  </>
}
