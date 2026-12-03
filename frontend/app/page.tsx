"use client"

import { Navigate } from "@/lib/router"
import { destinationFor } from "@/lib/destination"
import { useEnergiq } from "@/state/energiq-context"

export default function Home() {
  const { user, buildings } = useEnergiq()
  return <Navigate to={destinationFor(user, buildings)} replace />
}
