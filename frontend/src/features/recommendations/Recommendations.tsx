"use client"

import { Lightbulb } from "lucide-react"
import { BuildingSelect } from "@/components/ui/BuildingSelect"
import { Card, PageHead } from "@/components/ui/common"

export function Recommendations() {
  return <><PageHead title="Recommendations" desc="Personalized recommendations are planned for the future AI/analytics phase." actions={<BuildingSelect className="mobile-only" />}/><Card title="Coming Soon"><div className="empty-small"><Lightbulb/><b>Recommendations are not active yet</b><p>EnergiQ will introduce recommendations after validated bill history and the recommendation logic are implemented. No savings figures or AI-generated advice are shown in this version.</p></div></Card></>
}
