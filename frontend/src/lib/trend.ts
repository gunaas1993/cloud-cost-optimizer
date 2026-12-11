/** Shapes API data into chart series. Charts show at most a fixed number of series (`maxSeries`). */
import type { BreakdownItem, CostTrend } from '../api/client'

/** The series that collects everything past the largest `maxSeries - 1`. */
export const OTHER = 'Other'

/** One date of the spend trend, with one cost column per service. */
export type TrendRow = { date: string; [service: string]: number | string }

/**
 * Turns the API's flat list of (date, service, cost) points into one row per date. When there are
 * more services than `maxSeries`, the largest keep their own line and the rest add up to "Other".
 */
export function pivotTrend(trend: CostTrend, maxSeries: number): { rows: TrendRow[]; keys: string[] } {
  const totals = new Map<string, number>()
  for (const point of trend.points) totals.set(point.key, (totals.get(point.key) ?? 0) + Number(point.cost))
  const kept = largest(totals, maxSeries)
  const byDate = new Map<string, TrendRow>()
  for (const point of trend.points) {
    const key = kept.has(point.key) ? point.key : OTHER
    const row = byDate.get(point.date) ?? { date: point.date }
    row[key] = Number(row[key] ?? 0) + Number(point.cost)
    byDate.set(point.date, row)
  }
  const rows = [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date))
  const keys = [...kept].sort()
  return { rows, keys: kept.size < totals.size ? [...keys, OTHER] : keys }
}

/** Breakdown slices for a chart: the largest `maxSeries - 1` items and one "Other" slice if needed. */
export function foldBreakdown(items: BreakdownItem[], maxSeries: number): { name: string; value: number }[] {
  const totals = new Map(items.map((item) => [item.key, Number(item.monthly_cost)]))
  const kept = largest(totals, maxSeries)
  const slices = items.filter((item) => kept.has(item.key)).map((item) => ({ name: item.key, value: Number(item.monthly_cost) }))
  const rest = items.filter((item) => !kept.has(item.key)).reduce((sum, item) => sum + Number(item.monthly_cost), 0)
  return kept.size < items.length ? [...slices, { name: OTHER, value: rest }] : slices
}

/** All keys when they fit in `maxSeries`, otherwise the `maxSeries - 1` with the largest totals. */
function largest(totals: Map<string, number>, maxSeries: number): Set<string> {
  if (totals.size <= maxSeries) return new Set(totals.keys())
  const ranked = [...totals].sort(([a, x], [b, y]) => y - x || a.localeCompare(b))
  return new Set(ranked.slice(0, maxSeries - 1).map(([key]) => key))
}
