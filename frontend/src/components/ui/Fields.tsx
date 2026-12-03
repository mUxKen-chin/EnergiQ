"use client"

import { useState } from "react"
import { Eye, EyeOff } from "lucide-react"
import { PROVIDERS, providerCodes } from "@/lib/types"

export function Field({ label, name, type = "text", placeholder, defaultValue, autoComplete, required = true, hint, ...rest }: {
  label: string; name: string; type?: string; placeholder?: string; defaultValue?: string; autoComplete?: string; required?: boolean; hint?: string
} & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      <input id={name} name={name} type={type} placeholder={placeholder} defaultValue={defaultValue} autoComplete={autoComplete} required={required} {...rest} />
      {hint && <small>{hint}</small>}
    </div>
  )
}

export function PasswordField({ label, name, autoComplete = "current-password", hint, placeholder = "At least 8 characters" }: { label: string; name: string; autoComplete?: string; hint?: string; placeholder?: string }) {
  const [show, setShow] = useState(false)
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      <div className="password">
        <input id={name} name={name} type={show ? "text" : "password"} placeholder={placeholder} autoComplete={autoComplete} maxLength={128} required />
        <button type="button" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>
          {show ? <EyeOff /> : <Eye />}
        </button>
      </div>
      {hint && <small>{hint}</small>}
    </div>
  )
}

export function OtpField({ name = "otp" }: { name?: string }) {
  return (
    <div className="field">
      <label htmlFor={name}>6-digit code</label>
      <input id={name} name={name} className="otp-input" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} placeholder="••••••" required
        onInput={(e) => { e.currentTarget.value = e.currentTarget.value.replace(/\D/g, "").slice(0, 6) }} />
    </div>
  )
}

export function BuildingFields({ defaults }: { defaults?: { name?: string; city?: string; provider?: string; customer_id?: string } }) {
  const [provider, setProvider] = useState(defaults?.provider || "")
  const length = PROVIDERS[provider as keyof typeof PROVIDERS]?.idLength
  return (
    <>
      <Field label="Building name" name="building" placeholder="e.g. Home or Main Office" defaultValue={defaults?.name} maxLength={120} />
      <Field label="City" name="city" placeholder="e.g. Lahore" defaultValue={defaults?.city} required={false} maxLength={80} />
      <div className="field">
        <label htmlFor="provider">Electricity provider</label>
        <select id="provider" name="provider" value={provider} onChange={(e) => setProvider(e.target.value)} required>
          <option value="" disabled>Select a provider</option>
          {providerCodes.map((code) => <option key={code} value={code}>{code} — {PROVIDERS[code].name}</option>)}
        </select>
      </div>
      <Field label="Customer ID" name="customer_id" placeholder={length ? `${length}-digit Customer ID` : "Select a provider first"} defaultValue={defaults?.customer_id}
        inputMode="numeric" pattern={length ? `\\d{${length}}` : "\\d+"} maxLength={length || 12} title={length ? `${provider} Customer IDs contain exactly ${length} digits.` : undefined}
        hint="Printed on your bill as “Consumer ID / Customer ID”. LESCO: 7 digits · FESCO: 10 digits." />
    </>
  )
}
