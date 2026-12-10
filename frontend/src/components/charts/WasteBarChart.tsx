import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { BreakdownItem } from '../../api/client'
import { formatMoney, humanize } from '../../lib/format'
import { SERIES_COLORS } from './palette'

/** Monthly waste per category, largest first. */
export function WasteBarChart({ items }: { items: BreakdownItem[] }) {
  const data = items.map((item) => ({ name: humanize(item.key), cost: Number(item.monthly_cost), count: item.count }))
  return (
    <ResponsiveContainer width="100%" height={260}>
      <BarChart data={data} margin={{ left: 8, right: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="name" tick={{ fontSize: 12 }} interval={0} />
        <YAxis tickFormatter={(value: number) => formatMoney(value)} tick={{ fontSize: 12 }} width={80} />
        <Tooltip formatter={(value) => formatMoney(Number(value))} />
        <Bar dataKey="cost" name="Monthly waste" fill={SERIES_COLORS[0]} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  )
}
