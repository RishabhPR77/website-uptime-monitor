import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Activity, Bell, BookOpen, CircleAlert, ExternalLink, FlaskConical, LayoutDashboard, LogOut,
  Menu, Moon, PanelLeftClose, PanelLeftOpen, Settings as SettingsIcon, Sun, X } from 'lucide-react'
import { api, session, useResource, type User } from './api'
import { Dashboard } from './dashboard'
import { MonitorDetails, MonitorForm, MonitorList, type Toast } from './monitors'
import { Docs, IncidentDetails, Incidents, Notifications, PublicStatus, Settings } from './pages'
import { Brand, Load } from './ui'
import './styles.css'

const nav = [
  { path: '/', label: 'Overview', icon: LayoutDashboard },
  { path: '/monitors', label: 'Monitors', icon: Activity },
  { path: '/incidents', label: 'Incidents', icon: CircleAlert },
  { path: '/notifications', label: 'Notifications', icon: Bell },
  { path: '/settings', label: 'Settings', icon: SettingsIcon },
  { path: '/docs', label: 'Documentation', icon: BookOpen },
]

function Login({ onUser }: { onUser: (user: User) => void }) {
  const { data: options } = useResource<{ registration_enabled: boolean }>('/auth/options')
  const [register, setRegister] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true); setError('')
    try {
      const user = await api<User>(register ? '/auth/register' : '/auth/login', 'POST',
        { email: data.get('email'), password: data.get('password') })
      onUser(user)
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  return <main className="auth"><div className="auth-card"><Brand/><h1>{register ? 'Create your account' : 'Welcome back'}</h1>
    <p>Detect downtime. Alert instantly.</p>
    <form onSubmit={submit} className="form auth-form">
      <label>Email<input name="email" type="email" autoComplete="email" required placeholder="you@example.com"/></label>
      <label>Password<input name="password" type="password" autoComplete={register ? 'new-password' : 'current-password'}
        minLength={12} maxLength={128} required placeholder={register ? 'At least 12 characters' : 'Enter your password'}/></label>
      {error && <p role="alert" className="form-error">{error}</p>}
      <button className="btn primary" disabled={busy}>{busy ? 'Please wait…' : register ? 'Create account' : 'Sign in'}</button>
    </form>
    {options?.registration_enabled && <button className="text-button" onClick={() => { setRegister(!register); setError('') }}>
      {register ? 'Already have an account? Sign in' : 'New to UptimeGuard? Create an account'}</button>}
  </div></main>
}

function useTheme(preference: string) {
  const [systemDark, setSystemDark] = useState(window.matchMedia('(prefers-color-scheme: dark)').matches)
  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const changed = (event: MediaQueryListEvent) => setSystemDark(event.matches)
    media.addEventListener('change', changed)
    return () => media.removeEventListener('change', changed)
  }, [])
  const theme = preference === 'system' ? (systemDark ? 'dark' : 'light') : preference
  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])
  return theme
}

function Workspace({ user, onUser, toast }: { user: User; onUser: (value: User | null) => void; toast: Toast }) {
  const [collapsed, setCollapsed] = useState(false)
  const [mobile, setMobile] = useState(false)
  const [creating, setCreating] = useState(false)
  const [issued, setIssued] = useState<{ id: string; url: string } | null>(null)
  const [override, setOverride] = useState('')
  const theme = useTheme(override || user.preferences.theme || 'dark')
  const path = useLocation().pathname
  const navigate = useNavigate()
  const page = nav.find((item) => path === item.path || (item.path !== '/' && path.startsWith(item.path + '/')))
  const display = user.preferences.name || user.email.split('@')[0]
  const add = () => setCreating(true)
  async function logout() {
    try { await api('/auth/logout', 'POST'); onUser(null) }
    catch (err) { toast((err as Error).message) }
  }
  return <div className={`app-shell ${collapsed ? 'collapsed' : ''}`}>
    <a className="skip-link" href="#main-content">Skip to content</a>
    {mobile && <button className="nav-backdrop" aria-label="Close navigation" onClick={() => setMobile(false)}/>}
    <aside className={`sidebar ${mobile ? 'open' : ''}`} aria-label="Sidebar">
      <Link to="/" onClick={() => setMobile(false)} aria-label="UptimeGuard overview"><Brand/></Link>
      <div className="workspace-label"><span className="workspace-mark">U</span><div><strong>Workspace</strong><small>{user.preferences.demo ? 'Demo environment' : 'Personal account'}</small></div></div>
      <nav aria-label="Main navigation"><div className="nav-section">MONITORING</div>
        {nav.slice(0, 4).map(({ path, label, icon: Icon }) => <NavLink key={path} to={path} end={path === '/'} aria-label={label}
          title={label} onClick={() => setMobile(false)}><Icon size={18}/><span>{label}</span></NavLink>)}
        <div className="nav-section">WORKSPACE</div>
        <NavLink to={`/status/${user.slug}`} title="Public status" aria-label="Public status"><ExternalLink size={18}/><span>Public status</span></NavLink>
        {nav.slice(4).map(({ path, label, icon: Icon }) => <NavLink key={path} to={path} aria-label={label}
          title={label} onClick={() => setMobile(false)}><Icon size={18}/><span>{label}</span></NavLink>)}
      </nav>
      <div className="account"><span className="avatar">{display.slice(0, 2).toUpperCase()}</span><div><strong>{display}</strong>
        <small>{user.email}</small></div><button className="icon-btn plain" aria-label="Sign out" title="Sign out" onClick={() => void logout()}><LogOut size={17}/></button></div>
    </aside>
    <div className="app-body">
      <div className="topbar"><div className="topbar-left">
        <button className="plain icon-btn desktop-toggle" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen size={19}/> : <PanelLeftClose size={19}/>}</button>
        <button className="plain icon-btn mobile-toggle" aria-label="Open navigation" onClick={() => setMobile(true)}><Menu size={21}/></button>
        <span>Workspace</span><span className="slash">/</span><strong>{page?.label || 'Overview'}</strong></div>
        <div className="actions"><button className="icon-btn plain" aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          onClick={() => setOverride(theme === 'dark' ? 'light' : 'dark')}>
          {theme === 'dark' ? <Sun size={18}/> : <Moon size={18}/>}</button>
          <Link className="icon-btn plain" to="/notifications" aria-label="Notification center"><Bell size={18}/></Link></div>
      </div>
      <main className="content" id="main-content">
        {user.preferences.demo && <div className="banner"><FlaskConical size={17}/><strong>Demo mode</strong><span>Simulated services and alerts</span>
          <Link className="more" to="/settings">Manage demo</Link></div>}
        <Routes key={String(user.preferences.demo)}>
          <Route index element={<Dashboard user={user} add={add}/>}/>
          <Route path="/monitors" element={<MonitorList user={user} add={add}/>}/>
          <Route path="/monitors/:id" element={<MonitorDetails user={user} toast={toast} issued={issued}/>}/>
          <Route path="/incidents" element={<Incidents/>}/>
          <Route path="/incidents/:id" element={<IncidentDetails toast={toast}/>}/>
          <Route path="/notifications" element={<Notifications toast={toast}/>}/>
          <Route path="/settings" element={<Settings user={user} update={(value) => { setOverride(''); onUser(value) }} toast={toast}/>}/>
          <Route path="/docs" element={<Docs toast={toast}/>}/>
          <Route path="*" element={<Navigate to="/" replace/>}/>
        </Routes>
      </main>
    </div>
    {creating && <MonitorForm user={user} close={() => setCreating(false)} done={(monitor) => {
      setCreating(false)
      if (monitor.heartbeat_url) setIssued({ id: monitor.id, url: monitor.heartbeat_url })
      navigate(`/monitors/${monitor.id}`)
      toast('Monitor created')
    }}/>}
  </div>
}

function PrivateApp() {
  const [user, setUser] = useState<User | null | undefined>(undefined)
  const [message, setMessage] = useState('')
  const timer = useRef<number>(0)
  function onUser(value: User | null) { session(value); setUser(value) }
  function toast(text: string) {
    window.clearTimeout(timer.current)
    setMessage(text)
    timer.current = window.setTimeout(() => setMessage(''), 4500)
  }
  useEffect(() => {
    let mounted = true
    api<User>('/auth/me').then((value) => { if (mounted) onUser(value) }, () => { if (mounted) onUser(null) })
    return () => { mounted = false }
  }, [])
  if (user === undefined) return <main className="public-shell"><Brand/><Load retry={() => window.location.reload()}/></main>
  return <>
    {user ? <Workspace user={user} onUser={onUser} toast={toast}/> : <Login onUser={onUser}/>}
    {message && <div className="toast" role="status">{message}<button aria-label="Dismiss message" className="plain icon-btn" onClick={() => setMessage('')}><X size={15}/></button></div>}
  </>
}

createRoot(document.getElementById('root')!).render(<BrowserRouter><Routes>
  <Route path="/status/:slug" element={<PublicStatus/>}/><Route path="*" element={<PrivateApp/>}/>
</Routes></BrowserRouter>)
