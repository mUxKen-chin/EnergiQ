"use client"

import { useEffect, useState } from "react"
import { BarChart3, Gauge, WalletCards } from "lucide-react"
import { Link, Navigate, useParams } from "@/lib/router"
import { Chart } from "@/components/charts/Chart"
import { BillTable } from "@/components/data-display/BillTable"
import { Alert, Card, Kpi, PageHead } from "@/components/ui/common"
import { RetrievalLine, RetrieveButton, UploadButton } from "@/features/buildings/BuildingActions"
import { api } from "@/lib/api"
import { formatDateTime, methodLabel, moneyOr, unitsOr } from "@/lib/format"
import { useEnergiq } from "@/state/energiq-context"

type Attempt = { id: number; method: string; status: string; message: string; created_at: string }

export function BuildingDetail() {
  const { buildings } = useEnergiq()
  const { id } = useParams()
  const b = buildings.find((x) => String(x.id) === id)
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")
  const [attempts, setAttempts] = useState<Attempt[]>([])
  const retrievalStamp = b?.retrieval.updated_at
  useEffect(() => {
    if (b) api<Attempt[]>(`/buildings/${b.id}/retrieval-attempts`).then(setAttempts).catch(() => setAttempts([]))
  }, [b?.id, retrievalStamp, b?.bills.length]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!b) return <Navigate to="/buildings" replace />
  const latest = b.bills[0]
  return (
    <>
      <PageHead title={b.name} desc={`${b.city || "City not set"} · ${b.provider} · Customer ID ${b.customer_id}`}
        actions={<><RetrieveButton building={b} onMessage={setMessage} onError={setError} /><UploadButton building={b} onMessage={setMessage} onError={setError} /><Link className="button secondary" to="/buildings">Back</Link></>} />
      {message && <Alert tone="success" onClose={() => setMessage("")}>{message}</Alert>}
      {error && <Alert tone="error" onClose={() => setError("")}>{error}</Alert>}
      <RetrievalLine building={b} card />
      <section className="kpi-grid">
        <Kpi icon={<WalletCards />} title="Latest payable amount" value={moneyOr(latest?.amount)} note={latest?.month} />
        <Kpi icon={<BarChart3 />} title="Units consumed" value={unitsOr(latest?.units)} tone="blue" note={latest?.month} />
        <Kpi icon={<WalletCards />} title="Stored bill records" value={`${b.bills.length}`} tone="amber" />
        <Kpi icon={<Gauge />} title="Building status" value={b.status === "ACTIVE" ? "Active" : "Inactive"} tone="blue" />
      </section>
      <div className="two-col">
        <Card title="Bill trend" sub="Payable amount per month from stored records"><Chart type="bill" building={b} /></Card>
        <Card title="Retrieval and upload history" sub="Most recent first">
          <div className="log-list compact-log">
            {attempts.slice(0, 8).map((a) => (
              <div key={a.id}><span className={`status-dot ${a.status === "FAILED" ? "degraded" : ""}`} /><span><b>{methodLabel(a.method)} · {a.status === "SUCCESS" ? "Succeeded" : "Failed"}</b><small>{a.message}</small></span><time>{formatDateTime(a.created_at)}</time></div>
            ))}
            {!attempts.length && <p className="muted">No retrieval attempts yet.</p>}
          </div>
        </Card>
      </div>
      <Card title="Bills" sub="Full bills can be downloaded while the provider still publishes them"><BillTable rows={b.bills} onError={setError} /></Card>
    </>
  )
}
