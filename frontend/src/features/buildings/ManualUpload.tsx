"use client"

import { useRef, useState } from "react"
import { Check, Copy, ExternalLink, RefreshCw, Upload } from "lucide-react"
import { Modal } from "@/components/ui/Modal"
import { Alert } from "@/components/ui/common"
import { errorMessage } from "@/lib/api"
import { Building, PROVIDERS } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

/** Guided manual path: the user gets the PDF from the official portal in their own browser, then uploads it. */
export function ManualUploadDialog({ building, close, onMessage }: { building: Building; close: () => void; onMessage: (message: string) => void }) {
  const { uploadBill } = useEnergiq()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [copied, setCopied] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const portal = PROVIDERS[building.provider].portal
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(building.customer_id)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch { /* clipboard unavailable: the ID is shown on screen */ }
  }
  return (
    <Modal title={`Upload a bill for ${building.name}`} close={() => !busy && close()}>
      <div className="modal-form">
        <ol className="guide-steps">
          <li>
            <b>Copy the Customer ID</b>
            <span className="id-copy"><code>{building.customer_id}</code>
              <button type="button" className="button ghost" onClick={copy}>{copied ? <><Check /> Copied</> : <><Copy /> Copy</>}</button></span>
          </li>
          <li>
            <b>Open the official {building.provider} bill portal</b>
            <span>Choose “Customer ID”, paste the ID, type the picture code and press Search.</span>
            <a className="button secondary" href={portal} target="_blank" rel="noopener noreferrer"><ExternalLink /> Open {building.provider} portal</a>
          </li>
          <li>
            <b>Save the bill as a PDF</b>
            <span>When the bill opens, press <kbd>Ctrl</kbd> + <kbd>P</kbd> and choose “Save as PDF”.</span>
          </li>
          <li>
            <b>Upload it here</b>
            <span>EnergiQ checks the Customer ID and amounts, then saves the bill and its 12-month history. The PDF itself is not kept.</span>
          </li>
        </ol>
        {error && <Alert tone="error">{error}</Alert>}
        <input ref={input} type="file" accept="application/pdf,.pdf" hidden
          onChange={async (e) => {
            const target = e.currentTarget
            const file = target.files?.[0]
            if (!file) return
            setBusy(true)
            setError("")
            try {
              onMessage(await uploadBill(building.id, file))
              close()
            } catch (err) {
              setError(errorMessage(err, "The PDF could not be processed."))
            } finally {
              setBusy(false)
              target.value = ""
            }
          }} />
      </div>
      <div className="modal-actions">
        <button type="button" className="button secondary" onClick={close} disabled={busy}>Cancel</button>
        <button type="button" className="button primary" onClick={() => input.current?.click()} disabled={busy}>
          {busy ? <><RefreshCw className="spin" /> Reading PDF…</> : <><Upload /> Choose PDF</>}
        </button>
      </div>
    </Modal>
  )
}
