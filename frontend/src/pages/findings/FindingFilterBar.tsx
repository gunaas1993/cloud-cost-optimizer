import type { InputHTMLAttributes, KeyboardEvent } from 'react'
import type { FindingStatus } from '../../api/client'
import type { FindingFilters } from '../../api/queries'
import { useRules } from '../../api/queries'
import { STATUSES } from './filters'

interface FindingFilterBarProps {
  filters: FindingFilters
  onChange: (key: string, value: string | string[] | undefined) => void
}

const inputClass = 'rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm'
const labelClass = 'flex flex-col gap-1 text-xs text-slate-600'

/** Provider, rule, status, region, minimum cost, and free-text search. Every value lives in the URL. */
export function FindingFilterBar({ filters, onChange }: FindingFilterBarProps) {
  const rules = useRules()
  const statuses = filters.status ?? []

  function toggleStatus(status: FindingStatus) {
    const next = statuses.includes(status) ? statuses.filter((s) => s !== status) : [...statuses, status]
    onChange('status', next)
  }

  return (
    <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-3">
      <label className={labelClass}>
        Provider
        <select className={inputClass} value={filters.provider ?? ''} onChange={(e) => onChange('provider', e.target.value || undefined)}>
          <option value="">All</option>
          <option value="aws">AWS</option>
          <option value="azure">Azure</option>
        </select>
      </label>
      <label className={labelClass}>
        Rule
        <select className={inputClass} value={filters.rule_id ?? ''} onChange={(e) => onChange('rule_id', e.target.value || undefined)}>
          <option value="">All</option>
          {rules.data?.map((rule) => (
            <option key={rule.id} value={rule.id}>
              {rule.id}
            </option>
          ))}
        </select>
      </label>
      <label className={labelClass}>
        Region
        <CommitInput className={`${inputClass} w-32`} value={filters.region ?? ''} placeholder="any" onCommit={(v) => onChange('region', v)} />
      </label>
      <label className={labelClass}>
        Min. monthly cost (USD)
        <CommitInput
          className={`${inputClass} w-28`}
          type="number"
          min="0"
          step="0.01"
          value={String(filters.min_cost ?? '')}
          onCommit={(v) => onChange('min_cost', v)}
        />
      </label>
      <fieldset className={labelClass}>
        <legend className="mb-1">Status</legend>
        <div className="flex gap-3">
          {STATUSES.map((status) => {
            const checked = statuses.includes(status)
            return (
              <label key={status} className="flex items-center gap-1 text-sm text-slate-800">
                <input
                  type="checkbox"
                  checked={checked}
                  // At least one status stays checked: an empty list would mean the default statuses.
                  disabled={checked && statuses.length === 1}
                  onChange={() => toggleStatus(status)}
                />
                {status}
              </label>
            )
          })}
        </div>
      </fieldset>
      <label className={`${labelClass} ml-auto`}>
        Search
        <CommitInput
          className={`${inputClass} w-56`}
          type="search"
          value={filters.q ?? ''}
          placeholder="Resource ID or name"
          onCommit={(v) => onChange('q', v)}
        />
      </label>
    </div>
  )
}

interface CommitInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'defaultValue' | 'onChange'> {
  /** The value in the URL. The field resets to it whenever it changes, for example on Back. */
  value: string
  /** Receives the trimmed value, or undefined for an empty field. Called only when it changed. */
  onCommit: (value: string | undefined) => void
}

/** A text field that applies its value on Enter or when it loses focus, not on every keystroke. */
function CommitInput({ value, onCommit, ...props }: CommitInputProps) {
  function commit(raw: string) {
    const next = raw.trim() || undefined
    if (next !== (value || undefined)) onCommit(next)
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') commit(event.currentTarget.value)
  }

  return <input key={value} defaultValue={value} onBlur={(e) => commit(e.target.value)} onKeyDown={onKeyDown} {...props} />
}
