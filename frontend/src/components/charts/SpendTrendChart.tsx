import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { CostTrend } from '../../api/client'
import { pivotTrend } from '../../lib/trend'
import { formatMoney, formatShortDate } from '../../lib/format'
import { seriesColor } from './palette'

/** Daily spend per service over the billing window. */
export function SpendTrendChart({ trend }: { trend: CostTrend }) {
  const { rows, keys } = pivotTrend(trend)
  return (
    <ResponsiveContainer width="100%" height={280}>
      <LineChart data={rows} margin={{ left: 8, right: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="date" tickFormatter={formatShortDate} tick={{ fontSize: 12 }} />
        <YAxis tickFormatter={(value: number) => formatMoney(value)} tick={{ fontSize: 12 }} width={80} />
        <Tooltip formatter={(value) => formatMoney(Number(value))} labelFormatter={(label) => formatShortDate(String(label))} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {keys.map((key, index) => (
          <Line key={key} type="monotone" dataKey={key} stroke={seriesColor(index)} dot={false} strokeWidth={2} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  )
}
