import { useLayoutEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import type { Finding } from '../api/client'
import { useDownloadPlan, useFindings, useSummary } from '../api/queries'
import { LevelBadge, StatusBadge } from '../components/Badge'
import { Button } from '../components/Button'
import { DataTable, type Column } from '../components/DataTable'
import { NoDataYet } from '../components/NoDataYet'
import { Pagination } from '../components/Pagination'
import { ResourceCell } from '../components/ResourceCell'
import { ErrorState, InlineError, Loading } from '../components/States'
import { saveBlob } from '../lib/download'
import { formatMoney } from '../lib/format'
import { hasNoData } from '../lib/summary'
import { FindingDrawer } from './findings/FindingDrawer'
import { FindingFilterBar } from './findings/FindingFilterBar'
import { filtersFromParams, withFilter } from './findings/filters'

const COLUMNS: Column<Finding>[] = [
  { header: 'Resource', render: (f) => <ResourceCell finding={f} />, sortKey: 'resource_id' },
  { header: 'Rule', render: (f) => f.rule_title, sortKey: 'rule_id' },
  { header: 'Provider', render: (f) => f.provider, sortKey: 'provider' },
  { header: 'Region', render: (f) => f.region ?? '-', sortKey: 'region' },
  { header: 'Status', render: (f) => <StatusBadge status={f.status} />, sortKey: 'status' },
  { header: 'Severity', render: (f) => <LevelBadge level={f.severity} />, sortKey: 'severity' },
  { header: 'Monthly cost', render: (f) => formatMoney(f.monthly_cost), sortKey: 'monthly_cost', align: 'right' },
]

const NO_SELECTION: ReadonlySet<number> = new Set()

/** Filterable, sortable findings with a detail drawer and script download (design section 11.2). */
export function FindingsPage() {
  const [params, setParams] = useSearchParams()
  const filters = filtersFromParams(params)
  const summary = useSummary()
  const findings = useFindings(filters)
  const download = useDownloadPlan()
  const openId = Number(params.get('id')) || null

  // A selection belongs to one set of filters and sort, so changing them clears it. Paging keeps it.
  const selectionScope = JSON.stringify({ ...filters, page: undefined })
  const [selection, setSelection] = useState({ scope: selectionScope, ids: new Set<number>() })
  const selected = selection.scope === selectionScope ? selection.ids : NO_SELECTION
  const select = (ids: Set<number>) => setSelection({ scope: selectionScope, ids })

  // Each change builds on the previous one, even before React renders again: a search box that commits
  // on blur and a select changed in the same render must both stick. setParams(fn) gets the rendered params.
  const latest = useRef(params)
  useLayoutEffect(() => {
    latest.current = params
  }, [params])
  const change = (key: string, value: string | string[] | undefined) => {
    latest.current = withFilter(latest.current, key, value)
    setParams(latest.current)
  }

  function downloadScript() {
    download.mutate([...selected], { onSuccess: (blob) => saveBlob(blob, 'remediation-plan.sh') })
  }

  if (summary.data && hasNoData(summary.data)) {
    return (
      <section className="space-y-4">
        <h1 className="text-2xl font-semibold">Findings</h1>
        <NoDataYet />
      </section>
    )
  }

  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Findings</h1>
        <div className="flex items-center gap-3">
          {download.isError && <InlineError error={download.error} />}
          {selected.size > 0 && (
            <Button variant="secondary" onClick={() => select(new Set())}>
              Clear selection
            </Button>
          )}
          <Button onClick={downloadScript} disabled={selected.size === 0 || download.isPending}>
            Download script{selected.size > 0 ? ` (${selected.size})` : ''}
          </Button>
        </div>
      </div>
      <FindingFilterBar filters={filters} onChange={change} />
      {findings.isPending && <Loading />}
      {findings.isError && <ErrorState error={findings.error} onRetry={() => findings.refetch()} />}
      {findings.data && (
        <>
          <DataTable
            caption="Findings"
            columns={COLUMNS}
            rows={findings.data.items}
            rowKey={(f) => f.id}
            rowLabel={(f) => f.resource_name ?? f.resource_id}
            sort={filters.sort}
            onSortChange={(sort) => change('sort', sort)}
            rowHref={(f) => ({ search: `?${withFilter(params, 'id', String(f.id))}` })}
            selection={{ selected, onChange: select }}
            emptyMessage="No findings match these filters."
          />
          <Pagination
            page={filters.page ?? 1}
            pageSize={findings.data.page_size}
            total={findings.data.total}
            onPageChange={(page) => change('page', String(page))}
          />
        </>
      )}
      {openId !== null && <FindingDrawer findingId={openId} onClose={() => change('id', undefined)} />}
    </section>
  )
}
