"use client"

import { useEffect, useState } from "react"
import { ChevronDown, Mail } from "lucide-react"
import { Card, Empty, PageHead } from "@/components/ui/common"
import { api } from "@/lib/api"

const FAQS: [string, string][] = [
  ["How do I add a building?", "Open My Buildings and choose Add building. Enter a name, the city, the electricity provider and the Customer ID printed on the bill (LESCO: 7 digits, FESCO: 10 digits). Each Customer ID can be registered to one EnergiQ account only."],
  ["How is my bill retrieved?", "Choose Retrieve bill (it also opens right after you add a building). EnergiQ opens the official PITC bill portal (bill.pitc.com.pk) for the building's Customer ID and shows you the portal's picture code. Type the code, and EnergiQ reads the billing month, units, amounts, due date and the 12-month history printed on the bill. If a code is wrong, a new picture appears."],
  ["What if retrieval does not work?", "The building is always saved. You can try again later, or use Upload PDF: it shows your Customer ID and a link to the official portal, where you open the bill and save it as a PDF (Ctrl + P, then Save as PDF). Uploaded PDFs go through exactly the same checks and are not kept after they are read."],
  ["Why can I download only the latest bill PDF?", "The provider portal publishes only the current bill. When you download, EnergiQ fetches it live from the portal (you type the portal's picture code), checks it is the right bill and passes it to you without keeping a copy. Older months come from the history table on a bill, so there is no separate PDF for them."],
  ["How should I read the dashboard figures?", "All figures come from your stored bills. The 12-month average uses the latest 12 billing months; the cost per unit is the payable amount divided by units, so taxes and adjustments are included."],
  ["What does the What-If Simulator estimate?", "It applies a transparent calculation to a baseline from your bills: units are reduced by the percentage and days you choose, and multiplied by the per-unit price (optionally changed). It is not a prediction or a guarantee."],
  ["I forgot my password or deactivated my account.", "Use Forgot password? on the sign-in page to reset it with a 6-digit code sent to your email. If you deactivated your account, use Restore a deactivated account; your buildings and bill history come back exactly as they were."],
]

export function Help() {
  const [support, setSupport] = useState<string[]>([])
  useEffect(() => { api<{ emails: string[] }>("/support").then((r) => setSupport(r.emails)).catch(() => setSupport([])) }, [])
  return (
    <>
      <PageHead title="Help & Support" desc="Answers about using EnergiQ." />
      <div className="help-grid">
        <Card title="Frequently asked questions">
          {FAQS.map(([q, a]) => (
            <details key={q}>
              <summary>{q}<ChevronDown /></summary>
              <p>{a}</p>
            </details>
          ))}
        </Card>
        <Card title="Need more help?" sub={support.length ? `Support: ${support.join(" · ")}` : undefined}>
          <Empty icon={<Mail />} title="Contact EnergiQ support"
            action={support.length ? <div className="support-links">{support.map((email) => <a key={email} className="button primary" href={`mailto:${email}?subject=EnergiQ%20support`}>Email {email}</a>)}</div> : undefined}>
            For problems the answers on the left do not solve, email the EnergiQ support team. Include the email address of your EnergiQ account, but never your password.
          </Empty>
        </Card>
      </div>
    </>
  )
}
