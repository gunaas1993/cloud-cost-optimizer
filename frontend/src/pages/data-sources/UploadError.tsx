import { ApiError, type RowError } from '../../api/client'
import { Button } from '../../components/Button'
import { errorMessage } from '../../lib/errors'

/** How many column names to show when the format is not recognized. */
const MAX_HEADERS = 20

/** Up to the first rejected rows, as the API samples them. */
export function RowErrorList({ errors }: { errors: RowError[] }) {
  if (errors.length === 0) return null
  return (
    <ul className="mt-2 list-disc pl-5 text-xs">
      {errors.map((error) => (
        <li key={error.row}>
          Row {error.row}: {error.reason}
        </li>
      ))}
    </ul>
  )
}

interface UploadErrorProps {
  error: unknown
  /** Sends the same file again with `force=true`, shown for a duplicate upload. */
  onReplace?: () => void
}

/**
 * Why an upload failed, with the details the API sends (design section 10): the columns it found
 * for an unknown format, the problems in an inventory, or sample rows when no row was valid.
 */
export function UploadError({ error, onReplace }: UploadErrorProps) {
  const code = error instanceof ApiError ? error.code : null
  const headers = detail<string>(error, 'headers_found')
  return (
    <div role="alert" className="mt-3 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">
      <p>{errorMessage(error)}</p>
      {headers.length > 0 && (
        <p className="mt-2 text-xs">
          Columns found: {headers.slice(0, MAX_HEADERS).join(', ')}
          {headers.length > MAX_HEADERS && `, and ${headers.length - MAX_HEADERS} more`}. Choose the format by hand if
          the file is one of the supported exports.
        </p>
      )}
      <List items={detail<string>(error, 'problems')} />
      <RowErrorList errors={detail<RowError>(error, 'errors_sample')} />
      {code === 'duplicate_file' && onReplace && (
        <div className="mt-2">
          <p className="text-xs">Replacing it deletes the earlier upload and its rows, then loads this file.</p>
          <Button variant="secondary" className="mt-2" onClick={onReplace}>
            Upload again and replace it
          </Button>
        </div>
      )}
    </div>
  )
}

/** A bulleted list of messages, or nothing when there are none. */
function List({ items }: { items: string[] }) {
  if (items.length === 0) return null
  return (
    <ul className="mt-2 list-disc pl-5 text-xs">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  )
}

/** A list from the error's `details`, or an empty list when the error has none. */
function detail<T>(error: unknown, field: string): T[] {
  if (!(error instanceof ApiError) || typeof error.details !== 'object' || error.details === null) return []
  const value = (error.details as Record<string, unknown>)[field]
  return Array.isArray(value) ? (value as T[]) : []
}
