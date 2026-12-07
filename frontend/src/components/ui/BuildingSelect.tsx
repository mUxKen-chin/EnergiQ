"use client"

import {
  Building2,
  ChevronDown,
} from "lucide-react"
import { useEnergiq } from "@/state/energiq-context"

export function BuildingSelect({ compact = false, className = "" }: { compact?: boolean; className?: string }) {
  const { buildings, selectedBuildingId, selectBuilding } = useEnergiq()
  return (
    <label className={`select-wrap ${compact ? "compact" : ""} ${className}`}>
      <Building2 />
      <select
        aria-label="Select building"
        value={selectedBuildingId}
        disabled={!buildings.length}
        onChange={(e) => selectBuilding(e.target.value)}
      >
        {!buildings.length && <option value="">No buildings</option>}
        {buildings.map((building) => (
          <option key={building.id} value={building.id}>
            {building.name}
          </option>
        ))}
      </select>
      <ChevronDown />
    </label>
  )
}
