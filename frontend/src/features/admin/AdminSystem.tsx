"use client"

import { useCallback, useEffect, useState } from "react"
import { Activity, Database, Globe, Mail, MonitorCog, RefreshCw } from "lucide-react"
import { Alert, Card, PageHead, Toolbar } from "@/components/ui/common"
import { api, errorMessage } from "@/lib/api"
import { formatDateTime } from "@/lib/format"

type SystemStatus = {
  checked_at: string
  database: { ok: boolean; latency_ms: number; migration: string }
  email: { ok: boolean; detail: string }
  chromium: { ok: boolean; detail: string }
  retrieval: { success_24h: number; failed_24h: number; in_progress: number; max_concurrent: number; timeout_seconds: number; last_failure: { message: string; created_at: string } | null }
  configuration: { providers: Record<string, { url: string; customer_id_length: number }>; upload_max_mb: number; cookie_secure: boolean; access_token_minutes: number; refresh_token_days: number; frontend_url: string }
}

function useSystemStatus() {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  const load = useCallback(() => {
    setLoading(true)
    setError("")
    api<SystemStatus>("/admin/system-status").then(setStatus).catch((e) => setError(errorMessage(e))).finally(() => setLoading(false))
  }, [])
  useEffect(load, [load])
  return { status, error, loading, load }
}

function Row({ icon, title, detail, ok }: { icon: React.ReactNode; title: string; detail: string; ok: boolean }) {
  return (
    <div className="setting-row">
      <span>{icon}<span><b>{title}</b><small>{detail}</small></span></span>
      <span className={`badge ${ok ? "success" : "warning"}`}>{ok ? "Operational" : "Attention"}</span>
    </div>
  )
}

export function Monitoring() {
  const { status, error, loading, load } = useSystemStatus()
  return (
    <>
      <PageHead title="System Status" desc="Live checks of the services EnergiQ depends on." actions={<button className="button secondary" onClick={load} disabled={loading}><RefreshCw className={loading ? "spin" : ""} /> Check again</button>} />
      {error && <Alert tone="error">{error}</Alert>}
      {status && (
        <>
          <Card title="Services" sub={`Checked ${formatDateTime(status.checked_at)}`}>
            <Row icon={<Database />} title="PostgreSQL database" ok={status.database.ok} detail={`Responded in ${status.database.latency_ms} ms · migration ${status.database.migration}`} />
            <Row icon={<Mail />} title="Email (verification codes)" ok={status.email.ok} detail={status.email.detail} />
            <Row icon={<MonitorCog />} title="Chromium for automatic retrieval" ok={status.chromium.ok} detail={status.chromium.detail} />
          </Card>
          <Card title="Bill retrieval (last 24 hours)">
            <dl className="detail-list">
              <div><dt>Successful retrievals and uploads</dt><dd>{status.retrieval.success_24h}</dd></div>
              <div><dt>Failed attempts</dt><dd>{status.retrieval.failed_24h}</dd></div>
              <div><dt>Open portal sessions</dt><dd>{status.retrieval.in_progress} (max {status.retrieval.max_concurrent} at once)</dd></div>
              <div><dt>Most recent failure</dt><dd>{status.retrieval.last_failure ? `${status.retrieval.last_failure.message} (${formatDateTime(status.retrieval.last_failure.created_at)})` : "None"}</dd></div>
            </dl>
          </Card>
        </>
      )}
    </>
  )
}

export function ActivityLogs() {
  const [q, setQ] = useState("")
  const [logs, setLogs] = useState<{ id: number; action_type: string; description: string; administrator_email: string; target_entity: string; target_entity_id: string; created_at: string }[] | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    const timer = window.setTimeout(() => {
      api<typeof logs>(`/admin/activity-logs?q=${encodeURIComponent(q)}`).then(setLogs).catch((e) => setError(errorMessage(e)))
    }, 250)
    return () => window.clearTimeout(timer)
  }, [q])
  return (
    <>
      <PageHead title="Activity Logs" desc="Administrative actions with the acting administrator and target. Passwords, codes and tokens are never logged." />
      {error && <Alert tone="error">{error}</Alert>}
      <Toolbar search={q} setSearch={setQ} placeholder="Search actions or descriptions" />
      <Card title="Recorded actions" sub={logs ? `${logs.length} entr${logs.length === 1 ? "y" : "ies"}` : "Loading…"}>
        <div className="log-list">
          {logs?.map((x) => (
            <div key={x.id}>
              <span className="log-icon"><Activity /></span>
              <span><b>{x.action_type.replace(/_/g, " ")}</b><small>{x.description} · by {x.administrator_email}</small></span>
              <time>{formatDateTime(x.created_at)}</time>
            </div>
          ))}
          {logs && !logs.length && <p className="muted">No administrative actions recorded yet.</p>}
        </div>
      </Card>
    </>
  )
}

export function AdminSettings() {
  const { status, error } = useSystemStatus()
  const c = status?.configuration
  return (
    <>
      <PageHead title="System Settings" desc="Current configuration (read-only). Change these values in the server's .env file and restart the API." />
      {error && <Alert tone="error">{error}</Alert>}
      {c && (
        <div className="settings-stack">
          <Card title="Electricity providers">
            {Object.entries(c.providers).map(([code, p]) => (
              <div className="setting-row" key={code}><span><Globe /><span><b>{code}</b><small>{p.url} · Customer ID: {p.customer_id_length} digits</small></span></span><span className="badge success">Enabled</span></div>
            ))}
          </Card>
          <Card title="Security and limits">
            <dl className="detail-list">
              <div><dt>Access token lifetime</dt><dd>{c.access_token_minutes} minutes</dd></div>
              <div><dt>Refresh session lifetime</dt><dd>{c.refresh_token_days} days</dd></div>
              <div><dt>Secure cookies (HTTPS only)</dt><dd>{c.cookie_secure ? "Enabled" : "Disabled (development)"}</dd></div>
              <div><dt>Maximum PDF upload size</dt><dd>{c.upload_max_mb} MB</dd></div>
              <div><dt>Portal timeout</dt><dd>{status?.retrieval.timeout_seconds} seconds</dd></div>
              <div><dt>Frontend address</dt><dd>{c.frontend_url}</dd></div>
            </dl>
          </Card>
        </div>
      )}
    </>
  )
}
