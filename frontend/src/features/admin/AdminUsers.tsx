"use client"

import { useCallback, useEffect, useState } from "react"
import { ChevronRight, Mail, ShieldOff, ShieldCheck } from "lucide-react"
import { Link, useParams } from "@/lib/router"
import { ConfirmDialog } from "@/components/ui/Modal"
import { Alert, Card, PageHead, StatusBadge, Toolbar } from "@/components/ui/common"
import { api, errorMessage } from "@/lib/api"
import { formatDate, formatDateTime } from "@/lib/format"

type Feedback = { id: number; reason: string | null; rating: number | null; additional_feedback: string | null; created_at: string }
type AdminUserRow = { id: number; full_name: string; email: string; status: string; created_at: string; deleted_at?: string | null; building_count: number }
type AdminUserDetail = AdminUserRow & {
  buildings: { id: number; name: string; provider: string; status: string; customer_id_masked: string; bill_records: number; retrieval_status: string }[]
  deactivation_feedback: Feedback[]
}

export function AdminUsers() {
  const [q, setQ] = useState("")
  const [status, setStatus] = useState("")
  const [rows, setRows] = useState<AdminUserRow[] | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    const timer = window.setTimeout(() => {
      api<AdminUserRow[]>(`/admin/users?q=${encodeURIComponent(q)}&status=${status}`).then((r) => { setRows(r); setError("") }).catch((e) => setError(errorMessage(e)))
    }, 250)
    return () => window.clearTimeout(timer)
  }, [q, status])
  return (
    <>
      <PageHead title="User Management" desc="Search accounts, suspend or lift suspensions, and help owners restore deactivated accounts." />
      {error && <Alert tone="error">{error}</Alert>}
      <Toolbar search={q} setSearch={setQ} placeholder="Search by name or email">
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by status">
          <option value="">All statuses</option>
          <option value="ACTIVE">Active</option>
          <option value="INACTIVE">Suspended</option>
          <option value="DEACTIVATED">Deactivated by owner</option>
        </select>
      </Toolbar>
      <Card title="User accounts" sub={rows ? `${rows.length} matching account(s)` : "Loading…"}>
        <div className="table-wrap">
          <table>
            <thead><tr><th>User</th><th>Status</th><th>Buildings</th><th>Registered</th><th><span className="sr-only">Open</span></th></tr></thead>
            <tbody>
              {rows?.map((u) => (
                <tr key={u.id}>
                  <td><b>{u.full_name}</b><small className="block">{u.email}</small></td>
                  <td><StatusBadge status={u.status === "INACTIVE" ? "SUSPENDED" : u.status} /></td>
                  <td>{u.building_count}</td>
                  <td>{formatDate(u.created_at)}</td>
                  <td><Link aria-label={`Open ${u.full_name}`} to={`/admin/users/${u.id}`}><ChevronRight /></Link></td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows && !rows.length && <p className="muted">No user accounts found.</p>}
        </div>
      </Card>
    </>
  )
}

type Pending = { kind: "suspend" | "reactivate" | "restore-email" }

export function AdminUser() {
  const { id } = useParams()
  const [user, setUser] = useState<AdminUserDetail | null>(null)
  const [error, setError] = useState("")
  const [message, setMessage] = useState("")
  const [pending, setPending] = useState<Pending | null>(null)
  const [busy, setBusy] = useState(false)
  const [reason, setReason] = useState("")
  useEffect(() => { api<{ suspension_reason: string }>("/support").then((r) => setReason(r.suspension_reason)).catch(() => setReason("")) }, [])
  const load = useCallback(() => api<AdminUserDetail>(`/admin/users/${id}`).then(setUser).catch((e) => setError(errorMessage(e))), [id])
  useEffect(() => { load() }, [load])

  const run = async () => {
    if (!pending || !user) return
    setBusy(true); setError(""); setMessage("")
    try {
      if (pending.kind === "restore-email") {
        const r = await api<{ message: string }>(`/admin/users/${user.id}/send-restoration-email`, { method: "POST" })
        setMessage(r.message)
      } else {
        await api(`/admin/users/${user.id}/status`, { method: "PATCH", body: JSON.stringify({ status: pending.kind === "suspend" ? "INACTIVE" : "ACTIVE" }) })
        setMessage(pending.kind === "suspend" ? "The account is suspended, all of its sessions were signed out, and the user was emailed the reason." : "The suspension was lifted and the user was emailed. They can sign in again.")
        await load()
      }
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
      setPending(null)
    }
  }

  if (!user) return <><PageHead title="User details" desc="Loading account details." />{error && <Alert tone="error">{error}</Alert>}</>
  const action =
    user.status === "ACTIVE" ? <button className="button destructive" onClick={() => setPending({ kind: "suspend" })}><ShieldOff /> Suspend account</button>
      : user.status === "INACTIVE" ? <button className="button primary" onClick={() => setPending({ kind: "reactivate" })}><ShieldCheck /> Lift suspension</button>
        : <button className="button secondary" onClick={() => setPending({ kind: "restore-email" })}><Mail /> Send restoration email</button>

  return (
    <>
      <PageHead title={user.full_name} desc={user.email} actions={<>{action}<Link className="button secondary" to="/admin/users">Back</Link></>} />
      {message && <Alert tone="success" onClose={() => setMessage("")}>{message}</Alert>}
      {error && <Alert tone="error" onClose={() => setError("")}>{error}</Alert>}
      {user.status === "DEACTIVATED" && (
        <Alert tone="info">The owner deactivated this account. Only the owner can restore it by verifying a code sent to their email; you can send them that email.</Alert>
      )}
      <div className="profile-grid">
        <Card title="Account information">
          <dl className="detail-list">
            <div><dt>Name</dt><dd>{user.full_name}</dd></div>
            <div><dt>Email</dt><dd>{user.email}</dd></div>
            <div><dt>Status</dt><dd><StatusBadge status={user.status === "INACTIVE" ? "SUSPENDED" : user.status} /></dd></div>
            <div><dt>Registered</dt><dd>{formatDateTime(user.created_at)}</dd></div>
            {user.deleted_at && <div><dt>Deactivated on</dt><dd>{formatDateTime(user.deleted_at)}</dd></div>}
          </dl>
        </Card>
        <Card title="Buildings" sub={`${user.buildings.length} registered`}>
          <div className="detail-list">
            {user.buildings.map((b) => <div key={b.id}><dt>{b.name}<small className="block muted">{b.provider} · {b.customer_id_masked} · {b.bill_records} bill record(s)</small></dt><dd><StatusBadge status={b.status} /></dd></div>)}
            {!user.buildings.length && <p className="muted">No buildings registered.</p>}
          </div>
        </Card>
      </div>
      <Card title="Deactivation feedback" sub="Optional feedback given when the account was deactivated">
        <div className="log-list">
          {user.deactivation_feedback.map((f) => <div key={f.id}><span className="log-icon"><Mail /></span><span><b>{f.reason || "No reason given"}{f.rating !== null ? ` · ${f.rating}/5` : ""}</b><small>{f.additional_feedback || "No additional comments."}</small></span><time>{formatDateTime(f.created_at)}</time></div>)}
          {!user.deactivation_feedback.length && <p className="muted">No feedback submitted.</p>}
        </div>
      </Card>
      {pending && (
        <ConfirmDialog
          title={pending.kind === "suspend" ? `Suspend ${user.full_name}?` : pending.kind === "reactivate" ? `Lift suspension for ${user.full_name}?` : `Send a restoration email to ${user.email}?`}
          confirmLabel={pending.kind === "suspend" ? "Suspend account" : pending.kind === "reactivate" ? "Lift suspension" : "Send email"}
          destructive={pending.kind === "suspend"} busy={busy} close={() => setPending(null)} confirm={run}>
          <p>
            {pending.kind === "suspend" && "The user is signed out everywhere and cannot sign in until you lift the suspension. Their buildings and bills are kept. They will receive an email with this reason:"}
            {pending.kind === "reactivate" && "The user will be able to sign in again with their existing password, and will receive an email saying so."}
            {pending.kind === "restore-email" && "The owner receives a 6-digit code. The account stays deactivated until the owner enters the code and chooses a new password."}
          </p>
          {pending.kind === "suspend" && reason && <blockquote className="reason-quote">{reason}</blockquote>}
        </ConfirmDialog>
      )}
    </>
  )
}
