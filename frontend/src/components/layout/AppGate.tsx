"use client"

import { ReactNode } from "react"
import { Splash } from "@/components/layout/Splash"
import { useEnergiq } from "@/state/energiq-context"

export function AppGate({ children }: { children: ReactNode }) {
  const { ready } = useEnergiq()
  if (!ready) return <Splash exiting={false} />
  return <>{children}</>
}
