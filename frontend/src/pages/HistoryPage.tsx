import type { AnalysisRun } from '../api/client'
import { useAnalyses } from '../api/queries'
import { StatusBadge } from '../components/Badge'
import { Card } from '../components/Card'
import { RunTrendChart } from '../components/charts/RunTrendChart'
import { DataTable, type Column } from '../components/DataTable'
import { NoDataYet } from '../components/NoDataYet'
import { ErrorState, Loading } from '../components/States'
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

/** Analysis runs, newest first, and how waste and savings changed across them (R7.7). */
export function HistoryPage() {
  const analyses = useAnalyses()
  const runs = analyses.data?.items ?? []
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">History</h1>
      {analyses.isPending && <Loading />}
      {analyses.isError && <ErrorState error={analyses.error} onRetry={() => analyses.refetch()} />}
      {analyses.data &&
        (runs.length === 0 ? (
          <NoDataYet title="No analysis runs yet" message="A run starts after each upload, scan, demo load, or manual run." />
        ) : (
          <>
            <Card title="Open waste and realized savings per run">
              <RunTrendChart runs={runs} />
            </Card>
            {analyses.data.total > runs.length && (
              <p className="text-sm text-slate-500">
                Latest {runs.length} of {analyses.data.total} runs.
              </p>
            )}
            <DataTable caption="Analysis runs" columns={COLUMNS} rows={runs} rowKey={(r) => r.id} />
          </>
        ))}
    </section>
  )
}
