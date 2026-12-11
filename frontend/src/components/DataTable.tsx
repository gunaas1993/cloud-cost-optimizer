import type { Key, ReactNode } from 'react'
import { Link, type To } from 'react-router'
import { nextSort } from '../lib/sort'

/** One table column: its header, how to render a cell, and optional sorting and layout. */
export interface Column<T> {
  header: string
  render: (row: T) => ReactNode
  /** The API's sort key for this column. Columns without one are not sortable. */
  sortKey?: string
  align?: 'left' | 'right'
  /** Let long text wrap. Cells stay on one line by default. */
  wrap?: boolean
}

/** Checkbox selection of rows by key. */
interface Selection<K> {
  selected: ReadonlySet<K>
  onChange: (next: Set<K>) => void
}

interface DataTableProps<T, K extends Key> {
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => K
  /** Names a row for screen readers, as in "Select vol-0a1b". Defaults to the row key. */
  rowLabel?: (row: T) => string
  caption: string
  /** Current sort, as the API takes it: "monthly_cost" or "-monthly_cost". */
  sort?: string
  onSortChange?: (sort: string) => void
  /** Where a row leads. The first cell becomes a link there, so keyboards and screen readers reach it. */
  rowHref?: (row: T) => To
  selection?: Selection<K>
  emptyMessage?: string
}

/** A table with optional server-side sorting, row selection, and a link on each row. */
export function DataTable<T, K extends Key = number>({
  columns,
  rows,
  rowKey,
  rowLabel = (row) => String(rowKey(row)),
  caption,
  sort,
  onSortChange,
  rowHref,
  selection,
  emptyMessage = 'Nothing to show.',
}: DataTableProps<T, K>) {
  const allSelected = selection !== undefined && rows.length > 0 && rows.every((r) => selection.selected.has(rowKey(r)))

  function toggleAll() {
    if (!selection) return
    const next = new Set(selection.selected)
    for (const row of rows) {
      if (allSelected) next.delete(rowKey(row))
      else next.add(rowKey(row))
    }
    selection.onChange(next)
  }

  function toggle(key: K) {
    if (!selection) return
    const next = new Set(selection.selected)
    if (next.has(key)) next.delete(key)
    else next.add(key)
    selection.onChange(next)
  }

  function cell(row: T, column: Column<T>, index: number): ReactNode {
    const content = column.render(row)
    if (index > 0 || !rowHref) return content
    return (
      <Link to={rowHref(row)} className="block rounded hover:underline focus-visible:outline-2">
        {content}
      </Link>
    )
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500">
          <tr>
            {selection && (
              <th scope="col" className="w-10 px-3 py-2">
                <input type="checkbox" aria-label="Select all rows on this page" checked={allSelected} onChange={toggleAll} />
              </th>
            )}
            {columns.map((column) => (
              <th
                key={column.header}
                scope="col"
                aria-sort={ariaSort(column.sortKey, sort)}
                className={`px-3 py-2 font-medium ${column.align === 'right' ? 'text-right' : ''}`}
              >
                {column.sortKey && onSortChange ? (
                  <button
                    type="button"
                    className="uppercase hover:text-slate-900"
                    onClick={() => onSortChange(nextSort(column.sortKey!, sort))}
                  >
                    {column.header}
                    <span aria-hidden="true">{sortArrow(column.sortKey, sort)}</span>
                  </button>
                ) : (
                  column.header
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={columns.length + (selection ? 1 : 0)} className="px-3 py-6 text-center text-slate-500">
                {emptyMessage}
              </td>
            </tr>
          )}
          {rows.map((row) => {
            const key = rowKey(row)
            return (
              <tr key={key} className={`border-b border-slate-100 last:border-0 ${rowHref ? 'hover:bg-slate-50' : ''}`}>
                {selection && (
                  <td className="px-3 py-2">
                    <input
                      type="checkbox"
                      aria-label={`Select ${rowLabel(row)}`}
                      checked={selection.selected.has(key)}
                      onChange={() => toggle(key)}
                    />
                  </td>
                )}
                {columns.map((column, index) => (
                  <td
                    key={column.header}
                    className={`px-3 py-2 ${column.wrap ? '' : 'whitespace-nowrap'} ${column.align === 'right' ? 'text-right tabular-nums' : ''}`}
                  >
                    {cell(row, column, index)}
                  </td>
                ))}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function sortArrow(key: string, current?: string): string {
  if (current === key) return ' ▲'
  if (current === `-${key}`) return ' ▼'
  return ''
}

function ariaSort(key: string | undefined, current?: string): 'ascending' | 'descending' | undefined {
  if (!key) return undefined
  if (current === key) return 'ascending'
  if (current === `-${key}`) return 'descending'
  return undefined
}
