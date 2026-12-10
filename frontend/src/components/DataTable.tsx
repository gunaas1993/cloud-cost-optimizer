import type { ReactNode } from 'react'
import { nextSort } from '../lib/sort'

export interface Column<T> {
  header: string
  render: (row: T) => ReactNode
  /** The API's sort key for this column. Columns without one are not sortable. */
  sortKey?: string
  align?: 'left' | 'right'
  /** Let long text wrap. Cells stay on one line by default. */
  wrap?: boolean
}

interface Selection {
  selected: ReadonlySet<number>
  onChange: (next: Set<number>) => void
}

interface DataTableProps<T> {
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => number
  caption: string
  /** Current sort, as the API takes it: "monthly_cost" or "-monthly_cost". */
  sort?: string
  onSortChange?: (sort: string) => void
  onRowClick?: (row: T) => void
  selection?: Selection
  emptyMessage?: string
}

/** A table with optional server-side sorting, row selection, and clickable rows. */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  caption,
  sort,
  onSortChange,
  onRowClick,
  selection,
  emptyMessage = 'Nothing to show.',
}: DataTableProps<T>) {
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

  function toggle(id: number) {
    if (!selection) return
    const next = new Set(selection.selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    selection.onChange(next)
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500">
          <tr>
            {selection && (
              <th scope="col" className="w-10 px-3 py-2">
                <input type="checkbox" aria-label="Select all rows" checked={allSelected} onChange={toggleAll} />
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
                    {sortArrow(column.sortKey, sort)}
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
            const id = rowKey(row)
            return (
              <tr
                key={id}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={`border-b border-slate-100 last:border-0 ${onRowClick ? 'cursor-pointer hover:bg-slate-50' : ''}`}
              >
                {selection && (
                  <td className="px-3 py-2" onClick={(event) => event.stopPropagation()}>
                    <input
                      type="checkbox"
                      aria-label={`Select row ${id}`}
                      checked={selection.selected.has(id)}
                      onChange={() => toggle(id)}
                    />
                  </td>
                )}
                {columns.map((column) => (
                  <td
                    key={column.header}
                    className={`px-3 py-2 ${column.wrap ? '' : 'whitespace-nowrap'} ${column.align === 'right' ? 'text-right tabular-nums' : ''}`}
                  >
                    {column.render(row)}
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
