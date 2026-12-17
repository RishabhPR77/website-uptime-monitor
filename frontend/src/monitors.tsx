import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Copy, FlaskConical, Pause, Pencil, Play, Plus, Search, Trash2, Zap } from 'lucide-react'
import { api, formatDate, kindLabel, percentage, useResource, type DetailData, type Kind, type Monitor, type Page, type Period, type User } from './api'
import { Badge, Chart, Dialog, Empty, Head, Load, Pager, Panel, Range, ServiceIcon, Timeline } from './ui'

export type Toast = (message: string) => void

export function MonitorList({ user, add }: { user: User; add: () => void }) {
  const [q, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [kind, setKind] = useState('')
  const [sort, setSort] = useState('newest')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ q, status, kind, sort, page: String(page) })
  const { data, error, refresh } = useResource<Page<Monitor>>(`/monitors?${params}`, 15000)
  return <>
    <Head title="Monitors" text="Manage checks for websites, APIs, certificates, and scheduled jobs."
      actions={!user.preferences.demo && <button className="btn primary" onClick={add}><Plus size={17}/>New monitor</button>}/>
    <section className="panel">
      <div className="filters"><label className="search"><Search size={16}/><input aria-label="Search monitors" placeholder="Search monitors"
        value={q} onChange={(event) => { setQuery(event.target.value); setPage(1) }}/></label>
        <select aria-label="Monitor status" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1) }}>
          <option value="">All statuses</option><option value="healthy">Operational</option><option value="down">Down</option>
          <option value="degraded">Degraded</option><option value="paused">Paused</option><option value="unknown">Pending</option>
        </select>
        <select aria-label="Monitor type" value={kind} onChange={(event) => { setKind(event.target.value); setPage(1) }}>
          <option value="">All types</option>{Object.entries(kindLabel).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <select aria-label="Sort monitors" value={sort} onChange={(event) => { setSort(event.target.value); setPage(1) }}>
          <option value="newest">Newest first</option><option value="name">Name</option><option value="status">Status</option>
        </select></div>
      {!data ? <Load error={error} retry={refresh}/> : data.items.length ?
        <div className="table-wrap"><table><thead><tr><th>Service</th><th>Type</th><th>Status</th><th>Interval</th><th>Next check</th></tr></thead>
          <tbody>{data.items.map((m) => <tr key={m.id}><td><Link className="service-name" to={`/monitors/${m.id}`}>
            <ServiceIcon kind={m.kind}/><span>{m.name}<small>{m.target_host || kindLabel[m.kind]}</small></span></Link></td>
            <td>{kindLabel[m.kind]}</td><td><Badge status={m.status}/></td><td className="mono">{m.config.interval}s</td>
            <td>{formatDate(m.next_check)}</td></tr>)}</tbody></table></div> :
        <Empty title="No matching monitors" text="Change the filters or create a monitor."/>}
      {data && <Pager page={page} total={data.total} change={setPage}/>}
    </section>
  </>
}

export function MonitorForm({ monitor, user, close, done }: {
  monitor?: Monitor; user: User; close: () => void; done: (result: Monitor & { heartbeat_url?: string }) => void
}) {
  const [kind, setKind] = useState<Kind>(monitor?.kind || 'http')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const config = monitor?.config
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const num = (name: string) => Number(form.get(name))
    setError('')
    setBusy(true)
    try {
      const data: Record<string, unknown> = {
        name: form.get('name'), kind, interval: num('interval'), timeout: num('timeout') || user.default_timeout,
        failure_threshold: num('failure_threshold'), recovery_threshold: num('recovery_threshold'),
        slow_ms: num('slow_ms') || null, ssl_warning_days: num('ssl_warning_days') || 14, grace: num('grace'),
        notify: form.has('notify'), public: form.has('public'),
      }
      if (kind !== 'heartbeat') {
        const url = String(form.get('url') || '').trim()
        if (url || !monitor) data.url = url
      }
      if (kind !== 'heartbeat' && kind !== 'ssl') {
        data.method = form.get('method')
        data.expected_codes = String(form.get('expected_codes')).split(',').flatMap((item) => {
          const [first, last] = item.trim().split('-').map(Number)
          return last >= first && last - first <= 499 ? Array.from({ length: last - first + 1 }, (_, index) => first + index) : [first]
        })
        const headers = String(form.get('headers') || '').trim()
        if (headers) data.headers = JSON.parse(headers)
        const body = String(form.get('body') || '')
        if (body) data.body = body
        if (form.has('clear_body')) data.body = null
        const expected = String(form.get('expected_text') || '')
        if (expected) data.expected_text = expected
      }
      const result = await api<Monitor & { heartbeat_url?: string }>(
        monitor ? `/monitors/${monitor.id}` : '/monitors', monitor ? 'PUT' : 'POST', data)
      done(result)
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  return <Dialog title={monitor ? 'Edit monitor' : 'New monitor'} onClose={close}>
    <form className="form" onSubmit={save}>
      <div className="form-grid"><label>Monitor name<input name="name" required maxLength={100} defaultValue={monitor?.name} placeholder="Production API"/></label>
        <label>Monitor type<select value={kind} disabled={!!monitor} onChange={(event) => setKind(event.target.value as Kind)}>
          {Object.entries(kindLabel).map(([key, value]) => <option key={key} value={key}>{value}</option>)}</select></label></div>
      {kind !== 'heartbeat' && <label>Target URL<input type="url" name="url" required={!monitor} autoComplete="off"
        placeholder={monitor ? 'Leave blank to keep the current target' : 'https://api.example.com/health'}/></label>}
      {kind !== 'heartbeat' && kind !== 'ssl' && <>
        <div className="form-grid"><label>Method<select name="method" defaultValue={config?.method || 'GET'}>
          {['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'].map((method) => <option key={method}>{method}</option>)}</select></label>
          <label>Expected status codes<input name="expected_codes" required defaultValue={config?.expected_codes.length === 100 || !monitor ? '200-299' : config?.expected_codes.join(', ')}/></label></div>
        {(kind === 'keyword' || kind === 'body') && <label>{kind === 'keyword' ? 'Expected keyword' : 'Exact UTF-8 response body'}
          <textarea name="expected_text" required={!monitor} placeholder={monitor ? 'Leave blank to keep existing content' : ''}/></label>}
        <details><summary>Request headers and body</summary><div className="form-grid advanced">
          <label>Headers (JSON)<textarea name="headers" placeholder={monitor ? 'Leave blank to keep, or enter {} to clear' : '{"Authorization":"Bearer …"}'}/></label>
          <label>Request body<textarea name="body" placeholder={monitor ? 'Leave blank to keep existing body' : 'Optional request content'}/></label>
          {monitor && <label className="check-label"><input type="checkbox" name="clear_body"/>Clear stored request body</label>}</div></details>
      </>}
      <div className="form-grid">
        <label>{kind === 'heartbeat' ? 'Expected heartbeat interval (s)' : 'Check interval (s)'}
          <input name="interval" type="number" required min={user.min_interval} max="604800"
            defaultValue={Math.max(user.min_interval, config?.interval ?? user.preferences.default_interval ?? user.default_interval)}/></label>
        {kind === 'heartbeat' ? <label>Grace period (s)<input name="grace" type="number" min="0" max="86400" defaultValue={config?.grace ?? 60}/></label>
          : <label>Request timeout (s)<input name="timeout" type="number" min="1" max="30" defaultValue={config?.timeout ?? user.default_timeout}/></label>}
        <label>Consecutive failures<input name="failure_threshold" type="number" required min="1" max="10"
          defaultValue={config?.failure_threshold ?? user.preferences.failure_threshold ?? 2}/></label>
        <label>Consecutive recoveries<input name="recovery_threshold" type="number" required min="1" max="10" defaultValue={config?.recovery_threshold ?? 1}/></label>
        {kind !== 'heartbeat' && <>
          {kind !== 'ssl' && <label>Slow response threshold (ms)<input name="slow_ms" type="number" min="1" max="30000" defaultValue={config?.slow_ms ?? ''}/></label>}
          <label>SSL expiry warning (days)<input name="ssl_warning_days" type="number" min="1" max="90" defaultValue={config?.ssl_warning_days ?? 14}/></label>
        </>}
      </div>
      <label className="check-label"><input name="notify" type="checkbox" defaultChecked={config?.notify ?? user.preferences.notify ?? true}/>Send notifications</label>
      <label className="check-label"><input name="public" type="checkbox" defaultChecked={monitor?.public}/>Show this service name on the public status page</label>
      {error && <p role="alert" className="form-error">{error}</p>}
      <div className="dialog-actions"><button className="btn" type="button" onClick={close}>Cancel</button>
        <button className="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Save monitor'}</button></div>
    </form>
  </Dialog>
}

export function HeartbeatCode({ url, toast }: { url: string; toast: Toast }) {
  const [lang, setLang] = useState<'cURL' | 'Python' | 'JavaScript'>('cURL')
  const snippets = {
    cURL: `curl --fail --silent --show-error --max-time 10 -X POST "${url}"`,
    Python: `from urllib.request import Request, urlopen\n\nwith urlopen(Request("${url}", method="POST"), timeout=10) as response:\n    assert response.status == 204`,
    JavaScript: `const response = await fetch("${url}", {\n  method: "POST", signal: AbortSignal.timeout(10_000),\n});\nif (!response.ok) throw new Error("Heartbeat failed");`,
  }
  return <div><div className="actions snippet-actions">
    {(Object.keys(snippets) as (keyof typeof snippets)[]).map((item) => <button key={item}
      className={`btn ${lang === item ? 'selected' : ''}`} aria-pressed={lang === item} onClick={() => setLang(item)}>{item}</button>)}
    <button className="btn" onClick={() => { void navigator.clipboard.writeText(snippets[lang]).then(() => toast('Copied to clipboard'), () => toast('Clipboard is unavailable')) }}><Copy size={14}/>Copy</button>
  </div><pre>{snippets[lang]}</pre></div>
}

export function MonitorDetails({ user, toast, issued }: {
  user: User; toast: Toast; issued: { id: string; url: string } | null
}) {
  const { id } = useParams()
  const go = useNavigate()
  const [period, setPeriod] = useState<Period>('24h')
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [rotating, setRotating] = useState(false)
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [scenario, setScenario] = useState('down')
  const path = `/monitors/${id}`
  const { data: m, error, refresh } = useResource<DetailData>(`${path}?period=${period}&page=${page}`, 10000)
  if (!m) return <Load error={error} retry={refresh}/>
  const url = token || (issued?.id === id ? issued?.url : '')
  async function command(action: string) {
    setBusy(true)
    try {
      const response = await api<{ heartbeat_url?: string }>(`${path}/${action}`, 'POST')
      if (response?.heartbeat_url) { setToken(response.heartbeat_url); setRotating(false) }
      toast(action === 'check' ? 'Check queued' : 'Monitor updated')
      refresh()
    } catch (err) { toast((err as Error).message) }
    finally { setBusy(false) }
  }
  async function remove() {
    setBusy(true)
    try { await api(path, 'DELETE'); toast('Monitor deleted'); go('/monitors') }
    catch (err) { toast((err as Error).message) }
    finally { setBusy(false) }
  }
  const writable = !m.demo && !user.preferences.demo
  return <>
    <Link className="more back" to="/monitors"><ArrowLeft size={15}/>Monitors</Link>
    <Head title={m.name} text={m.target_host || kindLabel[m.kind]} actions={<>
      <Badge status={m.status}/>{writable && <>
        <button className="btn" disabled={busy || m.paused} onClick={() => void command('check')}><Zap size={15}/>Run check</button>
        <button className="btn" disabled={busy} onClick={() => void command(m.paused ? 'resume' : 'pause')}>
          {m.paused ? <Play size={15}/> : <Pause size={15}/>} {m.paused ? 'Resume' : 'Pause'}</button>
        <button className="btn" onClick={() => setEditing(true)}><Pencil size={15}/>Edit</button>
      </>}
    </>}/>
    {m.demo && user.preferences.demo && <section className="banner"><FlaskConical size={18}/><strong>Simulate a check</strong>
      <select aria-label="Simulation" value={scenario} onChange={(event) => setScenario(event.target.value)}>
        <option value="down">Website downtime</option><option value="http_500">HTTP 500 error</option><option value="slow">Increased response time</option>
        {m.kind === 'ssl' && <option value="ssl_expired">SSL expiration</option>}
        {m.kind === 'heartbeat' && <option value="heartbeat_missed">Missed heartbeat</option>}
        <option value="recover">Service recovery</option></select>
      <button className="btn" disabled={busy} onClick={async () => {
        setBusy(true)
        try { await api(`/demo/${id}/${scenario}`, 'POST'); refresh(); toast('Simulation recorded') }
        catch (err) { toast((err as Error).message) } finally { setBusy(false) }
      }}>Run simulation</button></section>}
    <div className="metric-grid detail-metrics">{[
      ['Uptime', percentage(m.metrics.uptime)], ['Last success', formatDate(m.last_success)],
      ['Last failure', formatDate(m.last_failure)], ['Next check', formatDate(m.next_check)],
    ].map(([label, value]) => <div className="metric" key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
    <div className="chart-grid"><Panel title="Response time" actions={<Range period={period} onChange={setPeriod}/>}>
      <Chart points={m.metrics.series} period={period}/>
    </Panel><Panel title="Availability" description={`Sampled checks over ${period}`}>
      <div className="panel-content"><Timeline points={m.metrics.series}/></div>
      <Chart points={m.metrics.series} period={period} metric="uptime"/>
    </Panel></div>
    {m.kind === 'heartbeat' && <Panel title="Heartbeat integration" description={`Last received · ${formatDate(m.heartbeat_at)}`}
      actions={writable && <button className="btn" onClick={() => setRotating(true)}>Rotate URL</button>}>
      <div className="panel-content">{url ? <HeartbeatCode url={url} toast={toast}/> :
        <p className="muted">Send a POST request after your job completes. The secret URL is shown at creation or rotation.</p>}</div>
    </Panel>}
    {m.certificate && <Panel title="TLS certificate"><dl className="facts">
      <div><dt>Domain</dt><dd>{m.certificate.domain || m.target_host || '—'}</dd></div>
      <div><dt>Issuer</dt><dd>{m.certificate.issuer || '—'}</dd></div>
      <div><dt>Valid from</dt><dd>{formatDate(m.certificate.valid_from)}</dd></div>
      <div><dt>Expires</dt><dd>{formatDate(m.certificate.expires)}</dd></div>
      <div><dt>Validity</dt><dd>{m.certificate.valid ? 'Verified' : 'Invalid'}</dd></div>
      <div><dt>Remaining</dt><dd>{m.certificate.expires ? `${Math.floor((m.certificate.expires - Date.now() / 1000) / 86400)} days` : '—'}</dd></div>
    </dl></Panel>}
    <Panel title="Check history" description="Recent HTTP statuses, response times, and errors">
      {m.checks.length ? <div className="table-wrap"><table><thead><tr><th>Timestamp</th><th>Result</th><th>HTTP</th><th>Latency</th><th>Error</th></tr></thead>
        <tbody>{m.checks.map((check, index) => <tr key={`${check.at}-${index}`}><td>{formatDate(check.at)}</td>
          <td><Badge status={check.ok ? 'healthy' : 'down'}>{check.ok ? 'Passed' : 'Failed'}</Badge></td>
          <td className="mono">{check.status_code ?? '—'}</td><td className="mono">{check.latency_ms === null ? '—' : `${check.latency_ms} ms`}</td>
          <td>{check.error?.replaceAll('_', ' ') || '—'}</td></tr>)}</tbody></table></div> : <Empty title="No checks recorded"/>}
      <Pager page={page} total={m.check_total} change={setPage}/>
    </Panel>
    <Panel title="Incident history">{m.incidents.length ? <ul className="activity-list">{m.incidents.map((item) =>
      <li key={item.id}><Link to={`/incidents/${item.id}`}>{formatDate(item.started_at)}</Link><Badge status={item.state}/></li>)}</ul>
      : <Empty title="No incidents recorded"/>}</Panel>
    <Panel title="Configuration" actions={writable && <button className="btn danger" onClick={() => setDeleting(true)}><Trash2 size={15}/>Delete monitor</button>}>
      <dl className="facts">{Object.entries({ Type: kindLabel[m.kind], Target: m.target_host || 'Heartbeat',
        Interval: `${m.config.interval}s`, Timeout: `${m.config.timeout}s`, 'Failure threshold': m.config.failure_threshold,
        'Recovery threshold': m.config.recovery_threshold, 'Response threshold': m.config.slow_ms ?? 'Disabled',
        'SSL warning': `${m.config.ssl_warning_days} days`, Notifications: m.config.notify ? 'Enabled' : 'Disabled',
        Visibility: m.public ? 'Public' : 'Private',
      }).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </Panel>
    {editing && <MonitorForm monitor={m} user={user} close={() => setEditing(false)} done={() => { setEditing(false); refresh(); toast('Monitor saved') }}/>}
    {deleting && <Dialog title="Delete monitor?" onClose={() => setDeleting(false)}><div className="panel-content">
      <p>Delete {m.name} and its check, incident, and notification history?</p>
      <div className="dialog-actions"><button className="btn" onClick={() => setDeleting(false)}>Cancel</button>
        <button className="btn danger" disabled={busy} onClick={() => void remove()}>Delete permanently</button></div></div></Dialog>}
    {rotating && <Dialog title="Rotate heartbeat URL?" onClose={() => setRotating(false)}><div className="panel-content">
      <p>Existing scripts must switch to the new secret URL immediately.</p><div className="dialog-actions">
        <button className="btn" onClick={() => setRotating(false)}>Cancel</button>
        <button className="btn primary" disabled={busy} onClick={() => void command('rotate-heartbeat')}>Rotate URL</button>
      </div></div></Dialog>}
  </>
}
