"use client"

import { ReactNode, useEffect } from "react"
import { LogOut, X } from "lucide-react"

export function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close() }
    document.addEventListener("keydown", onKey)
    return () => document.removeEventListener("keydown", onKey)
  }, [close])
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={title} onMouseDown={(e) => { if (e.target === e.currentTarget) close() }}>
      <div className="modal">
        <header>
          <h2>{title}</h2>
          <button type="button" className="icon-btn" onClick={close} aria-label="Close dialog">
            <X />
          </button>
        </header>
        <div className="modal-content">{children}</div>
      </div>
    </div>
  )
}

export function ConfirmDialog({ title, children, confirmLabel, busyLabel, busy = false, destructive = false, close, confirm }: {
  title: string; children: ReactNode; confirmLabel: string; busyLabel?: string; busy?: boolean; destructive?: boolean; close: () => void; confirm: () => void
}) {
  return (
    <Modal title={title} close={busy ? () => undefined : close}>
      <div className="modal-form">{children}</div>
      <div className="modal-actions">
        <button type="button" className="button secondary" onClick={close} disabled={busy}>Cancel</button>
        <button type="button" className={`button ${destructive ? "destructive" : "primary"}`} onClick={confirm} disabled={busy}>
          {busy ? busyLabel || "Please wait…" : confirmLabel}
        </button>
      </div>
    </Modal>
  )
}

export function LogoutDialog({ close, confirm }: { close: () => void; confirm: () => void }) {
  return (
    <Modal title="Log out of EnergiQ?" close={close}>
      <p>This ends your session in this browser. Your buildings and bill history stay saved.</p>
      <div className="modal-actions">
        <button className="button secondary" onClick={close}>Stay signed in</button>
        <button className="button destructive" onClick={confirm}>
          <LogOut />
          Log out
        </button>
      </div>
    </Modal>
  )
}
