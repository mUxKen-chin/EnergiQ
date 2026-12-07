"use client"

import { FormEvent, useState } from "react"
import { AlertTriangle, LockKeyhole, LogOut, User, WalletCards } from "lucide-react"
import { Link, useNavigate } from "@/lib/router"
import { PasswordField } from "@/components/ui/Fields"
import { LogoutDialog, Modal } from "@/components/ui/Modal"
import { Alert, Card, PageHead } from "@/components/ui/common"
import { errorMessage } from "@/lib/api"
import { PASSWORD_HINT, passwordProblem } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

const reasons = [
  "I no longer need EnergiQ",
  "The application is difficult to use",
  "I am experiencing technical issues",
  "The features do not meet my expectations",
  "I have privacy or security concerns",
  "I am switching to another solution",
  "Other",
]

export function SettingsPage() {
  const { user, logout, changePassword, deactivateAccount } = useEnergiq()
  const nav = useNavigate()
  const [confirmLogout, setConfirmLogout] = useState(false)
  const [passwordModal, setPasswordModal] = useState(false)
  const [deactivateModal, setDeactivateModal] = useState(false)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  const submitPassword = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const current = String(fd.get("current") || "")
    const next = String(fd.get("new") || "")
    const confirm = String(fd.get("confirm") || "")
    const problem = passwordProblem(next)
    if (problem) return setError(problem)
    if (next !== confirm) return setError("New passwords do not match.")
    setSaving(true)
    setError("")
    try {
      await changePassword(current, next, confirm)
      nav("/login")
    } catch (err) {
      setError(errorMessage(err, "Unable to change the password."))
    } finally {
      setSaving(false)
    }
  }

  const submitDeactivation = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    setSaving(true)
    setError("")
    try {
      const rating = String(fd.get("rating") || "")
      await deactivateAccount({
        password: String(fd.get("password") || ""),
        reason: String(fd.get("reason") || "") || undefined,
        rating: rating ? Number(rating) : undefined,
        additional_feedback: String(fd.get("feedback") || "").trim() || undefined,
      })
      nav("/login")
    } catch (err) {
      setError(errorMessage(err, "Unable to deactivate the account."))
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <PageHead title="Settings" desc="Manage your account security." />
      <div className="settings-stack">
        <Card title="Account & security">
          <div className="setting-row"><span><User /><span><b>Profile details</b><small>{user?.full_name} · {user?.email}</small></span></span><Link className="button secondary" to="/profile">Edit</Link></div>
          <div className="setting-row"><span><LockKeyhole /><span><b>Change password</b><small>You will be signed out on every device afterwards</small></span></span><button className="button secondary" onClick={() => { setError(""); setPasswordModal(true) }}>Change</button></div>
          <div className="setting-row"><span><LogOut /><span><b>Log out</b><small>End this session; your buildings and bills stay saved</small></span></span><button className="button secondary" onClick={() => setConfirmLogout(true)}>Log out</button></div>
        </Card>
        <Card title="Display">
          <div className="setting-row"><span><WalletCards /><span><b>Currency</b><small>All amounts are shown in Pakistani Rupees (PKR), as printed on LESCO and FESCO bills</small></span></span><span className="badge neutral">PKR</span></div>
        </Card>
        <Card title="Deactivate account" className="danger-zone">
          <div className="setting-row"><span><AlertTriangle /><span><b>Leave EnergiQ</b><small>Your account becomes inaccessible. Buildings and bill history are kept and you can restore them later by verifying your email.</small></span></span><button className="button destructive" onClick={() => { setError(""); setDeactivateModal(true) }}>Deactivate account</button></div>
        </Card>
      </div>
      {passwordModal && (
        <Modal title="Change password" close={() => !saving && setPasswordModal(false)}>
          <form className="modal-form" onSubmit={submitPassword}>
            {error && <Alert tone="error">{error}</Alert>}
            <PasswordField label="Current password" name="current" autoComplete="current-password" placeholder="Current password" />
            <PasswordField label="New password" name="new" autoComplete="new-password" hint={PASSWORD_HINT} />
            <PasswordField label="Confirm new password" name="confirm" autoComplete="new-password" placeholder="Repeat new password" />
            <div className="modal-actions">
              <button type="button" className="button secondary" disabled={saving} onClick={() => setPasswordModal(false)}>Cancel</button>
              <button className="button primary" disabled={saving}>{saving ? "Updating…" : "Update password"}</button>
            </div>
          </form>
        </Modal>
      )}
      {deactivateModal && (
        <Modal title="Deactivate your account?" close={() => !saving && setDeactivateModal(false)}>
          <form className="modal-form" onSubmit={submitDeactivation}>
            <p>Your buildings, bills and history are kept. Their Customer IDs stay reserved for your account, and you can restore everything later by verifying your email. Feedback is optional.</p>
            {error && <Alert tone="error">{error}</Alert>}
            <div className="field"><label htmlFor="reason">Why are you leaving? (optional)</label><select id="reason" name="reason" defaultValue=""><option value="">Select a reason</option>{reasons.map((x) => <option key={x} value={x}>{x}</option>)}</select></div>
            <div className="field"><label htmlFor="rating">Rate your EnergiQ experience (optional)</label><select id="rating" name="rating" defaultValue=""><option value="">No rating</option><option value="1">1 · Very poor</option><option value="2">2 · Poor</option><option value="3">3 · Average</option><option value="4">4 · Good</option><option value="5">5 · Excellent</option></select></div>
            <div className="field"><label htmlFor="feedback">Additional feedback (optional)</label><textarea id="feedback" name="feedback" rows={3} maxLength={2000} placeholder="Tell us what we could improve…" /></div>
            <PasswordField label="Confirm with your password" name="password" autoComplete="current-password" placeholder="Your password" />
            <div className="modal-actions"><button type="button" className="button secondary" disabled={saving} onClick={() => setDeactivateModal(false)}>Keep my account</button><button className="button destructive" disabled={saving}>{saving ? "Deactivating…" : "Deactivate account"}</button></div>
          </form>
        </Modal>
      )}
      {confirmLogout && <LogoutDialog close={() => setConfirmLogout(false)} confirm={() => { setConfirmLogout(false); logout().finally(() => nav("/login")) }} />}
    </>
  )
}
