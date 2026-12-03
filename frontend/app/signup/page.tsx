"use client"

import { Auth } from "@/features/auth/Auth"
import { Navigate } from "@/lib/router"
import { destinationFor } from "@/lib/destination"
import { useEnergiq } from "@/state/energiq-context"

export default function SignupPage() {
  const { user, buildings } = useEnergiq()
  if (user) return <Navigate to={destinationFor(user, buildings)} replace />
  return <Auth mode="signup" />
}
