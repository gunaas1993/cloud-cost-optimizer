import type { Remediation, RemediationStep } from '../../api/client'
import { useRemediation } from '../../api/queries'
import { Badge, LevelBadge } from '../../components/Badge'
import { CodeBlock } from '../../components/CodeBlock'
import { ErrorState, Loading } from '../../components/States'
import { Tabs } from '../../components/Tabs'
import { humanize } from '../../lib/format'

/** Generated remediation steps in three formats: CLI, dry run, and SDK (design section 9.1). */
export function RemediationPanel({ findingId }: { findingId: number }) {
  const remediation = useRemediation(findingId)
  if (remediation.isPending) return <Loading label="Loading remediation" />
  if (remediation.isError) return <ErrorState error={remediation.error} />
  return <RemediationDetails remediation={remediation.data} />
}

/** Risk, the steps in each format, rollback, and notes; or why no commands were generated. */
function RemediationDetails({ remediation }: { remediation: Remediation }) {
  if (remediation.blocked) {
    return (
      <div role="alert" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
        <p className="font-medium">No commands generated</p>
        <p className="mt-1">{remediation.blocked_reason}</p>
      </div>
    )
  }
  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <LevelBadge level={remediation.risk} label="Risk" />
        <Badge tone={remediation.reversible ? 'green' : 'amber'}>
          {remediation.reversible ? 'Reversible' : 'Not reversible'}
        </Badge>
      </div>
      <Tabs
        label="Remediation format"
        tabs={[
          { id: 'cli', label: 'CLI', content: <StepList steps={remediation.steps} pick={(s) => s.cli} /> },
          { id: 'dry-run', label: 'Dry run', content: <StepList steps={remediation.steps} pick={(s) => s.cli_dry_run} /> },
          { id: 'sdk', label: 'SDK', content: <StepList steps={remediation.steps} pick={(s) => s.sdk} /> },
        ]}
      />
      {remediation.rollback && (
        <div className="text-sm">
          <h4 className="font-medium">Rollback</h4>
          <p className="mt-1 text-slate-700">{remediation.rollback}</p>
        </div>
      )}
      {remediation.notes.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
          {remediation.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

interface StepListProps {
  steps: RemediationStep[]
  pick: (step: RemediationStep) => string | null | undefined
}

/** The numbered steps, each with the command in the chosen format. */
function StepList({ steps, pick }: StepListProps) {
  return (
    <ol className="space-y-3">
      {steps.map((step) => {
        const code = pick(step)
        return (
          <li key={step.order}>
            <p className="mb-1 text-sm">
              <span className="font-medium">
                {step.order}. {humanize(step.kind)}:
              </span>{' '}
              {step.description}
            </p>
            {step.expect !== undefined && step.expect !== null && (
              <p className="mb-1 text-xs text-slate-500">
                Must print: <code>{step.expect === '' ? '(nothing)' : step.expect}</code>
              </p>
            )}
            {code ? (
              <CodeBlock code={code} label={`step ${step.order}`} />
            ) : (
              <p className="text-xs text-slate-500">Not available in this format for this step.</p>
            )}
          </li>
        )
      })}
    </ol>
  )
}
