"use client"

import { FormEvent, useState } from "react"
import { RefreshCw } from "lucide-react"
import { Navigate, useNavigate } from "@/lib/router"
import { BuildingFields } from "@/components/ui/Fields"
import { Logo } from "@/components/ui/Logo"
import { Alert } from "@/components/ui/common"
import { readBuildingForm } from "@/features/buildings/Buildings"
import { CaptchaDialog } from "@/features/buildings/CaptchaDialog"
import { errorMessage } from "@/lib/api"
import { Building, customerIdProblem } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

export function Onboarding() {
  const nav = useNavigate()
  const { user, buildings, addBuilding } = useEnergiq()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [added, setAdded] = useState<Building | null>(null)
  if (!user) return <Navigate to="/login" replace />
  if (user.role === "admin") return <Navigate to="/admin/dashboard" replace />
  if (buildings.length && !saving && !added) return <Navigate to="/dashboard" replace />

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const input = readBuildingForm(e.currentTarget)
    const problem = customerIdProblem(input.provider, input.customer_id)
    if (problem) return setError(problem)
    setSaving(true)
    setError("")
    try {
      setAdded(await addBuilding(input)) // continue with the first bill retrieval
    } catch (err) {
      setError(errorMessage(err, "The building could not be added."))
      setSaving(false)
    }
  }

  return (
    <main className="auth onboarding">
      <section className="auth-aside">
        <div>
          <span className="eyebrow">One quick step</span>
          <h2>Set up your first building.</h2>
          <p>Add the provider and Customer ID shown on the electricity bill. EnergiQ then opens the official PITC portal for you: type its picture code and the latest bill and 12-month history are saved.</p>
        </div>
        <small>LESCO and FESCO supported</small>
      </section>
      <section className="auth-main">
        <form className="auth-card" onSubmit={submit}>
          <Logo />
          <div className="auth-heading">
            <h1>Welcome, {user.full_name.split(" ")[0]}</h1>
            <p>Add a building now, or skip and add one later from My Buildings.</p>
          </div>
          {error && <Alert tone="error">{error}</Alert>}
          <BuildingFields />
          <button className="button primary wide" disabled={saving}>{saving ? <><RefreshCw className="spin" /> Saving building…</> : "Add building & continue"}</button>
          <button className="button ghost wide" type="button" disabled={saving} onClick={() => nav("/dashboard")}>I’ll do this later</button>
        </form>
        {added && <CaptchaDialog mode={{ kind: "retrieve", building: added }} close={() => nav("/dashboard")} onDone={() => undefined} />}
      </section>
    </main>
  )
}
