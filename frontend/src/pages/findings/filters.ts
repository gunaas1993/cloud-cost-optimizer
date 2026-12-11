/**
 * Findings page state lives in the URL, so a filtered view can be bookmarked or shared and the
 * Overview page can link straight to one finding (`/findings?id=42`).
 */
import type { FindingStatus } from '../../api/client'
import type { FindingFilters } from '../../api/queries'

/** Every finding status, in the order the filter bar lists them. */
export const STATUSES: FindingStatus[] = ['open', 'acknowledged', 'suppressed', 'resolved']
/** Without a status in the URL, show the findings that still count as waste. */
export const DEFAULT_STATUSES: FindingStatus[] = ['open', 'acknowledged']
/** Most expensive first. */
export const DEFAULT_SORT = '-monthly_cost'
/** Findings per page. */
export const PAGE_SIZE = 25

/** Reads the filters from the URL, ignoring unknown values and filling in the defaults. */
export function filtersFromParams(params: URLSearchParams): FindingFilters {
  const statuses = params.getAll('status').filter((s): s is FindingStatus => STATUSES.includes(s as FindingStatus))
  const provider = params.get('provider')
  return {
    provider: provider === 'aws' || provider === 'azure' ? provider : undefined,
    rule_id: params.get('rule_id') || undefined,
    region: params.get('region') || undefined,
    q: params.get('q') || undefined,
    min_cost: params.get('min_cost') || undefined,
    status: statuses.length > 0 ? statuses : DEFAULT_STATUSES,
    sort: params.get('sort') || DEFAULT_SORT,
    page: Math.max(1, Number(params.get('page')) || 1),
    page_size: PAGE_SIZE,
  }
}

/** Keys that do not filter the list, so changing them keeps the current page. */
const KEEPS_PAGE = new Set(['page', 'id'])

/** Returns new URL params with one key changed. A filter or sort change goes back to page 1. */
export function withFilter(params: URLSearchParams, key: string, value: string | string[] | undefined): URLSearchParams {
  const next = new URLSearchParams(params)
  next.delete(key)
  for (const item of Array.isArray(value) ? value : value ? [value] : []) {
    next.append(key, item)
  }
  if (!KEEPS_PAGE.has(key)) next.delete('page')
  return next
}
