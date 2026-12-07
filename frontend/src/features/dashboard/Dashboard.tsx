"use client"

import { useEffect, useState } from "react"
import { BarChart3, Building2, ChevronRight, Gauge, Plus, WalletCards } from "lucide-react"
import { Link } from "@/lib/router"
import { Chart } from "@/components/charts/Chart"
import { BillTable, DownloadBillButton } from "@/components/data-display/BillTable"
import { Alert, Card, Empty, Kpi, PageHead } from "@/components/ui/common"
import { RetrievalLine, RetrieveButton } from "@/features/buildings/BuildingActions"
import { api } from "@/lib/api"
import { moneyOr, unitsOr } from "@/lib/format"
import { BuildingSummary } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

export function Dashboard() {
  const { user, buildings, activeBuilding } = useEnergiq()
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")
  const [summaries, setSummaries] = useState<BuildingSummary[] | null>(null)
  const recordCount = buildings.reduce((n, b) => n + b.bills.length, 0)
  useEffect(() => {
    api<{ buildings: BuildingSummary[] }>("/dashboard/overview").then((d) => setSummaries(d.buildings)).catch(() => setSummaries(null))
  }, [recordCount, buildings.length])

  const firstName = user?.full_name.split(" ")[0] || "there"
  if (!activeBuilding)
    return (
      <>
        <PageHead title={`Welcome, ${firstName}`} desc="Add your first building to start tracking its electricity bills." actions={<Link className="button primary" to="/buildings"><Plus /> Add building</Link>} />
        <Card title="No buildings yet">
          <Empty icon={<Building2 />} title="Set up your first building" action={<Link className="button primary" to="/buildings">Add building</Link>}>
            Register a LESCO or FESCO Customer ID. You then type the picture code from the PITC portal, and EnergiQ saves the latest bill and its 12-month history.
          </Empty>
        </Card>
      </>
    )

  const latest = activeBuilding.bills[0]
  const summary = summaries?.find((s) => s.id === activeBuilding.id)
  return (
    <>
      <PageHead title={`Welcome, ${firstName}`} desc={`${activeBuilding.name} · ${activeBuilding.provider} · ${latest ? `latest bill ${latest.month}` : "no bill stored yet"}`}
        actions={<><RetrieveButton building={activeBuilding} onMessage={setMessage} onError={setError} label="Refresh bill" /><Link className="button primary" to="/buildings"><Plus /> Add building</Link></>} />
      {message && <Alert tone="success" onClose={() => setMessage("")}>{message}</Alert>}
      {error && <Alert tone="error" onClose={() => setError("")}>{error}</Alert>}
      {(!latest || activeBuilding.retrieval.status !== "SUCCESS") && <RetrievalLine building={activeBuilding} card />}
      <section className="kpi-grid">
        <Kpi icon={<WalletCards />} title="Latest payable amount" value={moneyOr(latest?.amount)} trend={summary?.change_vs_previous_pct} note={latest ? latest.month : undefined} />
        <Kpi icon={<BarChart3 />} title="Units consumed" value={latest?.units != null ? latest.units.toLocaleString() : "Not available"} unit={latest?.units != null ? "kWh" : undefined} tone="blue" note={latest?.month} />
        <Kpi icon={<WalletCards />} title="12-month average bill" value={moneyOr(summary?.average_amount_12m)} tone="amber" note={summary?.months_in_window ? `${summary.months_in_window} month(s) of records` : undefined} />
        <Kpi icon={<Gauge />} title="Average cost per unit" value={summary?.average_cost_per_unit != null ? `PKR ${summary.average_cost_per_unit.toFixed(2)}` : "Not available"} tone="blue" note="Payable ÷ units, last 12 months" />
      </section>
      <div className="dashboard-grid">
        <Card className="span-2" title="Monthly bill trend" sub="Payable amount from stored bill records"><Chart type="bill" building={activeBuilding} /></Card>
        <Card title="Monthly units" sub="Units consumed per billing month"><Chart type="units" building={activeBuilding} /></Card>
        <Card className="span-2" title="Recent bills" action={<Link to="/bills">View all bills <ChevronRight /></Link>}>
          <BillTable rows={activeBuilding.bills.slice(0, 5)} onError={setError} />
        </Card>
        <Card title="Latest bill" sub={latest ? `${latest.month} · ${latest.record_type === "BILL" ? "full bill" : "from bill history"}` : "Not available"}>
          {latest ? (
            <dl className="detail-list">
              <div><dt>Payable within due date</dt><dd>{moneyOr(latest.amount)}</dd></div>
              <div><dt>Payable after due date</dt><dd>{moneyOr(latest.amount_after_due)}</dd></div>
              <div><dt>Units</dt><dd>{unitsOr(latest.units)}</dd></div>
              {latest.downloadable && <div><dt>Original PDF</dt><dd><DownloadBillButton bill={latest} onError={setError} compact /></dd></div>}
            </dl>
          ) : <Empty title="No bill yet">Retrieve the bill or upload its PDF from My Buildings.</Empty>}
        </Card>
      </div>
      {buildings.length > 1 && (
        <Card title="Building comparison" sub="Calculated from each building's stored bills (latest 12 billing months)">
          <div className="table-wrap">
            <table>
              <thead><tr><th>Building</th><th>Latest bill</th><th>Latest units</th><th>12-month average</th><th>12-month total</th><th>Avg. PKR per kWh</th></tr></thead>
              <tbody>
                {(summaries || []).map((s) => (
                  <tr key={s.id}>
                    <td><b>{s.name}</b><small className="block muted">{s.provider} · {s.customer_id_masked}</small></td>
                    <td>{moneyOr(s.latest_amount)}<small className="block muted">{s.latest_month || ""}</small></td>
                    <td>{unitsOr(s.latest_units)}</td>
                    <td>{moneyOr(s.average_amount_12m)}</td>
                    <td>{moneyOr(s.total_amount_12m)}</td>
                    <td>{s.average_cost_per_unit != null ? s.average_cost_per_unit.toFixed(2) : "Not available"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  )
}
