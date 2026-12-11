import type { Rule } from '../api/client'
import { useRules } from '../api/queries'
import { Badge } from '../components/Badge'
import { DataTable, type Column } from '../components/DataTable'
import { ErrorState, Loading } from '../components/States'
import { humanize } from '../lib/format'

const COLUMNS: Column<Rule>[] = [
  {
    header: 'Rule',
    render: (r) => (
      <div className="max-w-md">
        <div className="font-medium">{r.title}</div>
        <div className="text-xs text-slate-500">{r.id}</div>
        <p className="mt-1 text-xs text-slate-600">{r.description}</p>
      </div>
    ),
    wrap: true,
  },
  { header: 'Provider', render: (r) => r.provider },
  { header: 'Category', render: (r) => humanize(r.category) },
  { header: 'Needs', render: (r) => humanize(r.needs) },
  { header: 'Thresholds', render: (r) => <Thresholds values={r.thresholds} /> },
  { header: 'Enabled', render: (r) => <Badge tone={r.enabled ? 'green' : 'gray'}>{r.enabled ? 'on' : 'off'}</Badge> },
  { header: 'Open findings', render: (r) => r.open_findings, align: 'right' },
]

/** Every detection rule with its description, the thresholds in effect, and its open finding count (R7.6). */
export function RulesPage() {
  const rules = useRules()
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Rules</h1>
      {rules.isPending && <Loading />}
      {rules.isError && <ErrorState error={rules.error} onRetry={() => rules.refetch()} />}
      {rules.data && <DataTable caption="Rules" columns={COLUMNS} rows={rules.data} rowKey={(r) => r.id} />}
    </section>
  )
}

/** A rule's thresholds as `name = value` lines, or "none". */
function Thresholds({ values }: { values: Record<string, unknown> }) {
  const entries = Object.entries(values)
  if (entries.length === 0) return <span className="text-slate-400">none</span>
  return (
    <ul className="text-xs">
      {entries.map(([key, value]) => (
        <li key={key}>
          <code>{key}</code> = {String(value)}
        </li>
      ))}
    </ul>
  )
}
