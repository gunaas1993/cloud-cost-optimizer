import { Button } from './Button'

interface PaginationProps {
  page: number
  pageSize: number
  total: number
  onPageChange: (page: number) => void
}

/** "26-50 of 112" with Previous and Next. A page past the end, from an old link, offers the last page. */
export function Pagination({ page, pageSize, total, onPageChange }: PaginationProps) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const first = (page - 1) * pageSize + 1
  const last = Math.min(page * pageSize, total)
  const pastTheEnd = total > 0 && page > pages
  return (
    <nav aria-label="Pagination" className="mt-3 flex items-center justify-between text-sm text-slate-600">
      <span>
        {total === 0 && '0 results'}
        {total > 0 && !pastTheEnd && `${first}-${last} of ${total}`}
        {pastTheEnd && `Page ${page} is past the last page (${pages}).`}
      </span>
      <div className="flex gap-2">
        {pastTheEnd ? (
          <Button variant="secondary" onClick={() => onPageChange(pages)}>
            Go to last page
          </Button>
        ) : (
          <>
            <Button variant="secondary" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
              Previous
            </Button>
            <Button variant="secondary" disabled={page >= pages} onClick={() => onPageChange(page + 1)}>
              Next
            </Button>
          </>
        )}
      </div>
    </nav>
  )
}
