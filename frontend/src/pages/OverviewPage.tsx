import { useState } from 'react'
import type { Finding, Summary } from '../api/client'
import { useCostTrend, useSummary } from '../api/queries'
import { StatusBadge } from '../components/Badge'
import { Card } from '../components/Card'
import { SpendTrendChart } from '../components/charts/SpendTrendChart'
import { WasteBarChart } from '../components/charts/WasteBarChart'
import { WasteDonutChart } from '../components/charts/WasteDonutChart'
import { DataTable, type Column } from '../components/DataTable'
import { KpiCard } from '../components/KpiCard'
import { NoDataYet } from '../components/NoDataYet'
import { ResourceCell } from '../components/ResourceCell'
import { ErrorState, Loading } from '../components/States'
import { formatMoney } from '../lib/format'
import { hasNoData } from '../lib/summary'

const TOP_COLUMNS: Column<Finding>[] = [
  { header: 'Resource', render: (f) => <ResourceCell finding={f} /> },
  { header: 'Rule', render: (f) => f.rule_title },
  { header: 'Provider', render: (f) => f.provider },
  { header: 'Region', render: (f) => f.region ?? '-' },
  { header: 'Status', render: (f) => <StatusBadge status={f.status} /> },
  { header: 'Monthly cost', render: (f) => formatMoney(f.monthly_cost), align: 'right' },
]

/** KPIs, waste breakdowns, spend trend, and the ten most expensive findings (design section 11.2). */
export function OverviewPage() {
  const summary = useSummary()

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Overview</h1>
      {summary.isPending && <Loading />}
      {summary.isError && <ErrorState error={summary.error} onRetry={() => summary.refetch()} />}
      {summary.data && (hasNoData(summary.data) ? <NoDataYet /> : <OverviewContent summary={summary.data} />)}
    </section>
  )
}

/** The KPIs, charts, and top findings once there is data. */
function OverviewContent({ summary }: { summary: Summary }) {
  const [breakdown, setBreakdown] = useState<'provider' | 'region'>('provider')
  return (
    <>
      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <KpiCard label="Monthly waste" value={formatMoney(summary.total_monthly_waste)} hint="Open and acknowledged findings" />
        <KpiCard label="Annual waste" value={formatMoney(summary.annual_waste)} hint="Monthly waste times 12" />
        <KpiCard label="Open findings" value={String(summary.open_findings)} />
        <KpiCard
          label="Realized monthly savings"
          value={formatMoney(summary.realized_monthly_savings)}
          hint={`${summary.resolved_findings} resolved findings`}
        />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Monthly waste by category">
          <WasteBarChart items={summary.by_category} />
        </Card>
        <Card
          title={`Monthly waste by ${breakdown}`}
          actions={
            <fieldset className="flex gap-1 text-xs">
              <legend className="sr-only">Group waste by</legend>
              {(['provider', 'region'] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  aria-pressed={breakdown === option}
                  onClick={() => setBreakdown(option)}
                  className={`rounded px-2 py-1 ${breakdown === option ? 'bg-slate-900 text-white' : 'bg-slate-100'}`}
                >
                  {option === 'provider' ? 'Provider' : 'Region'}
                </button>
              ))}
            </fieldset>
          }
        >
          <WasteDonutChart items={breakdown === 'provider' ? summary.by_provider : summary.by_region} />
        </Card>
      </div>
      <SpendTrendCard />
      <Card title="Top 10 open findings by monthly cost">
        <DataTable
          caption="Top 10 open findings"
          columns={TOP_COLUMNS}
          rows={summary.top_findings}
          rowKey={(f) => f.id}
          rowHref={(f) => `/findings?id=${f.id}`}
          emptyMessage="No open findings."
        />
      </Card>
    </>
  )
}

/** Daily spend by service. It loads separately, so the KPIs do not wait for it. */
function SpendTrendCard() {
  const trend = useCostTrend(30)
  return (
    <Card title="Daily spend by service, last 30 days of billing data">
      {trend.isPending && <Loading />}
      {trend.isError && <ErrorState error={trend.error} />}
      {trend.data &&
        (trend.data.points.length === 0 ? (
          <p className="text-sm text-slate-500">No billing data uploaded yet.</p>
        ) : (
          <SpendTrendChart trend={trend.data} />
        ))}
    </Card>
  )
}
