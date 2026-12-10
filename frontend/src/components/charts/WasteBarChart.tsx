import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { BreakdownItem } from '../../api/client'
import { formatMoney, humanize } from '../../lib/format'
import { SERIES_COLORS } from './palette'

/** Monthly waste per category, largest first. Horizontal bars keep long category names readable. */
export function WasteBarChart({ items }: { items: BreakdownItem[] }) {
  const data = items.map((item) => ({ name: humanize(item.key), cost: Number(item.monthly_cost) }))
  return (
    <ResponsiveContainer width="100%" height={260}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis type="number" tickFormatter={(value: number) => formatMoney(value)} tick={{ fontSize: 12 }} />
        <YAxis type="category" dataKey="name" tick={{ fontSize: 12 }} width={130} />
        <Tooltip formatter={(value) => formatMoney(Number(value))} />
        <Bar dataKey="cost" name="Monthly waste" fill={SERIES_COLORS[0]} radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  )
}
