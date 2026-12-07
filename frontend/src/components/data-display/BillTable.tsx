"use client"

import { useState } from "react"
import { ChevronRight, Download } from "lucide-react"
import { CaptchaDialog } from "@/features/buildings/CaptchaDialog"
import { Link } from "@/lib/router"
import { formatDate, methodLabel, moneyOr, unitsOr } from "@/lib/format"
import { Bill } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

export type BillRow = Bill & { buildingName?: string }

export function DownloadBillButton({ bill, onError, compact = false }: { bill: Bill; onError: (message: string) => void; compact?: boolean }) {
  const { buildings } = useEnergiq()
  const [open, setOpen] = useState(false)
  const building = buildings.find((b) => b.id === bill.building_id)
  if (!bill.downloadable || !building) return null
  return (
    <>
      <button type="button" className={`button ${compact ? "ghost" : "secondary"}`} onClick={() => { onError(""); setOpen(true) }} disabled={open}
        title="Fetches the original bill PDF from the provider portal" aria-label={`Download ${bill.month} bill PDF`}>
        <Download /> {compact ? "PDF" : "Download PDF"}
      </button>
      {open && <CaptchaDialog mode={{ kind: "download", building, bill }} close={() => setOpen(false)} onDone={() => undefined} />}
    </>
  )
}

export function BillTable({ rows, showBuilding = false, onError }: { rows: BillRow[]; showBuilding?: boolean; onError?: (message: string) => void }) {
  if (!rows.length) return <div className="empty-small"><p>No bill records match.</p></div>
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Billing month</th>
            {showBuilding && <th>Building</th>}
            <th className="num">Payable amount</th>
            <th className="num">Units</th>
            <th>Due date</th>
            <th>Source</th>
            <th><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((b) => (
            <tr key={b.id}>
              <td><b>{b.month}</b></td>
              {showBuilding && <td>{b.buildingName}</td>}
              <td className="num">{moneyOr(b.amount)}</td>
              <td className="num">{unitsOr(b.units)}</td>
              <td>{b.record_type === "BILL" ? formatDate(b.due_date) : "—"}</td>
              <td>
                <span className={`badge ${b.record_type === "BILL" ? "success" : "info"}`}>{b.record_type === "BILL" ? "Full bill" : "Bill history"}</span>
                <small className="block muted">{methodLabel(b.retrieval_method)}</small>
              </td>
              <td>
                <div className="row-actions">
                  {onError && <DownloadBillButton bill={b} onError={onError} compact />}
                  <Link aria-label={`View ${b.month} bill`} to={`/bills/${b.id}`}><ChevronRight /></Link>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
