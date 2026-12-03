"use client"

import { ReactNode } from "react"
import { AlertTriangle, CheckCircle2, Info, Search, TrendingDown, TrendingUp } from "lucide-react"

export function PageHead({ title, desc, actions }: { title: string; desc: string; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <div className="title-line">
          <h1>{title}</h1>
        </div>
        <p>{desc}</p>
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  )
}

export function Avatar({ name }: { name: string }) {
  return <span className="avatar" aria-hidden="true">{name}</span>
}

export function Card({ title, sub, action, children, className = "" }: { title: string; sub?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      <header>
        <div>
          <h2>{title}</h2>
          {sub && <p>{sub}</p>}
        </div>
        {action}
      </header>
      <div className="card-body">{children}</div>
    </section>
  )
}

/** Search box plus optional real filter controls passed as children. */
export function Toolbar({ search, setSearch, placeholder = "Search", children }: { search: string; setSearch: (s: string) => void; placeholder?: string; children?: ReactNode }) {
  return (
    <div className="toolbar">
      <label className="search">
        <Search aria-hidden="true" />
        <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={placeholder} aria-label={placeholder} />
      </label>
      {children}
    </div>
  )
}

export function MiniStat({ label, value, warn = false }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="mini-stat">
      <span>{label}</span>
      <b className={warn ? "warning-text" : ""}>{value}</b>
    </div>
  )
}

export function Kpi({ icon, title, value, unit, trend, tone = "green", note }: { icon: ReactNode; title: string; value: string | number; unit?: string; trend?: number | null; tone?: string; note?: string }) {
  return (
    <article className="kpi">
      <div className={`kpi-icon ${tone}`}>{icon}</div>
      <div className="kpi-label">{title}</div>
      <div className="kpi-value">
        {value} {unit && <small>{unit}</small>}
      </div>
      {trend != null && (
        <div className={`trend ${trend > 0 ? "up" : "down"}`}>
          {trend > 0 ? <TrendingUp /> : <TrendingDown />}
          {trend > 0 ? "+" : ""}
          {trend.toFixed(1)}% vs previous bill
        </div>
      )}
      {note && <div className="kpi-note">{note}</div>}
    </article>
  )
}

export function Alert({ tone, children, onClose }: { tone: "error" | "success" | "info" | "warning"; children: ReactNode; onClose?: () => void }) {
  const Icon = tone === "error" || tone === "warning" ? AlertTriangle : tone === "success" ? CheckCircle2 : Info
  return (
    <div className={`alert ${tone}`} role={tone === "error" ? "alert" : "status"}>
      <Icon size={17} aria-hidden="true" />
      <span className="alert-text">{children}</span>
      {onClose && (
        <button type="button" className="alert-close" onClick={onClose} aria-label="Dismiss message">
          ×
        </button>
      )}
    </div>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "ACTIVE" || status === "SUCCESS" ? "success"
      : status === "FAILED" ? "error"
        : status === "INACTIVE" || status === "SUSPENDED" || status === "PENDING" || status === "RUNNING" ? "warning"
          : "neutral"
  const label: Record<string, string> = { PENDING: "Queued", RUNNING: "Retrieving", SUCCESS: "Retrieved", FAILED: "Failed", IDLE: "Not retrieved" }
  return <span className={`badge ${tone}`}>{label[status] || status.charAt(0) + status.slice(1).toLowerCase()}</span>
}

export function Empty({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty-small">
      {icon}
      <b>{title}</b>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}
