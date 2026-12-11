import { useRef, useState, type DragEvent } from 'react'
import type { Ingestion } from '../../api/client'
import { useMeta, useUpload } from '../../api/queries'
import { StatusBadge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { humanize } from '../../lib/format'
import { RowErrorList, UploadError } from './UploadError'

/** Drop zone and file picker for billing exports and inventories, with the result (R1.1, R2.1, R7.5). */
export function UploadCard() {
  const meta = useMeta()
  const upload = useUpload()
  const input = useRef<HTMLInputElement>(null)
  const [sourceType, setSourceType] = useState('')
  const [dragging, setDragging] = useState(false)

  function send(file: File, force = false) {
    upload.mutate({ file, sourceType: sourceType || undefined, force })
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    const file = event.dataTransfer.files[0]
    if (file) send(file)
  }

  const lastFile = upload.variables?.file

  return (
    <Card title="Upload a billing export or inventory">
      <div
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex flex-col items-center gap-3 rounded-md border-2 border-dashed p-8 text-center text-sm ${
          dragging ? 'border-slate-900 bg-slate-50' : 'border-slate-300'
        }`}
      >
        <p>Drop a file here: AWS CUR (legacy or 2.0), FOCUS, Azure cost export, or an inventory JSON.</p>
        <p className="text-xs text-slate-500">CSV, gzip, or JSON, up to {meta.data?.max_upload_mb ?? 50} MB.</p>
        <div className="flex items-center gap-3">
          <Button onClick={() => input.current?.click()} disabled={upload.isPending}>
            {upload.isPending ? 'Uploading...' : 'Choose file'}
          </Button>
          <label className="flex items-center gap-2 text-xs text-slate-600">
            Format
            <select className="rounded-md border border-slate-300 px-2 py-1 text-sm" value={sourceType} onChange={(e) => setSourceType(e.target.value)}>
              <option value="">Detect automatically</option>
              {meta.data?.source_types.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
          </label>
        </div>
        <input
          ref={input}
          type="file"
          aria-label="Billing or inventory file"
          className="hidden"
          accept=".csv,.gz,.json"
          onChange={(event) => {
            const file = event.target.files?.[0]
            if (file) send(file)
            event.target.value = ''
          }}
        />
      </div>
      {upload.isError && <UploadError error={upload.error} onReplace={lastFile ? () => send(lastFile, true) : undefined} />}
      <div aria-live="polite">{upload.data && <UploadResult ingestion={upload.data} />}</div>
    </Card>
  )
}

/** Rows ingested and rejected, with sample errors for the rejected rows. */
function UploadResult({ ingestion }: { ingestion: Ingestion }) {
  return (
    <div className="mt-3 rounded-md border border-slate-200 p-3 text-sm">
      <div className="flex items-center gap-2">
        <span className="font-medium">{ingestion.filename}</span>
        <StatusBadge status={ingestion.status} />
        <span className="text-slate-500">{humanize(ingestion.source_type)}</span>
      </div>
      <p className="mt-1">
        {ingestion.rows_ingested} of {ingestion.rows_total} rows ingested, {ingestion.rows_rejected} rejected.
      </p>
      <div className="text-slate-600">
        <RowErrorList errors={ingestion.errors_sample} />
      </div>
    </div>
  )
}
