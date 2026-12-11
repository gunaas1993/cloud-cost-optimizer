import type { ReactNode } from 'react'

/** The color families a badge can use. */
type Tone = 'gray' | 'green' | 'amber' | 'red' | 'blue'

const TONES: Record<Tone, string> = {
  gray: 'bg-slate-100 text-slate-700',
  green: 'bg-emerald-100 text-emerald-800',
  amber: 'bg-amber-100 text-amber-800',
  red: 'bg-red-100 text-red-800',
  blue: 'bg-sky-100 text-sky-800',
}

/** A small colored label. */
export function Badge({ tone = 'gray', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}>
      {children}
    </span>
  )
}

const STATUS_TONES: Record<string, Tone> = {
  open: 'red',
  acknowledged: 'amber',
  suppressed: 'gray',
  resolved: 'green',
  completed: 'green',
  completed_with_errors: 'amber',
  pending: 'blue',
  queued: 'blue',
  succeeded: 'green',
  running: 'blue',
  failed: 'red',
}

/** A finding, ingestion, scan, or run status. */
export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONES[status] ?? 'gray'}>{status}</Badge>
}

const LEVEL_TONES: Record<string, Tone> = { low: 'gray', medium: 'amber', high: 'red' }

/** A severity or risk level: low is gray, medium amber, high red. */
export function LevelBadge({ level, label }: { level: string; label?: string }) {
  return (
    <Badge tone={LEVEL_TONES[level] ?? 'gray'}>
      {label ? `${label}: ${level}` : level}
    </Badge>
  )
}
