import type { Metadata } from "next"
import localFont from "next/font/local"
import { AppGate } from "@/components/layout/AppGate"
import { EnergiqProvider } from "@/state/energiq-context"
import "./globals.css"

const dmSans = localFont({
  src: [
    { path: "../src/fonts/dm-sans-latin-400-normal.woff2", weight: "400" },
    { path: "../src/fonts/dm-sans-latin-500-normal.woff2", weight: "500" },
    { path: "../src/fonts/dm-sans-latin-600-normal.woff2", weight: "600" },
    { path: "../src/fonts/dm-sans-latin-700-normal.woff2", weight: "700" },
  ],
  variable: "--font-dm-sans",
  display: "swap",
})

export const metadata: Metadata = {
  title: "EnergiQ",
  description: "Track LESCO and FESCO electricity bills, consumption and costs for every building.",
  icons: { icon: "/favicon.png" },
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={dmSans.variable}>
      <body>
        <EnergiqProvider>
          <AppGate>{children}</AppGate>
        </EnergiqProvider>
      </body>
    </html>
  )
}
