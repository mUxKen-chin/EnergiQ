"use client"

// Email-verified flows that happen outside a session:
//   flow="reset"   → forgot password (ACTIVE accounts)
//   flow="restore" → restore an account the owner deactivated
// Both: email → 6-digit code → new password. The server issues a single-use token after the
// code is verified; the two flows use separate code purposes and endpoints.

import { FormEvent, useEffect, useState } from "react"
import { CheckCircle2, MailCheck, RefreshCw } from "lucide-react"
import { Link, useNavigate } from "@/lib/router"
import { Field, OtpField, PasswordField } from "@/components/ui/Fields"
import { Logo } from "@/components/ui/Logo"
import { Alert } from "@/components/ui/common"
import { RECOVERY_EMAIL_KEY, rememberRecoveryEmail } from "@/features/auth/Auth"
import { api, ApiError, errorMessage } from "@/lib/api"
import { MeResponse, PASSWORD_HINT, passwordProblem } from "@/lib/types"
import { useEnergiq } from "@/state/energiq-context"

type Step = "email" | "code" | "password" | "done"
const RESEND_SECONDS = 60

const COPY = {
  reset: {
    title: "Reset your password",
    intro: "Enter the email address of your EnergiQ account. We will email you a 6-digit code.",
    base: "/auth/password-reset",
    tokenKey: "reset_token",
    done: "Your password has been reset. Every device that was signed in has been signed out.",
  },
  restore: {
    title: "Restore your account",
    intro: "Enter the email address of the account you deactivated. Restoring it brings back its buildings and complete bill history.",
    base: "/auth/restore",
    tokenKey: "restore_token",
    done: "Your account, buildings and bill history have been restored.",
  },
} as const

export function Recovery({ flow }: { flow: "reset" | "restore" }) {
  const nav = useNavigate()
  const { user, acceptSession } = useEnergiq()
  const copy = COPY[flow]
  const [step, setStep] = useState<Step>("email")
  const [email, setEmail] = useState("")
  const [token, setToken] = useState("")
  const [info, setInfo] = useState("")
  const [error, setError] = useState("")
  const [errorCode, setErrorCode] = useState("")
  const [loading, setLoading] = useState(false)
  const [cooldown, setCooldown] = useState(0)

  useEffect(() => {
    try {
      const remembered = sessionStorage.getItem(RECOVERY_EMAIL_KEY)
      if (remembered) { setEmail(remembered); sessionStorage.removeItem(RECOVERY_EMAIL_KEY) }
    } catch { /* storage unavailable */ }
  }, [])

  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setTimeout(() => setCooldown(cooldown - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])

  const requestCode = async (address: string) => {
    setLoading(true)
    setError("")
    setErrorCode("")
    try {
      const result = await api<{ message: string }>(`${copy.base}/request`, { method: "POST", body: JSON.stringify({ email: address }) })
      setInfo(result.message)
      setStep("code")
      setCooldown(RESEND_SECONDS)
    } catch (err) {
      setError(errorMessage(err, "The code could not be sent."))
      setErrorCode(err instanceof ApiError ? err.code || "" : "")
    } finally {
      setLoading(false)
    }
  }

  const submitEmail = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const address = String(new FormData(e.currentTarget).get("email") || "").trim()
    setEmail(address)
    requestCode(address)
  }

  const submitCode = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const otp = String(new FormData(e.currentTarget).get("otp") || "")
    if (!/^\d{6}$/.test(otp)) return setError("Enter the 6-digit code from the email.")
    setLoading(true)
    setError("")
    try {
      const result = await api<Record<string, string>>(`${copy.base}/verify`, { method: "POST", body: JSON.stringify({ email, otp }) })
      setToken(result[copy.tokenKey])
      setInfo("")
      setStep("password")
    } catch (err) {
      setError(errorMessage(err, "The code could not be verified."))
    } finally {
      setLoading(false)
    }
  }

  const submitPassword = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const password = String(fd.get("password") || "")
    const confirm = String(fd.get("confirm") || "")
    const problem = passwordProblem(password)
    if (problem) return setError(problem)
    if (password !== confirm) return setError("Passwords do not match.")
    setLoading(true)
    setError("")
    try {
      const result = await api<MeResponse & { message: string }>(`${copy.base}/complete`, {
        method: "POST", body: JSON.stringify({ [copy.tokenKey]: token, new_password: password, confirm_password: confirm }),
      })
      if (flow === "restore") acceptSession(result)
      setStep("done")
    } catch (err) {
      setError(errorMessage(err, "The request could not be completed."))
      if ((err as { code?: string }).code === "OTP_SESSION_EXPIRED") setStep("email")
    } finally {
      setLoading(false)
    }
  }

  if (user && step !== "done") {
    return (
      <main className="auth"><section className="auth-main auth-single"><div className="auth-card">
        <Logo />
        <div className="auth-heading"><h1>You are signed in</h1><p>Sign out first to {flow === "reset" ? "reset a password" : "restore a different account"}. You can change your password from Settings.</p></div>
        <Link className="button primary wide" to="/">Go to EnergiQ</Link>
      </div></section></main>
    )
  }

  return (
    <main className="auth">
      <section className="auth-main auth-single">
        <div className="auth-card">
          <Logo />
          <ol className="steps" aria-label="Progress">
            {(["email", "code", "password"] as const).map((s, i) => (
              <li key={s} className={step === s ? "active" : ["email", "code", "password", "done"].indexOf(step) > i ? "complete" : ""}>
                {i + 1}. {s === "email" ? "Email" : s === "code" ? "Verify" : "New password"}
              </li>
            ))}
          </ol>
          {step === "done" ? (
            <div className="success-panel">
              <div className="success-icon"><CheckCircle2 /></div>
              <h1>{flow === "reset" ? "Password updated" : "Welcome back"}</h1>
              <p>{copy.done}</p>
              {flow === "reset"
                ? <Link className="button primary wide" to="/login">Sign in with your new password</Link>
                : <button className="button primary wide" onClick={() => nav("/")}>Open my dashboard</button>}
            </div>
          ) : (
            <>
              <div className="auth-heading">
                <h1>{copy.title}</h1>
                <p>{step === "email" ? copy.intro : step === "code" ? <>Enter the code sent to <b>{email}</b>. It expires in 10 minutes.</> : "Choose a new password for your account."}</p>
              </div>
              {info && !error && <Alert tone="info">{info}</Alert>}
              {error && <Alert tone="error">{error}</Alert>}
              {error && step === "email" && flow === "reset" && errorCode === "ACCOUNT_DEACTIVATED" && (
                <button type="button" className="button secondary wide" onClick={() => { rememberRecoveryEmail(email); nav("/restore-account") }}>Restore this account instead</button>
              )}
              {error && step === "email" && flow === "restore" && errorCode === "ACCOUNT_ACTIVE" && (
                <Link className="button secondary wide" to="/forgot-password">Forgot your password? Reset it</Link>
              )}

              {step === "email" && (
                <form className="modal-form" onSubmit={submitEmail}>
                  <Field label="Email address" name="email" type="email" autoComplete="email" defaultValue={email} placeholder="name@example.com" />
                  {flow === "restore" && (
                    <label className="check"><input type="checkbox" required /> I want to restore my deactivated EnergiQ account.</label>
                  )}
                  <button className="button primary wide" disabled={loading}>{loading ? <><RefreshCw className="spin" /> Sending…</> : "Send code"}</button>
                </form>
              )}

              {step === "code" && (
                <form className="modal-form" onSubmit={submitCode}>
                  <OtpField />
                  <button className="button primary wide" disabled={loading}>{loading ? <><RefreshCw className="spin" /> Verifying…</> : <><MailCheck /> Verify code</>}</button>
                  <div className="form-row">
                    <button type="button" className="text-link" onClick={() => { setStep("email"); setError(""); setInfo("") }}>Use a different email</button>
                    <button type="button" className="text-link" disabled={cooldown > 0 || loading} onClick={() => requestCode(email)}>
                      {cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}
                    </button>
                  </div>
                </form>
              )}

              {step === "password" && (
                <form className="modal-form" onSubmit={submitPassword}>
                  <PasswordField label="New password" name="password" autoComplete="new-password" hint={PASSWORD_HINT} />
                  <PasswordField label="Confirm new password" name="confirm" autoComplete="new-password" placeholder="Repeat password" />
                  <button className="button primary wide" disabled={loading}>
                    {loading ? <><RefreshCw className="spin" /> Saving…</> : flow === "reset" ? "Reset password" : "Restore my account"}
                  </button>
                </form>
              )}
              <p className="auth-switch">Remembered your password? <Link to="/login">Back to sign in</Link></p>
            </>
          )}
        </div>
      </section>
    </main>
  )
}
