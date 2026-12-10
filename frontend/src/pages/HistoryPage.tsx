import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { AnalysisRun } from '../api/client'
import { useAnalyses } from '../api/queries'
import { StatusBadge } from '../components/Badge'
import { Card } from '../components/Card'
import { SERIES_COLORS } from '../components/charts/palette'
import { DataTable, type Column } from '../components/DataTable'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatDateTime, formatMoney, humanize } from '../lib/format'

const COLUMNS: Column<AnalysisRun>[] = [
  { header: 'Run', render: (r) => `#${r.id}` },
  { header: 'Started', render: (r) => formatDateTime(r.started_at) },
  { header: 'Trigger', render: (r) => humanize(r.trigger) },
  { header: 'Status', render: (r) => <StatusBadge status={r.status} /> },
  { header: 'New', render: (r) => r.findings_new, align: 'right' },
  { header: 'Resolved', render: (r) => r.findings_resolved, align: 'right' },
  { header: 'Open', render: (r) => r.findings_open, align: 'right' },
  { header: 'Monthly waste', render: (r) => formatMoney(r.total_monthly_waste), align: 'right' },
  { header: 'Realized savings', render: (r) => formatMoney(r.realized_monthly_savings), align: 'right' },
]

/** Every analysis run, and how waste and savings changed across runs (design section 11.2). */
export function HistoryPage() {
  const analyses = useAnalyses()
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">History</h1>
      {analyses.isPending && <Loading />}
      {analyses.isError && <ErrorState error={analyses.error} onRetry={() => analyses.refetch()} />}
      {analyses.data &&
        (analyses.data.items.length === 0 ? (
          <EmptyState title="No analysis runs yet" message="Runs appear here after each upload, scan, or manual run." />
        ) : (
          <>
            <Card title="Open waste and realized savings per run">
              <RunChart runs={analyses.data.items} />
            </Card>
            <DataTable caption="Analysis runs" columns={COLUMNS} rows={analyses.data.items} rowKey={(r) => r.id} />
          </>
        ))}
    </section>
  )
}

function RunChart({ runs }: { runs: AnalysisRun[] }) {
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
        <YAxis tickFormatter={(value: number) => formatMoney(value)} tick={{ fontSize: 12 }} width={80} />
        <Tooltip formatter={(value) => formatMoney(Number(value))} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Line type="monotone" dataKey="waste" name="Open monthly waste" stroke={SERIES_COLORS[1]} strokeWidth={2} />
        <Line type="monotone" dataKey="savings" name="Realized monthly savings" stroke={SERIES_COLORS[2]} strokeWidth={2} />
      </LineChart>
    </ResponsiveContainer>
  )
}
