import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import type { Finding, Summary } from '../api/client'
import { useCostTrend, useSummary } from '../api/queries'
import { StatusBadge } from '../components/Badge'
import { Card } from '../components/Card'
import { SpendTrendChart } from '../components/charts/SpendTrendChart'
import { WasteBarChart } from '../components/charts/WasteBarChart'
import { WasteDonutChart } from '../components/charts/WasteDonutChart'
import { DataTable, type Column } from '../components/DataTable'
import { DemoButton } from '../components/DemoButton'
import { KpiCard } from '../components/KpiCard'
import { ResourceCell } from '../components/ResourceCell'
import { EmptyState, ErrorState, Loading } from '../components/States'
import { formatMoney } from '../lib/format'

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
      {summary.data && (isEmpty(summary.data) ? <NoDataYet /> : <OverviewContent summary={summary.data} />)}
    </section>
  )
}

function isEmpty(summary: Summary): boolean {
  return summary.last_analysis === null && summary.open_findings === 0 && summary.resolved_findings === 0
}

function NoDataYet() {
  return (
    <EmptyState
      title="No data yet"
      message="Upload a billing export or inventory on the Data Sources page, or load the demo data."
      action={
        <span className="inline-flex items-center gap-3">
          <DemoButton />
          <Link to="/data-sources" className="text-sm font-medium underline">
            Go to Data Sources
          </Link>
        </span>
      }
    />
  )
}

function OverviewContent({ summary }: { summary: Summary }) {
  const navigate = useNavigate()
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
            <div role="group" aria-label="Group waste by" className="flex gap-1 text-xs">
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
            </div>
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
          onRowClick={(f) => navigate(`/findings?id=${f.id}`)}
          emptyMessage="No open findings."
        />
      </Card>
    </>
  )
}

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
