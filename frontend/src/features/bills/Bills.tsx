"use client"

import { useMemo, useState } from "react"
import { Download, WalletCards } from "lucide-react"
import { BillRow, BillTable } from "@/components/data-display/BillTable"
import { Alert, Card, Empty, MiniStat, PageHead, Toolbar } from "@/components/ui/common"
import { Link } from "@/lib/router"
import { saveBlob } from "@/lib/api"
import { methodLabel, moneyOr } from "@/lib/format"
import { useEnergiq } from "@/state/energiq-context"

function exportCsv(rows: BillRow[]) {
  const header = ["Building", "Billing month", "Record type", "Units (kWh)", "Current bill (PKR)", "Payable within due date (PKR)", "Payable after due date (PKR)", "Due date", "Source"]
  const cell = (v: unknown) => {
    const s = v == null ? "" : String(v)
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const lines = rows.map((r) => [r.buildingName, r.month, r.record_type === "BILL" ? "Full bill" : "Bill history", r.units, r.current_bill, r.amount, r.amount_after_due, r.due_date, methodLabel(r.retrieval_method)].map(cell).join(","))
  const blob = new Blob(["﻿" + [header.join(","), ...lines].join("\r\n")], { type: "text/csv;charset=utf-8" })
  saveBlob(blob, `EnergiQ_bill_history_${new Date().toISOString().slice(0, 10)}.csv`)
}

export function Bills() {
  const { buildings } = useEnergiq()
  const [query, setQuery] = useState("")
  const [buildingFilter, setBuildingFilter] = useState("ALL")
  const [typeFilter, setTypeFilter] = useState("ALL")
  const [error, setError] = useState("")

  const all = useMemo<BillRow[]>(() => buildings.flatMap((b) => b.bills.map((x) => ({ ...x, buildingName: b.name }))), [buildings])
  const q = query.trim().toLowerCase()
  const rows = all
    .filter((x) => buildingFilter === "ALL" || String(x.building_id) === buildingFilter)
    .filter((x) => typeFilter === "ALL" || x.record_type === typeFilter)
    .filter((x) => !q || x.month.toLowerCase().includes(q) || (x.buildingName || "").toLowerCase().includes(q))
    .sort((a, b) => b.period.localeCompare(a.period) || (a.buildingName || "").localeCompare(b.buildingName || ""))
  const total = rows.reduce((sum, x) => sum + (x.amount || 0), 0)
  const latest = rows[0]

  if (!all.length)
    return (
      <>
        <PageHead title="Bill History" desc="Monthly billing records for all of your buildings." />
        <Card title="No bill records yet">
          <Empty icon={<WalletCards />} title="Nothing to show yet" action={<Link className="button primary" to="/buildings">Go to My Buildings</Link>}>
            Bills appear here after they are retrieved from the provider portal or uploaded as PDFs.
          </Empty>
        </Card>
      </>
    )

  return (
    <>
      <PageHead title="Bill History" desc="Monthly billing records for all of your buildings."
        actions={<button className="button secondary" onClick={() => exportCsv(rows)} disabled={!rows.length} title="Exports the records currently shown"><Download /> Export CSV</button>} />
      {error && <Alert tone="error" onClose={() => setError("")}>{error}</Alert>}
      <section className="summary-row">
        <MiniStat label="Total of shown records" value={moneyOr(total)} />
        <MiniStat label={`Latest record${latest ? ` (${latest.month})` : ""}`} value={moneyOr(latest?.amount)} />
        <MiniStat label="Records shown" value={`${rows.length} of ${all.length}`} />
      </section>
      <Toolbar search={query} setSearch={setQuery} placeholder="Search by month or building">
        <select value={buildingFilter} onChange={(e) => setBuildingFilter(e.target.value)} aria-label="Filter by building">
          <option value="ALL">All buildings</option>
          {buildings.map((b) => <option key={b.id} value={String(b.id)}>{b.name}</option>)}
        </select>
        <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} aria-label="Filter by record type">
          <option value="ALL">All records</option>
          <option value="BILL">Full bills</option>
          <option value="HISTORY">From bill history</option>
        </select>
      </Toolbar>
      <Card title="Billing records" sub="“Bill history” rows come from the 12-month table printed on a bill; only the provider's current bill can be downloaded as a PDF.">
        <BillTable rows={rows} showBuilding={buildings.length > 1} onError={setError} />
      </Card>
    </>
  )
}
