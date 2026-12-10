import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import type { BreakdownItem } from '../../api/client'
import { formatMoney } from '../../lib/format'
import { seriesColor } from './palette'

/** Share of monthly waste per provider or per region. */
export function WasteDonutChart({ items }: { items: BreakdownItem[] }) {
  const data = items.map((item) => ({ name: item.key, value: Number(item.monthly_cost) }))
  return (
    <ResponsiveContainer width="100%" height={260}>
      <PieChart>
        <Pie data={data} dataKey="value" nameKey="name" innerRadius={60} outerRadius={95} paddingAngle={2}>
          {data.map((entry, index) => (
            <Cell key={entry.name} fill={seriesColor(index)} />
          ))}
        </Pie>
        <Tooltip formatter={(value) => formatMoney(Number(value))} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
      </PieChart>
    </ResponsiveContainer>
  )
}
