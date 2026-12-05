"use client"

// Interactive bill retrieval / download. The PITC portal shows a picture code (CAPTCHA) that a
// person must type. EnergiQ's server opens the portal, shows that picture here, and enters the
// code the user types. A wrong code brings a new picture; a correct one retrieves (or downloads)
// the bill. If the portal ever stops asking for a code, the result arrives without the picture step.

import { FormEvent, useCallback, useEffect, useRef, useState } from "react"
import { ExternalLink, RefreshCw, RotateCcw, ShieldCheck, Upload } from "lucide-react"
import { Modal } from "@/components/ui/Modal"
import { Alert } from "@/components/ui/common"
import { ManualUploadDialog } from "@/features/buildings/ManualUpload"
import { api, apiResponse, ApiError, errorMessage, saveBlob } from "@/lib/api"
import { Bill, Building, PROVIDERS } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

export type CaptchaMode = { kind: "retrieve"; building: Building } | { kind: "download"; building: Building; bill: Bill }

type Challenge = { session_id: string; captcha_image: string; attempts_left: number; expires_in: number; message: string }
type Phase = "starting" | "captcha" | "submitting" | "error"

export function CaptchaDialog({ mode, close, onDone }: { mode: CaptchaMode; close: () => void; onDone: (message: string) => void }) {
  const { refresh } = useEnergiq()
  const { building } = mode
  const [phase, setPhase] = useState<Phase>("starting")
  const [challenge, setChallenge] = useState<Challenge | null>(null)
  const [error, setError] = useState("")
  const [errorCode, setErrorCode] = useState("")
  const [code, setCode] = useState("")
  const [expiresAt, setExpiresAt] = useState(0)
  const [now, setNow] = useState(Date.now())
  const [manual, setManual] = useState(false)
  const [slow, setSlow] = useState(false)
  const sessionRef = useRef<string | null>(null)
  const runRef = useRef(0) // replies from an older run (e.g. React dev double-mount) are ignored
  const input = useRef<HTMLInputElement>(null)
  const startPath = mode.kind === "retrieve" ? `/buildings/${building.id}/retrieval-session` : `/bills/${mode.bill.id}/download-session`

  const cancelSession = useCallback(() => {
    const sid = sessionRef.current
    sessionRef.current = null
    if (sid) api(`/retrieval-sessions/${sid}`, { method: "DELETE" }).catch(() => undefined)
  }, [])

  const fail = (err: unknown, run: number) => {
    if (run !== runRef.current) return
    setError(errorMessage(err, "The bill portal could not be reached. Please try again."))
    setErrorCode(err instanceof ApiError ? err.code || "" : "")
    sessionRef.current = null
    setPhase("error")
  }

  // The server answers with JSON (picture or finished retrieval) or, for downloads, the PDF itself.
  const handle = async (response: Response, run: number) => {
    if (run !== runRef.current) {
      const stale = await response.json().catch(() => null)
      if (stale?.session_id) api(`/retrieval-sessions/${stale.session_id}`, { method: "DELETE" }).catch(() => undefined)
      return
    }
    if ((response.headers.get("Content-Type") || "").includes("application/pdf")) {
      const disposition = response.headers.get("Content-Disposition") || ""
      const filename = /filename="?([^";]+)"?/i.exec(disposition)?.[1] || "EnergiQ_bill.pdf"
      saveBlob(await response.blob(), filename)
      sessionRef.current = null
      onDone(`The ${building.provider} bill PDF was downloaded.`)
      close()
      return
    }
    const body = await response.json()
    if (body.status === "completed") {
      sessionRef.current = null
      await refresh().catch(() => undefined)
      onDone(body.message || "The bill was retrieved.")
      close()
      return
    }
    sessionRef.current = body.session_id
    setChallenge(body)
    setNow(Date.now())
    setExpiresAt(Date.now() + body.expires_in * 1000)
    setCode("")
    setError("")
    setPhase("captcha")
    window.setTimeout(() => input.current?.focus(), 50)
  }

  const start = useCallback(async () => {
    const run = ++runRef.current
    setPhase("starting")
    setError("")
    setChallenge(null)
    try {
      await handle(await apiResponse(startPath, { method: "POST" }), run)
    } catch (err) {
      fail(err, run)
    }
  }, [startPath]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    // Start one tick later: React's development double-mount then cancels the first timer before any
    // request is sent, so only one portal session is ever opened (the server keeps one per user).
    const timer = window.setTimeout(start, 0)
    return () => {
      window.clearTimeout(timer)
      runRef.current++
      cancelSession()
    }
  }, [start, cancelSession])

  useEffect(() => {
    if (phase !== "captcha" && phase !== "submitting") return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [phase])

  // PITC is often slow; after a while, say that EnergiQ is still trying instead of only spinning.
  useEffect(() => {
    if (phase !== "starting") { setSlow(false); return }
    const timer = window.setTimeout(() => setSlow(true), 12000)
    return () => window.clearTimeout(timer)
  }, [phase])

  const secondsLeft = Math.max(0, Math.round((expiresAt - now) / 1000))
  useEffect(() => {
    if (phase === "captcha" && expiresAt && secondsLeft === 0) {
      cancelSession()
      setError("The picture code expired. Start again to get a new one.")
      setErrorCode("SESSION_EXPIRED")
      setPhase("error")
    }
  }, [phase, expiresAt, secondsLeft, cancelSession])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const value = code.trim()
    if (!/^[A-Za-z0-9]{1,12}$/.test(value)) {
      setError("Type the letters and numbers shown in the picture.")
      return
    }
    if (!challenge) return
    setPhase("submitting")
    setError("")
    const run = runRef.current
    try {
      await handle(await apiResponse(`/retrieval-sessions/${challenge.session_id}/submit`, { method: "POST", body: JSON.stringify({ code: value }) }), run)
    } catch (err) {
      fail(err, run)
    }
  }

  const newPicture = async () => {
    if (!challenge) return
    setPhase("submitting")
    const run = runRef.current
    try {
      await handle(await apiResponse(`/retrieval-sessions/${challenge.session_id}/refresh`, { method: "POST" }), run)
    } catch (err) {
      fail(err, run)
    }
  }

  const dismiss = () => {
    cancelSession()
    close()
  }

  if (manual) return <ManualUploadDialog building={building} close={close} onMessage={onDone} />

  const title = mode.kind === "retrieve" ? `Retrieve the ${building.provider} bill for ${building.name}` : `Download the ${mode.bill.month} bill`
  const portal = PROVIDERS[building.provider].portal
  return (
    <Modal title={title} close={phase === "submitting" ? () => undefined : dismiss}>
      <div className="modal-form captcha-flow">
        {phase === "starting" && (
          <div className="captcha-wait">
            <RefreshCw className="spin" /> Opening the official {building.provider} bill portal…
            {slow && <small className="block">The PITC website is responding slowly. EnergiQ keeps trying for up to about two minutes.</small>}
          </div>
        )}

        {(phase === "captcha" || phase === "submitting") && challenge && (
          <form onSubmit={submit} className="modal-form">
            <p>The {building.provider} portal asks for the code shown in the picture below. Type it exactly as you see it.</p>
            {challenge.message && <Alert tone={challenge.message.includes("not correct") ? "warning" : "info"}>{challenge.message}</Alert>}
            {error && <Alert tone="error">{error}</Alert>}
            <div className="captcha-box">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={challenge.captcha_image} alt="Picture code from the bill portal" className="captcha-img" />
              <button type="button" className="button ghost" onClick={newPicture} disabled={phase === "submitting"} title="Show a different picture">
                <RotateCcw /> New picture
              </button>
            </div>
            <div className="field">
              <label htmlFor="captcha-code">Code from the picture</label>
              <input id="captcha-code" ref={input} value={code} onChange={(e) => setCode(e.target.value.replace(/\s/g, ""))}
                autoComplete="off" autoCapitalize="off" spellCheck={false} maxLength={12} className="captcha-input" required disabled={phase === "submitting"} />
              <small>{challenge.attempts_left} attempt{challenge.attempts_left === 1 ? "" : "s"} left · picture valid for {Math.floor(secondsLeft / 60)}:{String(secondsLeft % 60).padStart(2, "0")}</small>
            </div>
            <div className="modal-actions">
              <button type="button" className="button secondary" onClick={dismiss} disabled={phase === "submitting"}>Cancel</button>
              <button className="button primary" disabled={phase === "submitting"}>
                {phase === "submitting" ? <><RefreshCw className="spin" /> {mode.kind === "retrieve" ? "Retrieving bill…" : "Preparing PDF…"}</> : <><ShieldCheck /> Continue</>}
              </button>
            </div>
          </form>
        )}

        {phase === "error" && (
          <>
            <Alert tone="error">{error}</Alert>
            <div className="modal-actions spread">
              {mode.kind === "retrieve"
                ? <button type="button" className="button ghost" onClick={() => setManual(true)}><Upload /> Upload the PDF instead</button>
                : <a className="button ghost" href={portal} target="_blank" rel="noopener noreferrer"><ExternalLink /> Open the {building.provider} portal</a>}
              <span>
                <button type="button" className="button secondary" onClick={dismiss}>Close</button>{" "}
                {!["ORIGINAL_UNAVAILABLE", "NEWER_BILL_AVAILABLE", "NOT_FOUND"].includes(errorCode) && (
                  <button type="button" className="button primary" onClick={start}><RefreshCw /> Try again</button>
                )}
              </span>
            </div>
          </>
        )}

        {phase !== "error" && mode.kind === "retrieve" && (
          <p className="muted captcha-alt">Can&apos;t read the picture? <button type="button" className="text-link" onClick={() => { cancelSession(); setManual(true) }}>Upload the bill PDF yourself instead.</button></p>
        )}
      </div>
    </Modal>
  )
}
