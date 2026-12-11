import type { Summary } from '../api/client'

/** True before the first upload, scan, or demo load: no analysis has run and no finding exists. */
export function hasNoData(summary: Summary): boolean {
  return summary.last_analysis === null && summary.open_findings === 0 && summary.resolved_findings === 0
}
