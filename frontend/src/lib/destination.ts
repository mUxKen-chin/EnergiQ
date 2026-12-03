import type { Building, User } from "@/lib/types"

export function destinationFor(user: User | null, buildings: Building[]) {
  if (!user) return "/login"
  if (user.role === "admin") return "/admin/dashboard"
  return buildings.length ? "/dashboard" : "/onboarding"
}
