"use client"

import { useEffect, useState } from "react"
import { X } from "lucide-react"
import { api, errorMessage } from "@/lib/api"
import { timeAgo } from "@/lib/format"
import { NotificationItem } from "@/lib/types"

/** Recent bill retrieval and upload outcomes for the signed-in user's buildings. */
export function Notifications({ close }: { close: () => void }) {
  const [items, setItems] = useState<NotificationItem[] | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    api<NotificationItem[]>("/notifications").then(setItems).catch((e) => setError(errorMessage(e)))
  }, [])
  return (
    <div className="notification-panel" role="dialog" aria-label="Recent activity">
      <header>
        <h3>Recent activity</h3>
        <button onClick={close} aria-label="Close"><X /></button>
      </header>
      <div className="notification-actions">
        <span>Bill retrievals and uploads</span>
      </div>
      {error && <p className="muted pad">{error}</p>}
      {items === null && !error && <p className="muted pad">Loading…</p>}
      {items?.length === 0 && <p className="muted pad">No bill activity yet.</p>}
      {items?.map((n) => (
        <div className="notification" key={n.id}>
          <i className={n.status === "FAILED" ? "warn" : ""} />
          <span>
            <b>{n.building_name} · {n.status === "SUCCESS" ? (n.method === "PDF_UPLOAD" ? "PDF processed" : "Bill retrieved") : n.method === "PDF_UPLOAD" ? "Upload failed" : "Retrieval failed"}</b>
            <small>{n.message}</small>
            <time>{timeAgo(n.created_at)}</time>
          </span>
        </div>
      ))}
    </div>
  )
}
