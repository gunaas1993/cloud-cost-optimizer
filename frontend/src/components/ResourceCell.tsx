import type { Finding } from '../api/client'

/** Resource name (or ID when it has no name) above its type. The full ID shows on hover. */
export function ResourceCell({ finding }: { finding: Finding }) {
  return (
    <div className="max-w-xs">
      <div className="truncate font-medium" title={finding.resource_id}>
        {finding.resource_name ?? finding.resource_id}
      </div>
      <div className="text-xs text-slate-500">{finding.resource_type}</div>
    </div>
  )
}
