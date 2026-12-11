import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { AnalysisRun } from '../../api/client'
import { legendLabel, moneyTick, moneyTooltip } from './format'
import { SERIES_COLORS } from './palette'

/** Open waste and realized savings after each successful run, oldest first (R7.7). */
export function RunTrendChart({ runs }: { runs: AnalysisRun[] }) {
  const data = runs
    .filter((run) => run.status === 'succeeded')
    .map((run) => ({
      run: `#${run.id}`,
      waste: Number(run.total_monthly_waste),
      savings: Number(run.realized_monthly_savings),
    }))
    .reverse()
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={data} margin={{ left: 8, right: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="run" tick={{ fontSize: 12 }} />
        <YAxis tickFormatter={moneyTick} tick={{ fontSize: 12 }} width={80} />
        <Tooltip formatter={moneyTooltip} />
        <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendLabel} />
        <Line type="monotone" dataKey="waste" name="Open monthly waste" stroke={SERIES_COLORS[0]} strokeWidth={2} />
        <Line type="monotone" dataKey="savings" name="Realized monthly savings" stroke={SERIES_COLORS[1]} strokeWidth={2} />
      </LineChart>
    </ResponsiveContainer>
  )
}
