import {
  Activity,
  BarChart3,
  Building2,
  FileBarChart,
  Gauge,
  History,
  LayoutDashboard,
  Lightbulb,
  ServerCog,
  Settings,
  Sparkles,
  Users,
  WalletCards,
} from "lucide-react"

export const userNav = [
  ["Dashboard", "/dashboard", LayoutDashboard],
  ["My Buildings", "/buildings", Building2],
  ["Bill History", "/bills", WalletCards],
  ["Energy Analytics", "/analytics", BarChart3],
  ["What-If Simulator", "/simulator", Gauge],
  ["Recommendations", "/recommendations", Lightbulb, "Soon"],
  ["AI Energy Copilot", "/copilot", Sparkles, "Soon"],
  ["Anomaly Detection", "/anomalies", Activity, "Soon"],
  ["Reports", "/reports", FileBarChart, "Soon"],
] as const

export const adminNav = [
  ["Admin Dashboard", "/admin/dashboard", LayoutDashboard],
  ["User Management", "/admin/users", Users],
  ["Buildings", "/admin/buildings", Building2],
  ["System Status", "/admin/monitoring", ServerCog],
  ["Activity Logs", "/admin/activity", History],
  ["System Settings", "/admin/settings", Settings],
] as const
