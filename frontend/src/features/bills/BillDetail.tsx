"use client"

import { useState } from "react"
import { FileText } from "lucide-react"
import { Link, Navigate, useParams } from "@/lib/router"
import { DownloadBillButton } from "@/components/data-display/BillTable"
import { Alert, Card, Empty, PageHead } from "@/components/ui/common"
import { formatDate, formatDateTime, methodLabel, moneyOr, unitsOr } from "@/lib/format"
import { useEnergiq } from "@/state/energiq-context"

export function BillDetail() {
  const { buildings } = useEnergiq()
  const { id } = useParams()
  const [error, setError] = useState("")
  const building = buildings.find((b) => b.bills.some((x) => String(x.id) === id))
  const bill = building?.bills.find((x) => String(x.id) === id)
  if (!bill || !building) return <Navigate to="/bills" replace />
  const full = bill.record_type === "BILL"
  const rate = bill.amount != null && bill.units ? bill.amount / bill.units : null
  return (
    <>
      <PageHead title={`${bill.month} electricity bill`} desc={`${building.name} · ${building.provider} · Customer ID ${building.customer_id}`}
        actions={<><DownloadBillButton bill={bill} onError={setError} /><Link className="button secondary" to="/bills">Back to bills</Link></>} />
      {error && <Alert tone="error" onClose={() => setError("")}>{error}</Alert>}
      <div className="two-col detail">
        <Card title="Bill summary">
          <div className="amount-hero">
            <span>Payable within due date</span>
            <b>{moneyOr(bill.amount)}</b>
            <small>{full ? `Due date: ${formatDate(bill.due_date)}` : "From the bill-history table of a later bill"}</small>
          </div>
          <dl className="detail-list">
            <div><dt>Billing month</dt><dd>{bill.month}</dd></div>
            <div><dt>Units consumed</dt><dd>{unitsOr(bill.units)}</dd></div>
            {full && <div><dt>Current bill (before FPA/arrears)</dt><dd>{moneyOr(bill.current_bill)}</dd></div>}
            {full && <div><dt>Payable after due date</dt><dd>{moneyOr(bill.amount_after_due)}</dd></div>}
            <div><dt>Average cost per unit</dt><dd>{rate != null ? `PKR ${rate.toFixed(2)} / kWh` : "Not available"}</dd></div>
            <div><dt>Source</dt><dd>{methodLabel(bill.retrieval_method)}</dd></div>
            <div><dt>Last updated</dt><dd>{formatDateTime(bill.updated_at)}</dd></div>
          </dl>
        </Card>
        <Card title="Original bill document">
          {bill.downloadable ? (
            <Empty icon={<FileText />} title="Original PDF available" action={<DownloadBillButton bill={bill} onError={setError} />}>
              The PDF is fetched live from the official PITC portal when you download it (you will type the portal&apos;s picture code). EnergiQ does not keep a copy.
            </Empty>
          ) : (
            <Empty icon={<FileText />} title="Original PDF not available">
              {full
                ? "The provider portal only publishes the current bill. A newer bill has been stored for this building, so this month's original PDF can no longer be fetched."
                : "This record was taken from the 12-month history printed on a later bill. Only the values above are available; there is no separate PDF for it."}
            </Empty>
          )}
        </Card>
      </div>
    </>
  )
}
