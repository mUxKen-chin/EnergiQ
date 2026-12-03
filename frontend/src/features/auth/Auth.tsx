"use client"

import { FormEvent, useState } from "react"
import { RefreshCw, RotateCcw } from "lucide-react"
import { Link, useNavigate } from "@/lib/router"
import { LoginShowcase } from "@/features/auth/LoginShowcase"
import { Field, PasswordField } from "@/components/ui/Fields"
import { Logo } from "@/components/ui/Logo"
import { Alert } from "@/components/ui/common"
import { ApiError, errorMessage } from "@/lib/api"
import { PASSWORD_HINT, passwordProblem } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

export const RECOVERY_EMAIL_KEY = "energiq:recovery-email"

export function rememberRecoveryEmail(email: string) {
  try { sessionStorage.setItem(RECOVERY_EMAIL_KEY, email) } catch { /* storage unavailable */ }
}

export function Auth({ mode }: { mode: "login" | "signup" }) {
  const nav = useNavigate()
  const { login, register, sessionNotice, clearSessionNotice } = useEnergiq()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const [deactivatedEmail, setDeactivatedEmail] = useState("")

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setError("")
    clearSessionNotice()
    const fd = new FormData(e.currentTarget)
    const email = String(fd.get("email") || "").trim()
    const password = String(fd.get("password") || "")
    if (mode === "signup") {
      const name = String(fd.get("name") || "").trim()
      if (name.length < 2) return setError("Enter your full name.")
      const problem = passwordProblem(password)
      if (problem) return setError(problem)
      if (password !== String(fd.get("confirm") || "")) return setError("Passwords do not match.")
      setLoading(true)
      try {
        await register(name, email, password)
        nav("/onboarding")
      } catch (err) {
        if (err instanceof ApiError && err.code === "ACCOUNT_DEACTIVATED") setDeactivatedEmail(email)
        else setError(errorMessage(err, "Unable to create your account."))
      } finally {
        setLoading(false)
      }
      return
    }
    setLoading(true)
    try {
      await login(email, password)
      nav("/")
    } catch (err) {
      setError(errorMessage(err, "Unable to sign in."))
    } finally {
      setLoading(false)
    }
  }

  if (deactivatedEmail)
    return (
      <main className="auth">
        <section className="auth-main auth-single">
          <div className="auth-card">
            <Logo />
            <div className="auth-heading">
              <h1>Restore your previous account?</h1>
              <p>A deactivated EnergiQ account already uses <b>{deactivatedEmail}</b>. Restoring it brings back its buildings and complete bill history. A new account cannot be created with this email.</p>
            </div>
            <button className="button primary wide" onClick={() => { rememberRecoveryEmail(deactivatedEmail); nav("/restore-account") }}>
              <RotateCcw /> Yes, restore my account
            </button>
            <button className="button ghost wide" onClick={() => setDeactivatedEmail("")}>Use a different email</button>
          </div>
        </section>
      </main>
    )

  return (
    <main className="auth">
      <section className="auth-aside">
        <div>
          <span className="eyebrow">Energy clarity, made practical</span>
          <h2>Confident decisions for every building.</h2>
          <p>Retrieve your LESCO and FESCO bills automatically, follow monthly costs and consumption, and explore what-if savings scenarios.</p>
        </div>
        <LoginShowcase />
        <small>Secure account access · Bills are retrieved from the official PITC portal</small>
      </section>
      <section className="auth-main">
        <form className="auth-card" onSubmit={submit} noValidate={false}>
          <Logo login={mode === "login"} />
          <div className="auth-heading">
            <h1>{mode === "login" ? "Welcome back" : "Create your account"}</h1>
            <p>{mode === "login" ? "Sign in to manage your buildings and electricity bills." : "Start managing your buildings in one clear workspace."}</p>
          </div>
          {sessionNotice && !error && <Alert tone="info">{sessionNotice}</Alert>}
          {error && <Alert tone="error">{error}</Alert>}
          {mode === "signup" && <Field label="Full name" name="name" placeholder="Your full name" autoComplete="name" maxLength={120} />}
          <Field label="Email address" name="email" type="email" placeholder="name@example.com" autoComplete="email" maxLength={255} />
          <PasswordField label="Password" name="password" autoComplete={mode === "login" ? "current-password" : "new-password"} hint={mode === "signup" ? PASSWORD_HINT : undefined} />
          {mode === "signup" && <PasswordField label="Confirm password" name="confirm" autoComplete="new-password" placeholder="Repeat password" />}
          {mode === "login" && (
            <div className="form-row">
              <Link to="/restore-account">Restore a deactivated account</Link>
              <Link to="/forgot-password">Forgot password?</Link>
            </div>
          )}
          {mode === "signup" && (
            <label className="check">
              <input type="checkbox" required /> I agree that EnergiQ may store my buildings and electricity bill data for this account.
            </label>
          )}
          <button className="button primary wide" disabled={loading}>
            {loading ? <><RefreshCw className="spin" /> Please wait</> : mode === "login" ? "Sign in" : "Create account"}
          </button>
          <p className="auth-switch">
            {mode === "login" ? <>New to EnergiQ? <Link to="/signup">Create an account</Link></> : <>Already have an account? <Link to="/login">Sign in</Link></>}
          </p>
        </form>
      </section>
    </main>
  )
}
