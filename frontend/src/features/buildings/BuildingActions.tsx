"use client"

import { useEffect, useState } from "react"
import { RefreshCw, Upload } from "lucide-react"
import { StatusBadge } from "@/components/ui/common"
import { CaptchaDialog } from "@/features/buildings/CaptchaDialog"
import { ManualUploadDialog } from "@/features/buildings/ManualUpload"
import { timeAgo } from "@/lib/format"
import { Building } from "@/lib/types"

type Feedback = { onMessage: (message: string) => void; onError: (message: string) => void }

export function RetrieveButton({ building, onMessage, onError, label = "Retrieve bill" }: { building: Building; label?: string } & Feedback) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className="button secondary" disabled={open} onClick={() => { onError(""); onMessage(""); setOpen(true) }}>
        <RefreshCw /> {label}
      </button>
      {open && <CaptchaDialog mode={{ kind: "retrieve", building }} close={() => setOpen(false)} onDone={onMessage} />}
    </>
  )
}

export function UploadButton({ building, onMessage, label = "Upload PDF", iconOnly = false }: { building: Building; label?: string; iconOnly?: boolean } & Feedback) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className={iconOnly ? "button secondary icon-only" : "button ghost"} onClick={() => setOpen(true)}
        title="Upload the bill PDF from the PITC website" aria-label={iconOnly ? `Upload a bill PDF for ${building.name}` : undefined}>
        <Upload /> {!iconOnly && label}
      </button>
      {open && <ManualUploadDialog building={building} close={() => setOpen(false)} onMessage={onMessage} />}
    </>
  )
}

const DISMISSED_KEY = "energiq:dismissed-status"

function dismissKey(building: Building) {
  return `${building.id}:${building.retrieval.status}:${building.retrieval.updated_at || ""}`
}

function readDismissed(): string[] {
  try { return JSON.parse(localStorage.getItem(DISMISSED_KEY) || "[]") } catch { return [] }
}

/** Latest retrieval/upload result for a building. Finished results can be dismissed with ×; the
 *  dismissal is remembered until the next retrieval or upload produces a new result. */
export function RetrievalLine({ building, card = false }: { building: Building; card?: boolean }) {
  const r = building.retrieval
  const key = dismissKey(building)
  const [dismissed, setDismissed] = useState(false)
  useEffect(() => { setDismissed(readDismissed().includes(key)) }, [key])
  const finished = r.status === "SUCCESS" || r.status === "FAILED"
  if (r.status === "IDLE") {
    const idle = <p className="retrieval-line muted">No bill retrieved yet.</p>
    return card ? <div className="card retrieval-card">{idle}</div> : idle
  }
  if (finished && dismissed) return null
  const dismiss = () => {
    setDismissed(true)
    try {
      const keep = readDismissed().filter((k) => !k.startsWith(`${building.id}:`)).slice(-50)
      localStorage.setItem(DISMISSED_KEY, JSON.stringify([...keep, key]))
    } catch { /* storage unavailable: hidden until the page reloads */ }
  }
  const line = (
    <div className={`retrieval-line ${r.status === "FAILED" ? "failed" : ""}`}>
      <StatusBadge status={r.status} />
      <span>
        {r.message}
        {r.updated_at && <small className="block">{timeAgo(r.updated_at)}</small>}
        {r.status === "FAILED" && <small className="block">You can try again (you will type the picture code from the portal), or upload the bill PDF instead.</small>}
      </span>
      {finished && <button type="button" className="alert-close" onClick={dismiss} aria-label="Dismiss this message">×</button>}
    </div>
  )
  return card ? <div className="card retrieval-card">{line}</div> : line
}
