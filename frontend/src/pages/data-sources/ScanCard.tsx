import { useState } from 'react'
import { Link } from 'react-router'
import type { Scan } from '../../api/client'
import { isScanActive, useLatestScan, useMeta, useScan, useStartScan } from '../../api/queries'
import { StatusBadge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { InlineError } from '../../components/States'
import { formatDateTime } from '../../lib/format'

/**
 * Starts a read-only AWS scan, which runs with the server's credentials, and follows it to the end
 * (journey J3, design section 2.4). The Regions on offer come from CCO_SCAN_REGIONS.
 *
 * The button waits only for a scan started from this page. A scan started elsewhere still shows
 * its status, and a new scan queues behind it on the server.
 */
export function ScanCard() {
  const meta = useMeta()
  const latest = useLatestScan()
  const start = useStartScan()
  const [picked, setPicked] = useState<string[] | null>(null)
  const { scan, stalled } = useScan(start.data?.id ?? latest.data?.id ?? null)

  const offered = meta.data?.scan_regions ?? []
  const regions = picked ?? offered
  const busy = start.isPending || (start.data !== undefined && isScanActive(scan) && !stalled)

  function toggle(region: string) {
    setPicked(regions.includes(region) ? regions.filter((r) => r !== region) : [...regions, region])
  }

  return (
    <Card title="Scan AWS">
      <p className="text-sm text-slate-600">
        Reads volumes, IP addresses, instances and their CPU, snapshots, images, load balancers, and NAT gateways with
        read-only calls, then finds waste again.
      </p>
      <fieldset className="mt-3 flex flex-wrap items-center gap-4">
        <legend className="sr-only">Regions to scan</legend>
        {offered.map((region) => (
          <label key={region} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={regions.includes(region)} onChange={() => toggle(region)} disabled={busy} />
            {region}
          </label>
        ))}
        <Button onClick={() => start.mutate(regions)} disabled={busy || regions.length === 0}>
          {busy ? 'Scanning...' : 'Start scan'}
        </Button>
      </fieldset>
      {start.isError && (
        <p className="mt-3">
          <InlineError error={start.error} />
        </p>
      )}
      <div aria-live="polite">{scan && <ScanStatus scan={scan} stalled={stalled} />}</div>
    </Card>
  )
}

/** The scan's status, Regions, and outcome: resources found, or why it failed. */
function ScanStatus({ scan, stalled }: { scan: Scan; stalled: boolean }) {
  return (
    <div className="mt-3 rounded-md border border-slate-200 p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">Scan {scan.id}</span>
        <StatusBadge status={scan.status} />
        <span className="text-slate-500">{scan.regions.join(', ')}</span>
        {scan.finished_at && <span className="text-slate-500">finished {formatDateTime(scan.finished_at)}</span>}
      </div>
      {stalled && <p className="mt-1 text-amber-800">Still not finished after 15 minutes. Reload the page to check again.</p>}
      {scan.status === 'succeeded' && (
        <p className="mt-1">
          Found {scan.resources_found} resources.{' '}
          <Link to="/findings" className="font-medium underline">
            View findings
          </Link>
        </p>
      )}
      {scan.status === 'failed' && (
        <p role="alert" className="mt-1 text-red-700">
          {scan.error}
        </p>
      )}
    </div>
  )
}
