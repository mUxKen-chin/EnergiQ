"use client"

import { CSSProperties, useMemo, useState } from "react"
import { AlertTriangle, TrendingDown, TrendingUp } from "lucide-react"
import { BuildingSelect } from "@/components/ui/BuildingSelect"
import { ConfirmDialog } from "@/components/ui/Modal"
import { Card, Empty, PageHead } from "@/components/ui/common"
import { money } from "@/lib/format"
import { Building } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

const DEFAULTS = { reduction: 10, days: 30, tariff: 0, baseline: "latest" as "latest" | "average" }

type Baseline = { label: string; units: number; rate: number; bill: number }

/** Baseline from stored bills: either the latest bill, or the average of up to 12 recent months. */
export function baselineFor(building: Building | undefined, mode: "latest" | "average"): Baseline | null {
  const usable = (building?.bills || []).filter((b) => b.amount != null && b.units != null && b.units > 0)
  if (!usable.length) return null
  if (mode === "latest") {
    const b = usable[0]
    return { label: `Latest bill (${b.month})`, units: b.units!, rate: b.amount! / b.units!, bill: b.amount! }
  }
  const window = usable.slice(0, 12)
  const units = window.reduce((s, b) => s + b.units!, 0) / window.length
  const amount = window.reduce((s, b) => s + b.amount!, 0) / window.length
  return { label: `Average of ${window.length} month(s)`, units, rate: amount / units, bill: amount }
}

/** Pure scenario calculation (no trained model): units scale with the reduction, cost with the per-unit rate. */
export function simulate(base: Baseline, reductionPct: number, days: number, tariffPct: number) {
  const reduction = Math.min(Math.max(reductionPct, 0), 50) / 100
  const share = Math.min(Math.max(days, 0), 30) / 30
  const tariff = Math.min(Math.max(tariffPct, -30), 50) / 100
  const units = base.units * (1 - reduction * share)
  const rate = base.rate * (1 + tariff)
  const bill = units * rate
  return { units, rate, bill, difference: base.bill - bill, pct: ((base.bill - bill) / base.bill) * 100 }
}

export function Simulator() {
  const { activeBuilding } = useEnergiq()
  const [reduction, setReduction] = useState(DEFAULTS.reduction)
  const [days, setDays] = useState(DEFAULTS.days)
  const [tariff, setTariff] = useState(DEFAULTS.tariff)
  const [mode, setMode] = useState(DEFAULTS.baseline)
  const [confirm, setConfirm] = useState(false)
  const base = useMemo(() => baselineFor(activeBuilding, mode), [activeBuilding, mode])
  const result = useMemo(() => (base ? simulate(base, reduction, days, tariff) : null), [base, reduction, days, tariff])
  const saving = result ? result.difference >= 0 : true

  return (
    <>
      <PageHead title="What-If Simulator" desc="Explore how using less electricity, or a tariff change, could affect a bill." actions={<BuildingSelect className="mobile-only" />} />
      <div className="notice amber">
        <AlertTriangle /> Scenario results are simple calculations from your stored bills — not measurements, guarantees or AI predictions.
      </div>
      {!base || !result ? (
        <Card title="No baseline available">
          <Empty title="A bill with units and amount is needed">Retrieve or upload a bill for {activeBuilding?.name || "a building"} before running a scenario.</Empty>
        </Card>
      ) : (
        <div className="sim-grid">
          <Card title="Scenario inputs" sub={`${activeBuilding?.name} · baseline from stored bills`}>
            <div className="field">
              <label htmlFor="baseline">Baseline</label>
              <select id="baseline" value={mode} onChange={(e) => setMode(e.target.value as "latest" | "average")}>
                <option value="latest">Latest bill</option>
                <option value="average">12-month average</option>
              </select>
            </div>
            <div className="baseline">
              <span>{base.label}</span>
              <b>{money(base.bill)}</b>
              <small>{Math.round(base.units)} kWh at PKR {base.rate.toFixed(2)} per kWh (all charges included)</small>
            </div>
            <Range label="Reduce electricity use by" value={reduction} set={setReduction} min={0} max={50} suffix="%" />
            <Range label="Days in the month the reduction applies" value={days} set={setDays} min={1} max={30} suffix=" days" />
            <Range label="Change in price per unit" value={tariff} set={setTariff} min={-30} max={50} suffix="%" />
            <div className="sim-actions">
              <button className="button secondary" onClick={() => setConfirm(true)}>Reset to defaults</button>
            </div>
          </Card>
          <Card title="Scenario result" sub="Updates as you change the inputs">
            <div className="result-hero">
              <span>Estimated bill in this scenario</span>
              <b>{money(result.bill)}</b>
              <small>{saving ? <TrendingDown /> : <TrendingUp />} {Math.abs(result.pct).toFixed(1)}% {saving ? "below" : "above"} the baseline</small>
            </div>
            <div className="result-grid">
              <div><span>{saving ? "Estimated saving" : "Estimated increase"}</span><b>{money(Math.abs(result.difference))}</b></div>
              <div><span>Estimated units</span><b>{Math.round(result.units)} kWh</b></div>
            </div>
            <Compare baseline={base.bill} scenario={result.bill} />
            <div className="method">
              <b>How this is calculated</b>
              <p>
                Units = {Math.round(base.units)} × (1 − {reduction}% × {days}/30). Price per unit = PKR {base.rate.toFixed(2)} × (1 {tariff >= 0 ? "+" : "−"} {Math.abs(tariff)}%).
                Scenario bill = units × price per unit. The per-unit price is the baseline bill divided by its units, so taxes and fixed charges are spread across units;
                tariff slab changes (for example crossing 200 units) are not modelled.
              </p>
            </div>
          </Card>
        </div>
      )}
      {confirm && (
        <ConfirmDialog title="Reset scenario?" confirmLabel="Reset" close={() => setConfirm(false)}
          confirm={() => { setReduction(DEFAULTS.reduction); setDays(DEFAULTS.days); setTariff(DEFAULTS.tariff); setMode(DEFAULTS.baseline); setConfirm(false) }}>
          <p>The inputs will return to their default values.</p>
        </ConfirmDialog>
      )}
    </>
  )
}

export function Range({ label, value, set, min, max, suffix }: { label: string; value: number; set: (n: number) => void; min: number; max: number; suffix: string }) {
  const id = label.replace(/\W+/g, "-").toLowerCase()
  return (
    <div className="range">
      <div>
        <label htmlFor={id}>{label}</label>
        <output htmlFor={id}>{value}{suffix}</output>
      </div>
      <input id={id} type="range" min={min} max={max} value={value} onChange={(e) => set(Number(e.target.value))}
        style={{ "--fill": `${((value - min) / (max - min)) * 100}%` } as CSSProperties} />
      <small>Allowed range: {min}{suffix} to {max}{suffix}</small>
    </div>
  )
}

export function Compare({ baseline, scenario }: { baseline: number; scenario: number }) {
  const max = Math.max(baseline, scenario)
  return (
    <div className="compare">
      <div><span>Baseline</span><i style={{ width: `${(baseline / max) * 100}%` }} /><b>{money(baseline)}</b></div>
      <div><span>Scenario</span><i className="green" style={{ width: `${(scenario / max) * 100}%` }} /><b>{money(scenario)}</b></div>
    </div>
  )
}
