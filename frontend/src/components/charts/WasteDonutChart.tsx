import { Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import type { BreakdownItem } from '../../api/client'
import { foldBreakdown } from '../../lib/trend'
import { legendLabel, moneyTooltip } from './format'
import { NoOpenWaste } from './NoOpenWaste'
import { MAX_SERIES, seriesColor } from './palette'

/** Share of monthly waste per provider or per region. Small slices add up to "Other". */
export function WasteDonutChart({ items }: { items: BreakdownItem[] }) {
  if (items.length === 0) return <NoOpenWaste />
  const data = foldBreakdown(items, MAX_SERIES)
  // Padding separates slices; a single full ring would show it as a gap.
  const paddingAngle = data.length > 1 ? 2 : 0
  return (
    <ResponsiveContainer width="100%" height={260}>
      <PieChart>
        <Pie data={data} dataKey="value" nameKey="name" innerRadius={60} outerRadius={95} paddingAngle={paddingAngle}>
          {data.map((entry, index) => (
            <Cell key={entry.name} fill={seriesColor(index)} />
          ))}
        </Pie>
        <Tooltip formatter={moneyTooltip} />
        <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendLabel} />
      </PieChart>
    </ResponsiveContainer>
  )
}
