export const money = (value: number) => `PKR ${Math.round(value).toLocaleString("en-PK")}`

export const moneyOr = (value: number | null | undefined, fallback = "Not available") => (value == null ? fallback : money(value))

export const unitsOr = (value: number | null | undefined, fallback = "Not available") => (value == null ? fallback : `${value.toLocaleString("en-PK")} kWh`)

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

/** "2026-10" -> "Oct '26" (chart axis labels keep the year so months from different years never merge). */
export function shortPeriod(period: string) {
  const [year, month] = period.split("-")
  return `${MONTHS[Number(month) - 1]} '${year.slice(2)}`
}

export function formatDate(value: string | null | undefined, fallback = "Not available") {
  if (!value) return fallback
  const date = new Date(value.length === 10 ? `${value}T00:00:00` : value)
  return Number.isNaN(date.getTime()) ? fallback : date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" })
}

export function formatDateTime(value: string | null | undefined) {
  if (!value) return ""
  const date = new Date(value)
  return date.toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })
}

export function timeAgo(value: string) {
  const seconds = Math.max(0, (Date.now() - new Date(value).getTime()) / 1000)
  if (seconds < 60) return "just now"
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`
  return `${Math.floor(seconds / 86400)} d ago`
}

export const methodLabel = (method: string) => (method === "PDF_UPLOAD" ? "PDF upload" : method === "AUTOMATIC" ? "Automatic retrieval" : method)

export const initials = (name: string) =>
  name.split(" ").filter(Boolean).map((part) => part[0]).join("").slice(0, 2).toUpperCase() || "?"
