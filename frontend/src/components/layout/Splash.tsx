"use client"

import { Logo } from "@/components/ui/Logo"

export function Splash({ exiting }: { exiting: boolean }) {
  return (
    <main
      className={`splash ${exiting ? "exiting" : ""}`}
      aria-live="polite"
      aria-label="EnergiQ is loading"
    >
      <div className="splash-orb orb-one" />
      <div className="splash-orb orb-two" />
      <div className="splash-content">
        <Logo splash />
        <p>Smarter Energy. Better Decisions.</p>
        <div className="splash-loader" aria-hidden="true">
          <span />
        </div>
      </div>
    </main>
  )
}
