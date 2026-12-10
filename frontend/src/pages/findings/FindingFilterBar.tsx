import { useState, type FormEvent } from 'react'
import type { FindingStatus } from '../../api/client'
import type { FindingFilters } from '../../api/queries'
import { useRules } from '../../api/queries'
import { STATUSES } from './filters'

interface FindingFilterBarProps {
  filters: FindingFilters
  onChange: (key: string, value: string | string[] | undefined) => void
}

const inputClass = 'rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm'

/** Provider, rule, status, region, minimum cost, and free-text search. */
export function FindingFilterBar({ filters, onChange }: FindingFilterBarProps) {
  const rules = useRules()
  const [search, setSearch] = useState(filters.q ?? '')

  function submitSearch(event: FormEvent) {
    event.preventDefault()
    onChange('q', search.trim() || undefined)
  }

  function toggleStatus(status: FindingStatus) {
    const current = filters.status ?? []
    const next = current.includes(status) ? current.filter((s) => s !== status) : [...current, status]
    onChange('status', next.length > 0 ? next : undefined)
  }

  return (
    <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-3">
      <label className="flex flex-col gap-1 text-xs text-slate-600">
        Provider
        <select className={inputClass} value={filters.provider ?? ''} onChange={(e) => onChange('provider', e.target.value || undefined)}>
          <option value="">All</option>
          <option value="aws">AWS</option>
          <option value="azure">Azure</option>
        </select>
      </label>
      <label className="flex flex-col gap-1 text-xs text-slate-600">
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
      <label className="flex flex-col gap-1 text-xs text-slate-600">
        Region
        <input
          className={`${inputClass} w-32`}
          defaultValue={filters.region ?? ''}
          placeholder="any"
          onBlur={(e) => onChange('region', e.target.value.trim() || undefined)}
        />
      </label>
      <label className="flex flex-col gap-1 text-xs text-slate-600">
        Min. monthly cost (USD)
        <input
          className={`${inputClass} w-28`}
          type="number"
          min="0"
          step="0.01"
          defaultValue={filters.min_cost ?? ''}
          onBlur={(e) => onChange('min_cost', e.target.value || undefined)}
        />
      </label>
      <fieldset className="flex flex-col gap-1 text-xs text-slate-600">
        <legend className="mb-1">Status</legend>
        <div className="flex gap-3">
          {STATUSES.map((status) => (
            <label key={status} className="flex items-center gap-1 text-sm text-slate-800">
              <input type="checkbox" checked={filters.status?.includes(status) ?? false} onChange={() => toggleStatus(status)} />
              {status}
            </label>
          ))}
        </div>
      </fieldset>
      <form onSubmit={submitSearch} className="ml-auto flex items-end gap-2">
        <label className="flex flex-col gap-1 text-xs text-slate-600">
          Search
          <input
            className={`${inputClass} w-56`}
            type="search"
            value={search}
            placeholder="Resource ID or name"
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
      </form>
    </div>
  )
}
