import { useState } from 'react'
import { useSearchParams } from 'react-router'
import type { Finding } from '../api/client'
import { useDownloadPlan, useFindings } from '../api/queries'
import { LevelBadge, StatusBadge } from '../components/Badge'
import { Button } from '../components/Button'
import { DataTable, type Column } from '../components/DataTable'
import { Pagination } from '../components/Pagination'
import { ResourceCell } from '../components/ResourceCell'
import { ErrorState, Loading } from '../components/States'
import { errorMessage } from '../lib/errors'
import { formatMoney, saveBlob } from '../lib/format'
import { FindingDrawer } from './findings/FindingDrawer'
import { FindingFilterBar } from './findings/FindingFilterBar'
import { filtersFromParams, withFilter } from './findings/filters'

const COLUMNS: Column<Finding>[] = [
  { header: 'Resource', render: (f) => <ResourceCell finding={f} />, sortKey: 'resource_id' },
  { header: 'Rule', render: (f) => f.rule_title, sortKey: 'rule_id' },
  { header: 'Provider', render: (f) => f.provider, sortKey: 'provider' },
  { header: 'Region', render: (f) => f.region ?? '-', sortKey: 'region' },
  { header: 'Status', render: (f) => <StatusBadge status={f.status} />, sortKey: 'status' },
  { header: 'Severity', render: (f) => <LevelBadge level={f.severity} /> },
  { header: 'Monthly cost', render: (f) => formatMoney(f.monthly_cost), sortKey: 'monthly_cost', align: 'right' },
]

/** Filterable, sortable findings with a detail drawer and script download (design section 11.2). */
export function FindingsPage() {
  const [params, setParams] = useSearchParams()
  const filters = filtersFromParams(params)
  const findings = useFindings(filters)
  const download = useDownloadPlan()
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const openId = Number(params.get('id')) || null

  const change = (key: string, value: string | string[] | undefined) => setParams(withFilter(params, key, value))

  function downloadScript() {
    download.mutate([...selected], { onSuccess: (blob) => saveBlob(blob, 'remediation-plan.sh') })
  }

  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Findings</h1>
        <div className="flex items-center gap-3">
          {download.isError && (
            <span role="alert" className="text-sm text-red-700">
              {errorMessage(download.error)}
            </span>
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
            sort={filters.sort}
            onSortChange={(sort) => change('sort', sort)}
            onRowClick={(f) => change('id', String(f.id))}
            selection={{ selected, onChange: setSelected }}
            emptyMessage="No findings match these filters."
          />
          <Pagination
            page={findings.data.page}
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
