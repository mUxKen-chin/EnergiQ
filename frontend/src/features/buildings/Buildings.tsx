"use client"

import { FormEvent, useState } from "react"
import { Building2, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react"
import { Link } from "@/lib/router"
import { BuildingFields } from "@/components/ui/Fields"
import { ConfirmDialog, Modal } from "@/components/ui/Modal"
import { Alert, Empty, PageHead, StatusBadge, Toolbar } from "@/components/ui/common"
import { RetrievalLine, RetrieveButton, UploadButton } from "@/features/buildings/BuildingActions"
import { CaptchaDialog } from "@/features/buildings/CaptchaDialog"
import { errorMessage } from "@/lib/api"
import { moneyOr } from "@/lib/format"
import { Building, customerIdProblem } from "@/lib/types"
import { BuildingInput, useEnergiq } from "@/state/energiq-context"

export function readBuildingForm(form: HTMLFormElement): BuildingInput {
  const fd = new FormData(form)
  return {
    name: String(fd.get("building") || "").trim(),
    city: String(fd.get("city") || "").trim(),
    provider: String(fd.get("provider") || ""),
    customer_id: String(fd.get("customer_id") || "").replace(/\s/g, ""),
  }
}

export function Buildings() {
  const { buildings, addBuilding, updateBuilding, deleteBuilding } = useEnergiq()
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<Building | null>(null)
  const [deleting, setDeleting] = useState<Building | null>(null)
  const [retrieving, setRetrieving] = useState<Building | null>(null)
  const [query, setQuery] = useState("")
  const [statusFilter, setStatusFilter] = useState("ALL")
  const [sort, setSort] = useState("created")
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState("")
  const [error, setError] = useState("")
  const [formError, setFormError] = useState("")

  const q = query.trim().toLowerCase()
  const shown = buildings
    .filter((b) => !q || [b.name, b.city, b.provider, b.customer_id].some((v) => v.toLowerCase().includes(q)))
    .filter((b) => statusFilter === "ALL" || b.status === statusFilter)
    .sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name) : sort === "latest" ? (b.bills[0]?.period || "").localeCompare(a.bills[0]?.period || "") : a.id - b.id))

  const submitAdd = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const input = readBuildingForm(e.currentTarget)
    const problem = customerIdProblem(input.provider, input.customer_id)
    if (problem) return setFormError(problem)
    setSaving(true); setFormError("")
    try {
      const building = await addBuilding(input)
      setAdding(false)
      setMessage(`${building.name} was added.`)
      setRetrieving(building) // continue straight into retrieving its first bill
    } catch (err) {
      setFormError(errorMessage(err, "The building could not be added."))
    } finally {
      setSaving(false)
    }
  }

  const submitEdit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!editing) return
    const input = readBuildingForm(e.currentTarget)
    const problem = customerIdProblem(input.provider, input.customer_id)
    if (problem) return setFormError(problem)
    const status = String(new FormData(e.currentTarget).get("status") || editing.status) as "ACTIVE" | "INACTIVE"
    setSaving(true); setFormError("")
    try {
      const meterChanged = input.provider !== editing.provider || input.customer_id !== editing.customer_id
      await updateBuilding(editing.id, meterChanged ? { ...input, status } : { name: input.name, city: input.city, status })
      setEditing(null)
      setMessage("Building details saved.")
    } catch (err) {
      setFormError(errorMessage(err, "The building could not be updated."))
    } finally {
      setSaving(false)
    }
  }

  const confirmDelete = async () => {
    if (!deleting) return
    setSaving(true)
    try {
      await deleteBuilding(deleting.id)
      setMessage(`${deleting.name} and its bill history were deleted.`)
      setDeleting(null)
      setEditing(null)
    } catch (err) {
      setError(errorMessage(err, "The building could not be deleted."))
      setDeleting(null)
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <PageHead title="My Buildings" desc="Each building is one electricity connection with its own provider, Customer ID and bill history."
        actions={<button className="button primary" onClick={() => { setFormError(""); setAdding(true) }}><Plus /> Add building</button>} />
      {buildings.length > 0 && (
        <Toolbar search={query} setSearch={setQuery} placeholder="Search buildings">
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Filter by status">
            <option value="ALL">All statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="INACTIVE">Inactive</option>
          </select>
          <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort buildings">
            <option value="created">Date added</option>
            <option value="name">Name A–Z</option>
            <option value="latest">Latest bill first</option>
          </select>
        </Toolbar>
      )}
      {message && <Alert tone="success" onClose={() => setMessage("")}>{message}</Alert>}
      {error && <Alert tone="error" onClose={() => setError("")}>{error}</Alert>}
      {!buildings.length && (
        <div className="card"><Empty icon={<Building2 />} title="No buildings yet" action={<button className="button primary" onClick={() => setAdding(true)}><Plus /> Add your first building</button>}>
          Add a building with its LESCO or FESCO Customer ID. EnergiQ retrieves its latest bill and 12-month history automatically.
        </Empty></div>
      )}
      {buildings.length > 0 && !shown.length && <p className="muted">No buildings match your search.</p>}
      <div className="building-grid">
        {shown.map((b) => (
          <article className="building-card" key={b.id}>
            <div className="building-top">
              <span><Building2 /></span>
              <StatusBadge status={b.status} />
            </div>
            <h2>{b.name}</h2>
            <p>{b.city || "City not set"} · {b.provider} · Customer ID {b.customer_id}</p>
            <div className="building-stats">
              <div><small>Latest bill</small><b>{moneyOr(b.bills[0]?.amount)}</b><small>{b.bills[0]?.month || "—"}</small></div>
              <div><small>Bill records</small><b>{b.bills.length}</b></div>
            </div>
            <RetrievalLine building={b} />
            <footer>
              <RetrieveButton building={b} onMessage={setMessage} onError={setError} label="Retrieve" />
              <Link className="button secondary" to={`/buildings/${b.id}`}>Details</Link>
              <UploadButton building={b} onMessage={setMessage} onError={setError} iconOnly />
              <button className="button secondary icon-only" title="Edit building" aria-label={`Edit ${b.name}`} onClick={() => { setFormError(""); setEditing(b) }}><Pencil /></button>
            </footer>
          </article>
        ))}
      </div>

      {adding && (
        <Modal title="Add building" close={() => !saving && setAdding(false)}>
          <form className="modal-form" onSubmit={submitAdd}>
            <p>Enter the provider and Customer ID printed on the building&apos;s electricity bill. After saving, EnergiQ opens the official bill portal so you can retrieve the latest bill (you will type the portal&apos;s picture code), or you can upload the bill PDF.</p>
            {formError && <Alert tone="error">{formError}</Alert>}
            <BuildingFields />
            <div className="modal-actions">
              <button type="button" className="button secondary" disabled={saving} onClick={() => setAdding(false)}>Cancel</button>
              <button className="button primary" disabled={saving}>{saving ? <><RefreshCw className="spin" /> Saving…</> : "Add building"}</button>
            </div>
          </form>
        </Modal>
      )}

      {editing && (
        <Modal title={`Edit ${editing.name}`} close={() => !saving && setEditing(null)}>
          <form className="modal-form" onSubmit={submitEdit}>
            {formError && <Alert tone="error">{formError}</Alert>}
            <BuildingFields defaults={{ name: editing.name, city: editing.city, provider: editing.provider, customer_id: editing.customer_id }} />
            {editing.bills.length > 0 && <small className="muted">The provider and Customer ID cannot be changed once bills are stored for this connection.</small>}
            <div className="field">
              <label htmlFor="status">Building status</label>
              <select id="status" name="status" defaultValue={editing.status}>
                <option value="ACTIVE">Active</option>
                <option value="INACTIVE">Inactive (kept, but marked as not in use)</option>
              </select>
            </div>
            <div className="modal-actions spread">
              <button type="button" className="button ghost danger-text" onClick={() => setDeleting(editing)} disabled={saving}><Trash2 /> Delete building</button>
              <span>
                <button type="button" className="button secondary" disabled={saving} onClick={() => setEditing(null)}>Cancel</button>{" "}
                <button className="button primary" disabled={saving}>{saving ? "Saving…" : "Save changes"}</button>
              </span>
            </div>
          </form>
        </Modal>
      )}

      {retrieving && (
        <CaptchaDialog mode={{ kind: "retrieve", building: retrieving }} close={() => setRetrieving(null)} onDone={setMessage} />
      )}

      {deleting && (
        <ConfirmDialog title={`Delete ${deleting.name}?`} confirmLabel="Delete permanently" busyLabel="Deleting…" busy={saving} destructive
          close={() => setDeleting(null)} confirm={confirmDelete}>
          <p>This permanently deletes the building and its {deleting.bills.length} stored bill record(s). This cannot be undone.</p>
        </ConfirmDialog>
      )}
    </>
  )
}
