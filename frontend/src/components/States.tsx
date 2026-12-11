/** Loading, empty, and error states, so every page shows the same three (R7.8). */
import type { ReactNode } from 'react'
import { errorMessage } from '../lib/errors'

/** A loading message that screen readers announce. */
export function Loading({ label = 'Loading' }: { label?: string }) {
  return <output className="block py-8 text-center text-sm text-slate-500">{label}...</output>
}

interface EmptyStateProps {
  title: string
  message: string
  action?: ReactNode
}

/** A dashed panel that explains why there is nothing to show and what to do next. */
export function EmptyState({ title, message, action }: EmptyStateProps) {
  return (
    <div className="rounded-lg border border-dashed border-slate-300 bg-white p-10 text-center">
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="mt-2 text-sm text-slate-600">{message}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

/** Shows the API's error message, which is written for people (design section 10). */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
      <p>{errorMessage(error)}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-2 font-medium underline">
          Try again
        </button>
      )}
    </div>
  )
}

/** A one-line error beside the control that caused it. */
export function InlineError({ error }: { error: unknown }) {
  return (
    <span role="alert" className="text-sm text-red-700">
      {errorMessage(error)}
    </span>
  )
}
