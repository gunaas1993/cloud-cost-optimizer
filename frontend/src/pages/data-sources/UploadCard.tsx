import { useRef, useState, type DragEvent } from 'react'
import { ApiError, type Ingestion } from '../../api/client'
import { useMeta, useUpload } from '../../api/queries'
import { StatusBadge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { errorMessage } from '../../lib/errors'
import { humanize } from '../../lib/format'

/** Drop zone and file picker for billing exports and inventories (R1.1, R2.1). */
export function UploadCard() {
  const meta = useMeta()
  const upload = useUpload()
  const input = useRef<HTMLInputElement>(null)
  const [sourceType, setSourceType] = useState('')
  const [dragging, setDragging] = useState(false)
  const [lastFile, setLastFile] = useState<File | null>(null)

  function send(file: File, force = false) {
    setLastFile(file)
    upload.mutate({ file, sourceType: sourceType || undefined, force })
  }

  function onDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    const file = event.dataTransfer.files[0]
    if (file) send(file)
  }

  const duplicate = upload.error instanceof ApiError && upload.error.code === 'duplicate_file'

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
      {upload.isError && (
        <div role="alert" className="mt-3 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          <p>{errorMessage(upload.error)}</p>
          {duplicate && lastFile && (
            <Button variant="secondary" className="mt-2" onClick={() => send(lastFile, true)}>
              Upload again and replace it
            </Button>
          )}
        </div>
      )}
      {upload.data && <UploadResult ingestion={upload.data} />}
    </Card>
  )
}

function UploadResult({ ingestion }: { ingestion: Ingestion }) {
  return (
    <div className="mt-3 rounded-md border border-slate-200 p-3 text-sm" aria-label="Upload result">
      <div className="flex items-center gap-2">
        <span className="font-medium">{ingestion.filename}</span>
        <StatusBadge status={ingestion.status} />
        <span className="text-slate-500">{humanize(ingestion.source_type)}</span>
      </div>
      <p className="mt-1">
        {ingestion.rows_ingested} of {ingestion.rows_total} rows ingested, {ingestion.rows_rejected} rejected.
      </p>
      {ingestion.errors_sample.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-xs text-slate-600">
          {ingestion.errors_sample.map((error) => (
            <li key={error.row}>
              Row {error.row}: {error.reason}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
