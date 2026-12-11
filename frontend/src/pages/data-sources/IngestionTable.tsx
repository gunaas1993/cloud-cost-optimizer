import { useState } from 'react'
import type { Ingestion } from '../../api/client'
import { useDeleteIngestion, useIngestions } from '../../api/queries'
import { StatusBadge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { DataTable, type Column } from '../../components/DataTable'
import { Pagination } from '../../components/Pagination'
import { ErrorState, Loading } from '../../components/States'
import { formatDateTime } from '../../lib/format'

/** Every upload, newest first, with a delete action after which the API runs the analysis again (R1.12). */
export function IngestionTable() {
  const [page, setPage] = useState(1)
  const ingestions = useIngestions(page)
  const remove = useDeleteIngestion()

  function confirmDelete(ingestion: Ingestion) {
    if (window.confirm(`Delete ${ingestion.filename} and its rows? Analysis runs again afterwards.`)) {
      remove.mutate(ingestion.id)
    }
  }

  const columns: Column<Ingestion>[] = [
    { header: 'File', render: (i) => <span className="font-medium">{i.filename}</span>, wrap: true },
    { header: 'Format', render: (i) => i.source_type },
    { header: 'Provider', render: (i) => i.provider ?? '-' },
    { header: 'Status', render: (i) => <StatusBadge status={i.status} /> },
    { header: 'Rows', render: (i) => `${i.rows_ingested} / ${i.rows_total}`, align: 'right' },
    { header: 'Rejected', render: (i) => i.rows_rejected, align: 'right' },
    {
      header: 'Period',
      render: (i) =>
        i.period_start ? (
          <>
            <span className="whitespace-nowrap">{i.period_start.slice(0, 10)}</span> to{' '}
            <span className="whitespace-nowrap">{i.period_end?.slice(0, 10)}</span>
          </>
        ) : (
          '-'
        ),
      wrap: true,
    },
    { header: 'Uploaded', render: (i) => formatDateTime(i.created_at) },
    {
      header: 'Actions',
      render: (i) => (
        <Button variant="danger" onClick={() => confirmDelete(i)} disabled={remove.isPending} aria-label={`Delete ${i.filename}`}>
          Delete
        </Button>
      ),
    },
  ]

  return (
    <Card title="Uploaded files">
      {remove.isError && <ErrorState error={remove.error} />}
      {ingestions.isPending && <Loading />}
      {ingestions.isError && <ErrorState error={ingestions.error} />}
      {ingestions.data && (
        <>
          <DataTable
            caption="Uploaded files"
            columns={columns}
            rows={ingestions.data.items}
            rowKey={(i) => i.id}
            emptyMessage="No files uploaded yet."
          />
          <Pagination page={page} pageSize={ingestions.data.page_size} total={ingestions.data.total} onPageChange={setPage} />
        </>
      )}
    </Card>
  )
}
