"use client"

import { FormEvent, useState } from "react"
import { LockKeyhole, ShieldCheck } from "lucide-react"
import { Link } from "@/lib/router"
import { Modal } from "@/components/ui/Modal"
import { Alert, Avatar, Card, PageHead, StatusBadge } from "@/components/ui/common"
import { errorMessage } from "@/lib/api"
import { formatDate, initials } from "@/lib/format"
import { useEnergiq } from "@/state/energiq-context"

export function Profile() {
  const { user, buildings, updateProfile } = useEnergiq()
  const [edit, setEdit] = useState(false)
  const [error, setError] = useState("")
  const [saved, setSaved] = useState("")
  const [saving, setSaving] = useState(false)
  if (!user) return null
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const name = String(new FormData(e.currentTarget).get("fullname") || "").trim()
    if (name.length < 2) return setError("Enter your full name.")
    setSaving(true)
    setError("")
    try {
      await updateProfile(name)
      setEdit(false)
      setSaved("Profile updated.")
    } catch (err) {
      setError(errorMessage(err, "Unable to update the profile."))
    } finally {
      setSaving(false)
    }
  }
  return (
    <>
      <PageHead title="My Profile" desc="Your personal account information." actions={<button className="button primary" onClick={() => { setError(""); setEdit(true) }}>Edit profile</button>} />
      {saved && <Alert tone="success" onClose={() => setSaved("")}>{saved}</Alert>}
      <div className="profile-grid">
        <Card title="Profile information">
          <div className="profile-hero"><Avatar name={initials(user.full_name)} /><div><h2>{user.full_name}</h2><p>{user.email}</p><StatusBadge status={user.status} /></div></div>
          <dl className="detail-list">
            <div><dt>Full name</dt><dd>{user.full_name}</dd></div>
            <div><dt>Email address</dt><dd>{user.email}</dd></div>
            <div><dt>Member since</dt><dd>{formatDate(user.created_at)}</dd></div>
            <div><dt>Registered buildings</dt><dd>{buildings.length}</dd></div>
          </dl>
        </Card>
        <Card title="Security">
          <div className="setting-row"><span><LockKeyhole /><span><b>Password</b><small>Change your password from Settings</small></span></span><Link to="/settings">Manage</Link></div>
          <div className="setting-row"><span><ShieldCheck /><span><b>Account status</b><small>Your account access status</small></span></span><StatusBadge status={user.status} /></div>
        </Card>
      </div>
      {edit && (
        <Modal title="Edit profile" close={() => !saving && setEdit(false)}>
          <form className="modal-form" onSubmit={submit}>
            {error && <Alert tone="error">{error}</Alert>}
            <div className="field"><label htmlFor="fullname">Full name</label><input id="fullname" name="fullname" defaultValue={user.full_name} required minLength={2} maxLength={120} /></div>
            <div className="field"><label htmlFor="email-ro">Email address</label><input id="email-ro" value={user.email} disabled readOnly /><small>Your email identifies your account and is used for verification codes, so it cannot be changed here.</small></div>
            <div className="modal-actions"><button type="button" className="button secondary" onClick={() => setEdit(false)}>Cancel</button><button className="button primary" disabled={saving}>{saving ? "Saving…" : "Save changes"}</button></div>
          </form>
        </Modal>
      )}
    </>
  )
}
