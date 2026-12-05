"use client"

import { useEffect, useState } from "react"
import { Building2, ChevronRight, RefreshCw, ShieldCheck, Users, WalletCards } from "lucide-react"
import { Link } from "@/lib/router"
import { Alert, Card, Kpi, PageHead, StatusBadge, Toolbar } from "@/components/ui/common"
import { api, errorMessage } from "@/lib/api"
import { formatDate, formatDateTime } from "@/lib/format"
import { useEnergiq } from "@/state/energiq-context"

type Stats = {
  total_users: number; active_users: number; inactive_users: number; deactivated_users: number
  total_buildings: number; active_buildings: number; inactive_buildings: number; total_bill_records: number
  retrievals_7d: { success: number; failed: number }
  deactivation_feedback_count: number; average_deactivation_rating: number | null
  recent_logs: { id: number; action: string; description: string; created_at: string }[]
}

export function AdminDashboard() {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState("")
  const load = () => { setError(""); api<Stats>("/admin/dashboard").then(setStats).catch((e) => setError(errorMessage(e))) }
  useEffect(load, [])
  const v = (n?: number) => (n == null ? "—" : n)
  return (
    <>
      <PageHead title="Admin Dashboard" desc="Live figures from the EnergiQ database." actions={<button className="button secondary" onClick={load}><RefreshCw /> Refresh</button>} />
      {error && <Alert tone="error">{error}</Alert>}
      <section className="kpi-grid">
        <Kpi icon={<Users />} title="Registered users" value={v(stats?.total_users)} />
        <Kpi icon={<Users />} title="Active users" value={v(stats?.active_users)} note={stats ? `${stats.inactive_users} suspended · ${stats.deactivated_users} deactivated` : undefined} />
        <Kpi icon={<Building2 />} title="Buildings" value={v(stats?.total_buildings)} tone="blue" note={stats ? `${stats.active_buildings} active · ${stats.inactive_buildings} inactive` : undefined} />
        <Kpi icon={<WalletCards />} title="Stored bill records" value={v(stats?.total_bill_records)} tone="amber" />
      </section>
      <div className="two-col">
        <Card title="Bill retrieval (last 7 days)">
          <dl className="detail-list">
            <div><dt>Successful retrievals and uploads</dt><dd>{v(stats?.retrievals_7d.success)}</dd></div>
            <div><dt>Failed attempts</dt><dd>{v(stats?.retrievals_7d.failed)}</dd></div>
            <div><dt>Deactivation feedback responses</dt><dd>{v(stats?.deactivation_feedback_count)}</dd></div>
            <div><dt>Average deactivation rating</dt><dd>{stats?.average_deactivation_rating != null ? `${stats.average_deactivation_rating}/5` : "No ratings"}</dd></div>
          </dl>
        </Card>
        <Card title="Recent administrative actions" action={<Link to="/admin/activity">All logs <ChevronRight /></Link>}>
          <div className="log-list">
            {stats?.recent_logs.map((x) => <div key={x.id}><span className="log-icon"><ShieldCheck /></span><span><b>{x.action.replace(/_/g, " ")}</b><small>{x.description}</small></span><time>{formatDateTime(x.created_at)}</time></div>)}
            {stats && !stats.recent_logs.length && <p className="muted">No administrative actions recorded yet.</p>}
            {!stats && !error && <p className="muted">Loading…</p>}
          </div>
        </Card>
      </div>
    </>
  )
}

type AdminBuilding = { id: number; name: string; city: string; provider: string; customer_id_masked: string; status: string; retrieval_status: string; bill_records: number; owner_id: number; owner_name: string; owner_email: string; owner_status: string; created_at: string }

export function AdminBuildings() {
  const [q, setQ] = useState("")
  const [rows, setRows] = useState<AdminBuilding[] | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    const timer = window.setTimeout(() => {
      api<AdminBuilding[]>(`/admin/buildings?q=${encodeURIComponent(q)}`).then(setRows).catch((e) => setError(errorMessage(e)))
    }, 250)
    return () => window.clearTimeout(timer)
  }, [q])
  return (
    <>
      <PageHead title="Buildings" desc="All registered electricity connections. Customer IDs are masked; bill amounts are not shown." />
      {error && <Alert tone="error">{error}</Alert>}
      <Toolbar search={q} setSearch={setQ} placeholder="Search by building, city or owner email" />
      <Card title="Registered buildings" sub={rows ? `${rows.length} building(s)` : "Loading…"}>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Building</th><th>Owner</th><th>Provider</th><th>Customer ID</th><th>Bill records</th><th>Last retrieval</th><th>Status</th><th>Added</th></tr></thead>
            <tbody>
              {rows?.map((b) => (
                <tr key={b.id}>
                  <td><b>{b.name}</b><small className="block muted">{b.city || "—"}</small></td>
                  <td><Link to={`/admin/users/${b.owner_id}`}>{b.owner_name}</Link><small className="block muted">{b.owner_email}</small></td>
                  <td>{b.provider}</td>
                  <td>{b.customer_id_masked}</td>
                  <td>{b.bill_records}</td>
                  <td><StatusBadge status={b.retrieval_status} /></td>
                  <td><StatusBadge status={b.status} /></td>
                  <td>{formatDate(b.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows && !rows.length && <p className="muted">No buildings found.</p>}
        </div>
      </Card>
    </>
  )
}

export function AdminProfile() {
  const { user } = useEnergiq()
  return (
    <>
      <PageHead title="Administrator Profile" desc="Your system administrator account." />
      <div className="profile-grid">
        <Card title="Account">
          <dl className="detail-list">
            <div><dt>Name</dt><dd>{user?.full_name}</dd></div>
            <div><dt>Email</dt><dd>{user?.email}</dd></div>
            <div><dt>Role</dt><dd>Administrator</dd></div>
          </dl>
        </Card>
        <Card title="Credentials">
          <p className="muted">The administrator account is created from the ADMIN_EMAIL and ADMIN_PASSWORD values in the server&apos;s .env file. Public registration can only create user accounts.</p>
        </Card>
      </div>
    </>
  )
}
