import type { CostTrend } from '../api/client'

export type TrendRow = { date: string; [service: string]: number | string }

/** Turns the API's flat list of (date, service, cost) points into one row per date. */
export function pivotTrend(trend: CostTrend): { rows: TrendRow[]; keys: string[] } {
  const byDate = new Map<string, TrendRow>()
  const keys = new Set<string>()
  for (const point of trend.points) {
    keys.add(point.key)
    const row = byDate.get(point.date) ?? { date: point.date }
    row[point.key] = Number(point.cost)
    byDate.set(point.date, row)
  }
  const rows = [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date))
  return { rows, keys: [...keys].sort() }
}
