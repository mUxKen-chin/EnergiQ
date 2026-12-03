// Thin client for the EnergiQ API.
//
// * Authentication uses HttpOnly cookies set by the API; no token is ever readable from JS
//   or stored in localStorage.
// * Every request carries the X-Requested-With header the API requires for CSRF protection.
// * When an access token expires, exactly one refresh request is made — even across tabs
//   (Web Locks API) — and the original request is retried once.

export const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api").replace(/\/$/, "")
export const SESSION_EXPIRED_EVENT = "energiq:session-expired"

export class ApiError extends Error {
  status: number
  code?: string
  fields?: Record<string, string>
  retryAfter?: number
  constructor(message: string, status: number, code?: string, fields?: Record<string, string>, retryAfter?: number) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields
    this.retryAfter = retryAfter
  }
}

const NO_REFRESH = ["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout", "/auth/password-reset/", "/auth/restore/"]

function send(path: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers || {})
  headers.set("X-Requested-With", "EnergiQ")
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json")
  return fetch(`${API_BASE}${path}`, { ...options, headers, credentials: "include", cache: "no-store" })
}

let refreshing: Promise<boolean> | null = null

async function refreshOnce(): Promise<boolean> {
  const run = async () => {
    try {
      return (await send("/auth/refresh", { method: "POST" })).ok
    } catch {
      return false
    }
  }
  if (!refreshing) {
    refreshing = (async () => {
      const locks = typeof navigator !== "undefined" ? (navigator as Navigator & { locks?: LockManager }).locks : undefined
      return locks ? locks.request("energiq-refresh", run) : run()
    })().finally(() => {
      refreshing = null
    })
  }
  return refreshing
}

async function execute(path: string, options: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await send(path, options)
    if (response.status === 401 && !NO_REFRESH.some((part) => path.startsWith(part))) {
      if (await refreshOnce()) response = await send(path, options)
      if (response.status === 401 && typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
    }
  } catch {
    throw new ApiError("Cannot reach the EnergiQ server. Check your connection and that the backend is running.", 0, "NETWORK")
  }
  return response
}

async function toError(response: Response): Promise<ApiError> {
  const payload = await response.json().catch(() => ({}))
  const detail = payload?.detail
  const retryAfter = Number(response.headers.get("Retry-After")) || undefined
  if (detail && typeof detail === "object" && !Array.isArray(detail))
    return new ApiError(detail.message || "The request could not be completed.", response.status, detail.code, detail.fields, retryAfter)
  if (typeof detail === "string") return new ApiError(detail, response.status, undefined, undefined, retryAfter)
  return new ApiError(response.status >= 500 ? "The server could not complete the request. Please try again." : "The request could not be completed.", response.status)
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await execute(path, options)
  if (!response.ok) throw await toError(response)
  return (await response.json().catch(() => ({}))) as T
}

/** Like api(), but returns the raw Response (used when the answer may be JSON or a PDF). */
export async function apiResponse(path: string, options: RequestInit = {}): Promise<Response> {
  const response = await execute(path, options)
  if (!response.ok) throw await toError(response)
  return response
}

export function errorMessage(error: unknown, fallback = "Something went wrong. Please try again.") {
  return error instanceof Error && error.message ? error.message : fallback
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
