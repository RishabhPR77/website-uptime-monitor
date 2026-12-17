import { useState, type FormEvent } from 'react'
import { ArrowLeft, Bell, CircleAlert, ExternalLink, FlaskConical, ShieldCheck } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { api, apiUrl, duration, formatDate, useResource, type Incident, type IncidentDetail,
  type Notice, type Page, type Point, type Preferences, type ServiceStatus, type User } from './api'
import { HeartbeatCode, type Toast } from './monitors'
import { Badge, Brand, Empty, Head, Load, Pager, Panel, Timeline } from './ui'

export function Incidents() {
  const [state, setState] = useState('')
  const [page, setPage] = useState(1)
  const { data, error, refresh } = useResource<Page<Incident>>(`/incidents?state=${state}&page=${page}`, 15000)
  return <><Head title="Incidents" text="Track outages, coordinate investigation, and review recoveries."/>
    <section className="panel"><div className="filters"><select aria-label="Incident state" value={state}
      onChange={(event) => { setState(event.target.value); setPage(1) }}>
      <option value="">All states</option>{['open', 'acknowledged', 'investigating', 'resolved'].map((value) =>
        <option key={value} value={value}>{value[0].toUpperCase() + value.slice(1)}</option>)}
    </select></div>
      {!data ? <Load error={error} retry={refresh}/> : data.items.length ? <div className="table-wrap">
        <table><thead><tr><th>Service</th><th>State</th><th>Severity</th><th>Started</th><th>Downtime</th><th>Assignee</th></tr></thead>
          <tbody>{data.items.map((item) => <tr key={item.id}><td><Link className="service-name" to={`/incidents/${item.id}`}>
            <span className="service-icon red-text"><CircleAlert size={16}/></span><span>{item.monitor_name}
              <small>{item.reason.replaceAll('_', ' ')}</small></span></Link></td>
            <td><Badge status={item.state}/></td><td><Badge status={item.severity}/></td><td>{formatDate(item.started_at)}</td>
            <td className="mono">{duration(item.downtime)}</td><td>{item.assignee || '—'}</td></tr>)}</tbody></table></div>
        : <Empty title="No incidents in this view"/>}
      {data && <Pager page={page} total={data.total} change={setPage}/>}
    </section></>
}

export function IncidentDetails({ toast }: { toast: Toast }) {
  const { id } = useParams()
  const resource = useResource<IncidentDetail>(`/incidents/${id}`, 10000)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [assignee, setAssignee] = useState('')
  const incident = resource.data
  async function act(action: string, extra = {}) {
    setBusy(true)
    try { await api(`/incidents/${id}/actions`, 'POST', { action, ...extra }); resource.refresh(); toast('Incident updated'); return true }
    catch (err) { toast((err as Error).message); return false }
    finally { setBusy(false) }
  }
  if (!incident) return <Load error={resource.error} retry={resource.refresh}/>
  return <><Link className="more back" to="/incidents"><ArrowLeft size={15}/>Incidents</Link>
    <Head title={incident.monitor_name} text={incident.reason.replaceAll('_', ' ')}
      actions={<><Badge status={incident.severity}/><Badge status={incident.state}/></>}/>
    <Panel title="Incident summary"><dl className="facts">
      <div><dt>Started</dt><dd>{formatDate(incident.started_at)}</dd></div>
      <div><dt>Resolved</dt><dd>{formatDate(incident.resolved_at)}</dd></div>
      <div><dt>Downtime</dt><dd>{duration(incident.downtime)}</dd></div>
      <div><dt>Acknowledged</dt><dd>{formatDate(incident.acknowledged_at)}</dd></div>
      <div><dt>Assigned to</dt><dd>{incident.assignee || 'Unassigned'}</dd></div>
      <div><dt>Monitor</dt><dd><Link className="more" to={`/monitors/${incident.monitor_id}`}>{incident.monitor_name}</Link></dd></div>
    </dl>{incident.state !== 'resolved' && <div className="panel-content incident-actions">
      <div className="actions">{[['acknowledge', 'Acknowledge'], ['investigate', 'Investigating'], ['handle', "I'll handle it"], ['escalate', 'Escalate']]
        .map(([action, label]) => <button key={action} className="btn" disabled={busy || (action === 'acknowledge' && !!incident.acknowledged_at)}
          onClick={() => void act(action)}>{label}</button>)}</div>
      <form className="actions" onSubmit={(event) => { event.preventDefault(); void act('assign', { assignee: assignee || null }) }}>
        <input aria-label="Assignee" placeholder="Assignee name" maxLength={100} value={assignee} onChange={(event) => setAssignee(event.target.value)}/>
        <button className="btn" disabled={busy}>Assign</button></form>
    </div>}</Panel>
    <Panel title="Incident timeline"><ul className="activity-list">{incident.timeline.map((item, index) =>
      <li key={index}><span className="event-dot"/><div><strong className="capitalize">{item.action.replaceAll('_', ' ')}</strong>
        <small>{formatDate(item.at)}{item.actor && ` · ${item.actor}`}</small>{item.note && <p className="note">{item.note}</p>}</div></li>)}</ul>
      <form className="form" onSubmit={async (event) => {
        event.preventDefault()
        if (await act(incident.state === 'resolved' ? 'resolution_note' : 'note', { note })) setNote('')
      }}><label>{incident.state === 'resolved' ? 'Resolution note' : 'Investigation note'}<textarea required maxLength={4000} value={note}
        onChange={(event) => setNote(event.target.value)}/></label>
        <div><button className="btn primary" disabled={busy}>Add note</button></div></form>
    </Panel></>
}

export function Notifications({ toast }: { toast: Toast }) {
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [pending, setPending] = useState('')
  const { data, error, refresh } = useResource<Page<Notice>>(`/notifications?status=${status}&page=${page}`, 10000)
  async function action(id: string, name: string) {
    setPending(id)
    try { await api(`/notifications/${id}/${name}`, 'POST'); refresh(); toast(name === 'retry' ? 'Retry queued' : 'Notification acknowledged') }
    catch (err) { toast((err as Error).message) }
    finally { setPending('') }
  }
  return <><Head title="Notifications" text="Review alert delivery, acknowledgement, and retry history."/>
    <section className="panel"><div className="filters"><select aria-label="Delivery status" value={status}
      onChange={(event) => { setStatus(event.target.value); setPage(1) }}>
        <option value="">All delivery states</option>{['pending', 'sending', 'delivered', 'failed', 'skipped'].map((value) =>
        <option key={value} value={value}>{value[0].toUpperCase() + value.slice(1)}</option>)}</select></div>
      {!data ? <Load error={error} retry={refresh}/> : data.items.length ? <div className="table-wrap"><table>
        <thead><tr><th>Alert</th><th>Severity</th><th>Delivery</th><th>Dispatched</th><th>Acknowledgement</th><th>Actions</th></tr></thead>
        <tbody>{data.items.map((item) => <tr key={item.id}><td><div className="service-name"><span className="service-icon"><Bell size={16}/></span>
          <span>{item.incident_id ? <Link to={`/incidents/${item.incident_id}`}>{item.title}</Link> : item.title}
            <small>{item.monitor_name}</small><small>{item.description}</small></span></div></td>
          <td><Badge status={item.severity}/></td><td><Badge status={item.status}/><small className="block muted">{item.provider} · {item.attempts} attempts</small>
            {item.error && <small className="block red-text">{item.error.replaceAll('_', ' ')}</small>}</td>
          <td>{formatDate(item.dispatched_at)}</td><td>{item.acknowledged_at ? formatDate(item.acknowledged_at) : 'Unacknowledged'}</td>
          <td><div className="actions">{item.status === 'failed' && <button className="btn" disabled={pending === item.id}
            onClick={() => void action(item.id, 'retry')}>Retry</button>}{!item.acknowledged_at && <button className="btn"
            disabled={pending === item.id} onClick={() => void action(item.id, 'acknowledge')}>Acknowledge</button>}</div></td></tr>)}</tbody>
      </table></div> : <Empty title="No notifications in this view" text="Monitoring events will appear here after they are queued."/>}
      {data && <Pager page={page} total={data.total} change={setPage}/>}
    </section></>
}

export function Settings({ user, update, toast }: { user: User; update: (user: User) => void; toast: Toast }) {
  const [busy, setBusy] = useState(false)
  const [testing, setTesting] = useState(false)
  const [error, setError] = useState('')
  const prefs = user.preferences
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true); setError('')
    try {
      const preferences = await api<Preferences>('/settings', 'PUT', {
        name: data.get('name'), timezone: data.get('timezone'), theme: data.get('theme'),
        default_interval: Number(data.get('default_interval')), failure_threshold: Number(data.get('failure_threshold')),
        retention_days: Number(data.get('retention_days')), notify: data.has('notify'), demo: data.has('demo'),
      })
      update({ ...user, preferences }); toast('Settings saved')
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  return <><Head title="Settings" text="Configure your workspace, monitor defaults, and integrations."/>
    <form className="settings-form" onSubmit={save}>
      <Panel title="Profile and appearance"><div className="form form-grid">
        <label>Display name<input name="name" maxLength={100} defaultValue={prefs.name || ''}/></label>
        <label>Account email<input value={user.email} readOnly/></label>
        <label>Timezone<input name="timezone" defaultValue={prefs.timezone || 'UTC'} placeholder="Asia/Kolkata" required/></label>
        <label>Theme<select name="theme" defaultValue={prefs.theme || 'dark'}><option value="dark">Dark</option>
          <option value="light">Light</option><option value="system">System</option></select></label>
      </div></Panel>
      <Panel title="Monitoring defaults" description="These defaults apply when creating new monitors."><div className="form form-grid">
        <label>Default interval (s)<input type="number" name="default_interval" min={user.min_interval} max="604800"
          required defaultValue={Math.max(user.min_interval, prefs.default_interval ?? user.default_interval)}/></label>
        <label>Default failure threshold<input type="number" name="failure_threshold" min="1" max="10" required defaultValue={prefs.failure_threshold ?? 2}/></label>
        <label>Retention (days)<input type="number" name="retention_days" min="30" max={user.retention_days} required
          defaultValue={prefs.retention_days ?? user.retention_days}/></label>
        <label className="check-label"><input type="checkbox" name="notify" defaultChecked={prefs.notify ?? true}/>Enable notifications for new monitors</label>
      </div></Panel>
      <Panel title="Integrations" description={`Active provider · ${prefs.demo ? 'local' : user.provider}`}>
        <div className="panel-content actions"><button className="btn" type="button" disabled={testing} onClick={async () => {
          setTesting(true)
          try { const result = await api<{ provider: string; connected: boolean; channel?: string }>('/settings/test-provider', 'POST')
            toast(result.connected ? result.channel ? `Connected to ${result.channel}` : `${result.provider} is ready` : 'Provider connectivity test failed') }
          catch (err) { toast((err as Error).message) } finally { setTesting(false) }
        }}>Test connectivity</button><Link className="btn" to={`/status/${user.slug}`}>Public status page<ExternalLink size={14}/></Link></div>
      </Panel>
      {user.demo_enabled && <Panel title="Demo mode" description="Explore six simulated services and practice responding to incidents.">
        <div className="form"><label className="check-label"><input name="demo" type="checkbox" defaultChecked={prefs.demo ?? false}/><FlaskConical size={16}/>Enable demo mode</label></div>
      </Panel>}
      {error && <p role="alert" className="form-error">{error}</p>}
      <div><button className="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Save settings'}</button></div>
    </form>
  </>
}

export function Docs({ toast }: { toast: Toast }) {
  return <><Head title="Developer documentation" text="Get monitoring running and integrate it into your workflow."
    actions={<a className="btn" href={apiUrl('/docs')} target="_blank" rel="noreferrer">OpenAPI reference<ExternalLink size={15}/></a>}/>
    <Panel title="Quickstart"><div className="panel-content prose-content"><ol><li>Create an account and add a monitor.</li>
      <li>Choose an HTTP, API, keyword, body, SSL, or heartbeat check.</li><li>Configure success criteria and consecutive failure and recovery thresholds.</li>
      <li>Use Run check, then open the monitor details to review the result.</li></ol></div></Panel>
    <Panel title="REST API and authentication"><div className="panel-content prose-content">
      <p>Register or sign in through the authentication API. Save the session cookie and pass the returned CSRF token on authenticated write requests.</p>
      <pre>{'POST /api/auth/login\nContent-Type: application/json\n\n{"email":"you@example.com","password":"YOUR_PASSWORD"}\n\nPOST /api/monitors\nX-CSRF-Token: TOKEN_FROM_LOGIN\nContent-Type: application/json\n\n{"name":"Production API","kind":"api","url":"https://api.example.com/health","expected_codes":[200],"interval":60}'}</pre>
      <p>Only the owning account can access private monitoring data. The status page uses a separate public API.</p>
    </div></Panel>
    <Panel title="Heartbeat integration"><div className="panel-content prose-content">
      <p>Create a heartbeat monitor and copy its secret URL. Send a POST after each successful job run.</p>
      <HeartbeatCode url="https://uptime.example.com/api/heartbeat/YOUR_TOKEN" toast={toast}/>
    </div></Panel>
    <Panel title="Self-hosting"><div className="panel-content prose-content">
      <p>The Python entry point serves the dashboard and runs monitoring. To deploy on Embarko, build the frontend and prepare the upload archive.</p>
      <pre>{'npm --prefix frontend run build\nuv run python main.py\n\n# Prepare an Embarko upload\nuv run python scripts/prepare_embarko.py'}</pre>
      <p>Set an HTTPS application URL and keep the monitoring process and its persistent database available.</p>
    </div></Panel>
    <Panel title="Notification providers"><div className="panel-content prose-content">
      <p>Monitoring and incident changes enqueue structured events. The worker delivers them through the configured provider with a stable idempotency key.</p>
      <p>Implement the NotificationProvider interface, register a Python entry point in uptimeguard.notification_providers, and configure NOTIFICATION_PROVIDER on the backend. Local delivery is enabled by default.</p>
    </div></Panel>
  </>
}

type PublicData = {
  services: { id: string; name: string; status: ServiceStatus; history: Pick<Point, 'at' | 'uptime'>[] }[]
  updated_at: number | null
  incidents: { service: string; state: string; started_at: number; resolved_at: number | null }[]
}
export function PublicStatus() {
  const { slug } = useParams()
  const { data, error, refresh } = useResource<PublicData>(`/status/${slug}`, 30000)
  const unavailable = data?.services.some((item) => item.status === 'down')
  const degraded = data?.services.some((item) => item.status === 'degraded')
  const healthy = data?.services.length && data.services.every((item) => item.status === 'healthy')
  return <main className="public-shell"><Brand/><Head title="System status" text="Service availability and incident history."/>
    {!data ? <Load error={error} retry={refresh}/> : <>
      <div className={`public-summary ${unavailable ? 'red-text' : degraded ? 'amber-text' : healthy ? 'green-text' : ''}`}>
        {unavailable || degraded ? <CircleAlert size={23}/> : <ShieldCheck size={23}/>}
        <strong>{unavailable ? 'Service disruption' : degraded ? 'Some services are degraded' :
          healthy ? 'All services operational' : 'Health data unavailable for some or all services'}</strong>
        <span>Last updated {formatDate(data.updated_at)}</span>
      </div>
      <Panel title="Service availability" description="Last 30 days">
        {data.services.length ? <div className="public-services">{data.services.map((service) => <div key={service.id}>
          <div className="row-between"><strong>{service.name}</strong><Badge status={service.status}/></div>
          <Timeline points={service.history}/></div>)}</div> : <Empty title="No public services configured"/>}
      </Panel>
      {['open', 'resolved'].map((state) => <Panel key={state} title={state === 'open' ? 'Active incidents' : 'Resolved incidents'}>
        {data.incidents.some((item) => item.state === state) ? <ul className="activity-list">{data.incidents.filter((item) => item.state === state)
          .map((item, index) => <li key={index}><span>{item.service}<small>{formatDate(item.started_at)}
            {item.resolved_at ? ` – ${formatDate(item.resolved_at)}` : ''}</small></span><Badge status={state}/></li>)}</ul> :
          <Empty title={state === 'open' ? 'No active incidents' : 'No recent resolved incidents'}/>}
      </Panel>)}
    </>}
  </main>
}
