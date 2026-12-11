import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { BreakdownItem } from '../../api/client'
import { humanize } from '../../lib/format'
import { moneyTick, moneyTooltip } from './format'
import { NoOpenWaste } from './NoOpenWaste'
import { SERIES_COLORS } from './palette'

/** Monthly waste per category, largest first. Horizontal bars keep long category names readable. */
export function WasteBarChart({ items }: { items: BreakdownItem[] }) {
  if (items.length === 0) return <NoOpenWaste />
  const data = items.map((item) => ({ name: humanize(item.key), cost: Number(item.monthly_cost) }))
  return (
    <ResponsiveContainer width="100%" height={260}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
        <CartesianGrid strokeDasharray="3 3" horizontal={false} />
        <XAxis type="number" tickFormatter={moneyTick} tick={{ fontSize: 12 }} />
        <YAxis type="category" dataKey="name" tick={{ fontSize: 12 }} width={130} />
        <Tooltip formatter={moneyTooltip} />
        <Bar dataKey="cost" name="Monthly waste" fill={SERIES_COLORS[0]} radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  )
}
