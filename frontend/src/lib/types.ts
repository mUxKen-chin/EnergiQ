// Shapes returned by the EnergiQ API (see backend/app/serializers.py).

export type Role = "user" | "admin"
export type AccountStatus = "ACTIVE" | "INACTIVE" | "DEACTIVATED"
export type ProviderCode = "LESCO" | "FESCO"
export type RetrievalStatus = "IDLE" | "SUCCESS" | "FAILED"

export type User = {
  id: number
  full_name: string
  email: string
  role: Role
  status: AccountStatus
  created_at: string
}

export type Bill = {
  id: number
  building_id: number
  period: string // YYYY-MM, sortable
  month: string // "Oct 2026"
  record_type: "BILL" | "HISTORY"
  units: number | null
  current_bill: number | null
  amount: number | null // payable within due date
  amount_after_due: number | null
  due_date: string | null
  retrieval_method: "AUTOMATIC" | "PDF_UPLOAD"
  downloadable: boolean
  updated_at: string | null
}

export type Building = {
  id: number
  name: string
  customer_id: string
  provider: ProviderCode
  city: string
  status: "ACTIVE" | "INACTIVE"
  retrieval: { status: RetrievalStatus; message: string | null; updated_at: string | null }
  created_at: string
  bills: Bill[]
}

export type MeResponse = { user: User; buildings: Building[] }

export type BuildingSummary = {
  id: number
  name: string
  provider: ProviderCode
  customer_id_masked: string
  status: string
  records: number
  latest_month: string | null
  latest_amount: number | null
  latest_units: number | null
  change_vs_previous_pct: number | null
  months_in_window: number
  total_amount_12m: number | null
  average_amount_12m: number | null
  total_units_12m: number | null
  average_units_12m: number | null
  average_cost_per_unit: number | null
}

export type NotificationItem = {
  id: number
  building_id: number
  building_name: string
  method: string
  status: "SUCCESS" | "FAILED"
  message: string
  created_at: string
}

export const PROVIDERS: Record<ProviderCode, { name: string; idLength: number; portal: string }> = {
  LESCO: { name: "Lahore Electric Supply Company", idLength: 7, portal: "https://bill.pitc.com.pk/lescobill" },
  FESCO: { name: "Faisalabad Electric Supply Company", idLength: 10, portal: "https://bill.pitc.com.pk/fescobill" },
}

export const providerCodes = Object.keys(PROVIDERS) as ProviderCode[]

export const PASSWORD_HINT = "Use 8+ characters with at least one letter, one number and one symbol."

export function passwordProblem(value: string): string | null {
  if (value.length < 8 || value.length > 128) return "Password must be 8–128 characters long."
  if (!/[A-Za-z]/.test(value) || !/\d/.test(value) || !/[^A-Za-z0-9]/.test(value)) return PASSWORD_HINT
  if (value.trim() !== value) return "Password must not start or end with spaces."
  return null
}

export function customerIdProblem(provider: string, value: string): string | null {
  const config = PROVIDERS[provider as ProviderCode]
  if (!config) return "Select an electricity provider."
  if (!/^\d+$/.test(value) || value.length !== config.idLength) return `${provider} Customer IDs contain exactly ${config.idLength} digits.`
  return null
}
