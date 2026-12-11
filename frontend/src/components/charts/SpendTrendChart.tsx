import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { CostTrend } from '../../api/client'
import { formatShortDate } from '../../lib/format'
import { pivotTrend } from '../../lib/trend'
import { legendLabel, moneyTick, moneyTooltip } from './format'
import { MAX_SERIES, seriesColor } from './palette'

/** Daily spend per service over the billing window. Small services add up to "Other". */
export function SpendTrendChart({ trend }: { trend: CostTrend }) {
  const { rows, keys } = pivotTrend(trend, MAX_SERIES)
  return (
    <ResponsiveContainer width="100%" height={280}>
      <LineChart data={rows} margin={{ left: 8, right: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="date" tickFormatter={formatShortDate} tick={{ fontSize: 12 }} />
        <YAxis tickFormatter={moneyTick} tick={{ fontSize: 12 }} width={80} />
        <Tooltip formatter={moneyTooltip} labelFormatter={(label) => formatShortDate(String(label))} />
        <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendLabel} />
        {keys.map((key, index) => (
          <Line key={key} type="monotone" dataKey={key} stroke={seriesColor(index)} dot={false} strokeWidth={2} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  )
}
