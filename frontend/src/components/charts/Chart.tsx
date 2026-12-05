"use client"

import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { money, shortPeriod } from "@/lib/format"
import { Building } from "@/lib/types"

export type ChartType = "bill" | "units" | "rate"

/** Charts are drawn only from stored bill records, oldest to newest, limited to `months`. */
export function Chart({ type, building, months = 13 }: { type: ChartType; building?: Building; months?: number }) {
  const rows = (building?.bills || []).slice(0, months).reverse().map((bill) => ({
    month: shortPeriod(bill.period),
    amount: bill.amount,
    units: bill.units,
    rate: bill.amount != null && bill.units ? Math.round((bill.amount / bill.units) * 100) / 100 : null,
  }))
  if (!rows.length) return <div className="empty-small"><p>No bill history is available for this building yet.</p></div>
  return (
    <div className="chart" role="img" aria-label={`${type === "bill" ? "Payable amount" : type === "units" ? "Units consumed" : "Cost per unit"} by month`}>
      <ResponsiveContainer width="100%" height="100%">
        {type === "bill" ? (
          <AreaChart data={rows} margin={{ left: 2, right: 16, top: 10 }}>
            <defs>
              <linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor="#12366A" stopOpacity=".18" />
                <stop offset="1" stopColor="#12366A" stopOpacity="0" />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="month" fontSize={11} />
            <YAxis width={58} fontSize={11} tickFormatter={(v) => `${Math.round(Number(v) / 1000)}k`} />
            <Tooltip formatter={(v) => (v == null ? "Not available" : money(Number(v)))} />
            <Area type="monotone" dataKey="amount" name="Payable" stroke="#12366A" strokeWidth={2.5} fill="url(#g)" connectNulls={false} />
          </AreaChart>
        ) : type === "units" ? (
          <BarChart data={rows}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="month" fontSize={11} />
            <YAxis width={42} fontSize={11} />
            <Tooltip formatter={(v) => (v == null ? "Not available" : `${v} kWh`)} />
            <Bar dataKey="units" name="Units" fill="#39B54A" radius={[4, 4, 0, 0]} />
          </BarChart>
        ) : (
          <LineChart data={rows} margin={{ left: 2, right: 16, top: 10 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="month" fontSize={11} />
            <YAxis width={42} fontSize={11} />
            <Tooltip formatter={(v) => (v == null ? "Not available" : `PKR ${v} per kWh`)} />
            <Line type="monotone" dataKey="rate" name="PKR/kWh" stroke="#119DCC" strokeWidth={2.5} dot={{ r: 3 }} connectNulls={false} />
          </LineChart>
        )}
      </ResponsiveContainer>
    </div>
  )
}
