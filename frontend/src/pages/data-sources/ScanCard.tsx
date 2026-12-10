import { useState } from 'react'
import { Link } from 'react-router'
import type { Scan } from '../../api/client'
import { isScanActive, useLatestScan, useMeta, useScan, useStartScan } from '../../api/queries'
import { StatusBadge } from '../../components/Badge'
import { Button } from '../../components/Button'
import { Card } from '../../components/Card'
import { errorMessage } from '../../lib/errors'
import { formatDateTime } from '../../lib/format'

/**
 * Starts a read-only scan of the server's AWS credentials and follows it to the end
 * (journey J3, design section 2.4). The Regions on offer come from CCO_SCAN_REGIONS.
 */
export function ScanCard() {
  const meta = useMeta()
  const latest = useLatestScan()
  const start = useStartScan()
  const [picked, setPicked] = useState<string[] | null>(null)
  const scanId = start.data?.id ?? latest.data?.id ?? null
  const scan = useScan(scanId)

  const offered = meta.data?.scan_regions ?? []
  const regions = picked ?? offered
  const running = start.isPending || isScanActive(scan.data)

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
            <input type="checkbox" checked={regions.includes(region)} onChange={() => toggle(region)} disabled={running} />
            {region}
          </label>
        ))}
        <Button onClick={() => start.mutate(regions)} disabled={running || regions.length === 0}>
          {running ? 'Scanning...' : 'Start scan'}
        </Button>
      </fieldset>
      {start.isError && (
        <p role="alert" className="mt-3 text-sm text-red-700">
          {errorMessage(start.error)}
        </p>
      )}
      {scan.data && <ScanStatus scan={scan.data} />}
    </Card>
  )
}

function ScanStatus({ scan }: { scan: Scan }) {
  return (
    <div className="mt-3 rounded-md border border-slate-200 p-3 text-sm" aria-label="Scan status">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">Scan {scan.id}</span>
        <StatusBadge status={scan.status} />
        <span className="text-slate-500">{scan.regions.join(', ')}</span>
        {scan.finished_at && <span className="text-slate-500">finished {formatDateTime(scan.finished_at)}</span>}
      </div>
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
