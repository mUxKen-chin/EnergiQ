"use client"

import { FileBarChart } from "lucide-react"
import { Card, PageHead } from "@/components/ui/common"

export function Reports() {
  return <><PageHead title="Reports" desc="Report generation will use verified bill records from your EnergiQ account."/><Card title="Coming Soon"><div className="empty-small"><FileBarChart/><b>Report generation is not active yet</b><p>Exportable summaries will be enabled after the core billing workflows are complete. No sample reports are presented as your own data.</p></div></Card></>
}
