"use client"

import { Activity, ChevronRight, Sparkles } from "lucide-react"

export function Coming({ type }: { type: "copilot" | "anomalies" }) {
  const copilot = type === "copilot"
  return (
    <div className="coming">
      <span className="coming-icon">{copilot ? <Sparkles /> : <Activity />}</span>
      <span className="badge info">Coming Soon</span>
      <h1>{copilot ? "AI Energy Copilot" : "Anomaly Detection"}</h1>
      <p>
        {copilot
          ? "A planned assistant for asking questions about your stored bills and EnergiQ analytics. It is part of the next project phase and is not active."
          : "A planned module to flag unusual monthly bills once enough history is available. It is part of the next project phase and no alerts are generated yet."}
      </p>
      {copilot && (
        <>
          <div className="examples">
            {["Why did my electricity bill increase?", "How does this month compare with last year?", "Which building costs the most per unit?"].map((x) => (
              <button disabled key={x}>{x}<ChevronRight /></button>
            ))}
          </div>
          <small>Example questions only. No AI service is connected.</small>
        </>
      )}
    </div>
  )
}
