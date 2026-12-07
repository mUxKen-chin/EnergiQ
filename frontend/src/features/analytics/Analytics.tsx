"use client"

import { useEffect, useState } from "react"
import { TrendingUp } from "lucide-react"
import { Chart, ChartType } from "@/components/charts/Chart"
import { BuildingSelect } from "@/components/ui/BuildingSelect"
import { Card, Empty, MiniStat, PageHead } from "@/components/ui/common"
import { api } from "@/lib/api"
import { moneyOr, unitsOr } from "@/lib/format"
import { BuildingSummary } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

const TABS: { label: string; type: ChartType; sub: string }[] = [
  { label: "Bill Trends", type: "bill", sub: "Payable amount per billing month" },
  { label: "Consumption", type: "units", sub: "Units (kWh) per billing month" },
  { label: "Cost per Unit", type: "rate", sub: "Payable amount ÷ units per billing month (includes taxes and adjustments)" },
]

export function Analytics() {
  const [tab, setTab] = useState(TABS[0])
  const { activeBuilding, buildings } = useEnergiq()
  const [summaries, setSummaries] = useState<BuildingSummary[]>([])
  const bills = activeBuilding?.bills || []
  const records = buildings.reduce((n, b) => n + b.bills.length, 0)
  useEffect(() => {
    api<{ buildings: BuildingSummary[] }>("/dashboard/overview").then((d) => setSummaries(d.buildings)).catch(() => setSummaries([]))
  }, [records])
  const summary = summaries.find((s) => s.id === activeBuilding?.id)
  const priced = bills.filter((x) => x.amount != null)
  const highest = priced.slice().sort((a, b) => (b.amount || 0) - (a.amount || 0))[0]
  const lowest = priced.slice().sort((a, b) => (a.amount || 0) - (b.amount || 0))[0]
  const shown = Math.min(bills.length, 13)

  return (
    <>
      <PageHead title="Energy Analytics" desc="Trends calculated only from the bills stored for each building." actions={<BuildingSelect className="mobile-only" />} />
      {!activeBuilding ? (
        <Card title="No buildings yet"><Empty title="Nothing to analyse yet">Add a building and retrieve its bill to see analytics.</Empty></Card>
      ) : (
        <>
          <div className="tabs" role="tablist">
            {TABS.map((x) => (
              <button role="tab" aria-selected={tab.label === x.label} className={tab.label === x.label ? "active" : ""} onClick={() => setTab(x)} key={x.label}>{x.label}</button>
            ))}
          </div>
          <section className="summary-row">
            <MiniStat label="12-month average bill" value={moneyOr(summary?.average_amount_12m)} />
            <MiniStat label="Highest bill" value={highest ? `${highest.month} · ${moneyOr(highest.amount)}` : "Not available"} />
            <MiniStat label="Lowest bill" value={lowest ? `${lowest.month} · ${moneyOr(lowest.amount)}` : "Not available"} />
          </section>
          <div className="two-col">
            <Card title={tab.label} sub={`${activeBuilding.name} · ${shown ? `last ${shown} billing month${shown === 1 ? "" : "s"}` : "no records"} · ${tab.sub}`}>
              <Chart type={tab.type} building={activeBuilding} />
            </Card>
            <Card title="Summary">
              {bills.length ? (
                <>
                  <div className="insight">
                    <TrendingUp />
                    <div>
                      <b>{bills.length} stored billing month{bills.length === 1 ? "" : "s"}</b>
                      <p>
                        {summary?.change_vs_previous_pct != null
                          ? `The latest bill (${summary.latest_month}) is ${Math.abs(summary.change_vs_previous_pct).toFixed(1)}% ${summary.change_vs_previous_pct >= 0 ? "higher" : "lower"} than the previous month.`
                          : "At least two months are needed to compare bills."}
                      </p>
                    </div>
                  </div>
                  <dl className="detail-list">
                    <div><dt>12-month total</dt><dd>{moneyOr(summary?.total_amount_12m)}</dd></div>
                    <div><dt>12-month units</dt><dd>{unitsOr(summary?.total_units_12m)}</dd></div>
                    <div><dt>Average units per month</dt><dd>{unitsOr(summary?.average_units_12m != null ? Math.round(summary.average_units_12m) : null)}</dd></div>
                    <div><dt>Average cost per unit</dt><dd>{summary?.average_cost_per_unit != null ? `PKR ${summary.average_cost_per_unit.toFixed(2)}` : "Not available"}</dd></div>
                  </dl>
                </>
              ) : <Empty title="No bill records yet">Retrieve or upload a bill for this building first.</Empty>}
              <div className="method"><b>About these figures</b><p>All values come from stored bills. Forecasting, anomaly detection and carbon estimates are planned for a later phase and are not calculated here.</p></div>
            </Card>
          </div>
        </>
      )}
    </>
  )
}
