import { useState, type FormEvent } from 'react'
import type { Finding } from '../../api/client'
import { useUpdateFindingStatus } from '../../api/queries'
import { Button } from '../../components/Button'
import { errorMessage } from '../../lib/errors'

type Target = 'open' | 'acknowledged' | 'suppressed'

/** The moves the API allows from each status (design section 8.2). */
const ALLOWED: Record<string, Target[]> = {
  open: ['acknowledged', 'suppressed'],
  acknowledged: ['open', 'suppressed'],
  suppressed: ['open'],
  resolved: [],
}

const LABELS: Record<Target, string> = { acknowledged: 'Acknowledge', suppressed: 'Suppress', open: 'Reopen' }

/** Acknowledge, Suppress (asks for a reason), and Reopen. */
export function StatusActions({ finding }: { finding: Finding }) {
  const update = useUpdateFindingStatus()
  const [askingReason, setAskingReason] = useState(false)
  const [reason, setReason] = useState('')
  const targets = ALLOWED[finding.status] ?? []

  if (targets.length === 0) {
    return <p className="text-sm text-slate-600">Resolved findings cannot change status.</p>
  }

  function choose(target: Target) {
    if (target === 'suppressed') setAskingReason(true)
    else update.mutate({ id: finding.id, status: target })
  }

  function submitSuppress(event: FormEvent) {
    event.preventDefault()
    update.mutate(
      { id: finding.id, status: 'suppressed', reason: reason.trim() },
      { onSuccess: () => setAskingReason(false) },
    )
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        {targets.map((target) => (
          <Button
            key={target}
            variant={target === 'suppressed' ? 'secondary' : 'primary'}
            disabled={update.isPending}
            onClick={() => choose(target)}
          >
            {LABELS[target]}
          </Button>
        ))}
      </div>
      {askingReason && (
        <form onSubmit={submitSuppress} className="space-y-2">
          <label className="block text-sm">
            Why should CCO ignore this finding?
            <textarea
              required
              maxLength={1000}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="mt-1 block w-full rounded-md border border-slate-300 p-2 text-sm"
            />
          </label>
          <div className="flex gap-2">
            <Button type="submit" disabled={!reason.trim() || update.isPending}>
              Suppress finding
            </Button>
            <Button variant="secondary" onClick={() => setAskingReason(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {update.isError && (
        <p role="alert" className="text-sm text-red-700">
          {errorMessage(update.error)}
        </p>
      )}
    </div>
  )
}
