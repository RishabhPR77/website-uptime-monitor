import { useCallback, useEffect, useState } from 'react'

export type Period = '24h' | '7d' | '30d'
export type ServiceStatus = 'healthy' | 'down' | 'paused' | 'degraded' | 'unknown'
export type Kind = 'http' | 'api' | 'ssl' | 'keyword' | 'body' | 'heartbeat'
export interface Preferences {
  name: string; timezone: string; theme: 'dark' | 'light' | 'system'; demo: boolean
  notify: boolean; retention_days: number; default_interval: number; failure_threshold: number
}
export interface User {
  email: string; slug: string; csrf: string; demo_enabled: boolean; min_interval: number
  default_interval: number; default_timeout: number; retention_days: number; provider: string
  preferences: Partial<Preferences>
}
export interface Point { at: number; uptime: number | null; latency_ms: number | null; checks: number }
export interface MonitorConfig {
  method: string; expected_codes: number[]; interval: number; timeout: number; failure_threshold: number
  recovery_threshold: number; slow_ms: number | null; ssl_warning_days: number; grace: number; notify: boolean
}
export interface Monitor {
  id: string; name: string; kind: Kind; target_host: string | null; status: ServiceStatus; demo: boolean
  public: boolean; paused: boolean; last_success: number | null; last_failure: number | null
  next_check: number | null; heartbeat_at: number | null; config: MonitorConfig; warning: string | null
  certificate: { domain?: string; issuer?: string; valid: boolean; valid_from?: number; expires?: number; days?: number } | null
}
export interface Incident {
  id: string; monitor_id: string; monitor_name: string; state: string; reason: string; severity: string
  started_at: number; resolved_at: number | null; acknowledged_at: number | null; assignee: string | null; downtime: number
}
export interface IncidentDetail extends Incident { timeline: { at: number; action: string; actor: string | null; note: string }[] }
export interface Notice {
  id: string; title: string; description: string; monitor_name: string; incident_id: string | null
  type: string; severity: string; status: string; timestamp: number; dispatched_at: number | null
  error: string | null; acknowledged_at: number | null; attempts: number; provider: string
}
export interface Metrics {
  uptime: number | null; latency_ms: number | null; series: Point[]; timelines: Record<string, Point[]>
}
export interface DashboardData {
  counts: Record<'total' | 'healthy' | 'down' | 'paused' | 'warnings' | 'active' | 'resolved', number>
  monitors: Monitor[]; metrics: Metrics; incidents: Incident[]; activity: Notice[]
}
export interface DetailData extends Monitor {
  metrics: Metrics; check_total: number
  checks: { at: number; ok: boolean; status_code: number | null; latency_ms: number | null; error: string | null }[]
  incidents: Pick<Incident, 'id' | 'state' | 'started_at' | 'resolved_at'>[]
}
export interface Page<T> { items: T[]; total: number }

let csrf = ''
let displayTimezone = 'UTC'
const BASE = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')
export function session(user: User | null) {
  csrf = user?.csrf || ''
  displayTimezone = user?.preferences.timezone || 'UTC'
}
export function apiUrl(path: string) { return BASE + path }

export async function api<T>(path: string, method = 'GET', data?: unknown): Promise<T> {
  const response = await fetch(apiUrl(path), {
    method, credentials: 'include',
    headers: { ...(data !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(method !== 'GET' && csrf ? { 'X-CSRF-Token': csrf } : {}) },
    body: data === undefined ? undefined : JSON.stringify(data),
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail
    throw new Error(typeof detail === 'string' ? detail :
      Array.isArray(detail) ? detail.map((item) => item.message).join('. ') : `Request failed (${response.status})`)
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function useResource<T>(path: string, poll = 0) {
  const [stored, setStored] = useState<{ path: string; data?: T; error?: string }>()
  const [version, setVersion] = useState(0)
  const refresh = useCallback(() => setVersion((value) => value + 1), [])
  useEffect(() => {
    let alive = true
    let busy = false
    async function load() {
      if (busy) return
      busy = true
      try {
        const data = await api<T>(path)
        if (alive) setStored({ path, data })
      } catch (err) {
        if (alive) setStored({ path, error: (err as Error).message })
      } finally { busy = false }
    }
    void load()
    const interval = poll ? window.setInterval(load, poll) : undefined
    return () => { alive = false; window.clearInterval(interval) }
  }, [path, poll, version])
  return { data: stored?.path === path ? stored.data : undefined,
    error: stored?.path === path ? stored.error : undefined, refresh }
}

export const statusLabel: Record<ServiceStatus, string> = {
  healthy: 'Operational', down: 'Down', paused: 'Paused', degraded: 'Degraded', unknown: 'Pending',
}
export const kindLabel: Record<Kind, string> = {
  http: 'HTTP website', api: 'REST API', ssl: 'SSL certificate', keyword: 'HTTP keyword',
  body: 'Response body', heartbeat: 'Heartbeat',
}
export const percentage = (value: number | null) => value === null ? '—' : `${value.toFixed(2)}%`
export const duration = (seconds: number) => seconds < 60 ? `${seconds}s` :
  seconds < 3600 ? `${Math.floor(seconds / 60)}m ${seconds % 60}s` :
  `${Math.floor(seconds / 3600)}h ${Math.floor(seconds / 60) % 60}m`
export function formatDate(value?: number | null) {
  return value ? new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium', timeStyle: 'short', timeZone: displayTimezone,
  }).format(value * 1000) : '—'
}
export function formatAxis(value: number, period: Period) {
  const options: Intl.DateTimeFormatOptions = period === '24h'
    ? { hour: '2-digit', minute: '2-digit' } : { month: 'short', day: 'numeric' }
  return new Intl.DateTimeFormat(undefined, { ...options, timeZone: displayTimezone }).format(value * 1000)
}
