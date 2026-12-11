import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, unwrap } from '../api/client'
import { filtersFromParams, withFilter } from '../pages/findings/filters'
import { errorMessage } from './errors'
import { saveBlob } from './download'
import { formatDateTime, formatMoney, humanize } from './format'
import { nextSort } from './sort'
import { hasNoData } from './summary'
import { OTHER, foldBreakdown, pivotTrend } from './trend'
import { emptySummary, summary, trend } from '../test/fixtures'

describe('format', () => {
  it('formats money strings as dollars', () => {
    expect(formatMoney('1234.5')).toBe('$1,234.50')
    expect(formatMoney('0')).toBe('$0.00')
  })

  it('formats times in UTC', () => {
    expect(formatDateTime('2026-12-11T09:00:00Z')).toBe('11 Dec 2026, 09:00 UTC')
    expect(formatDateTime(null)).toBe('-')
  })

  it('humanizes identifiers', () => {
    expect(humanize('idle_compute')).toBe('Idle compute')
  })
})

describe('saveBlob', () => {
  afterEach(() => vi.useRealTimers())

  it('clicks a download link in the document, then revokes its URL later', () => {
    vi.useFakeTimers()
    const events: string[] = []
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: () => 'blob:plan' })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: (url: string) => events.push(`revoke ${url}`) })
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      events.push(`click ${this.download} ${this.isConnected ? 'attached' : 'detached'}`)
    })
    saveBlob(new Blob(['x']), 'remediation-plan.sh')
    expect(events).toEqual(['click remediation-plan.sh attached'])
    expect(document.querySelector('a[download]')).toBeNull()
    vi.runAllTimers()
    expect(events).toEqual(['click remediation-plan.sh attached', 'revoke blob:plan'])
  })
})

describe('pivotTrend', () => {
  it('makes one row per date with a column per service', () => {
    expect(pivotTrend(trend, 8)).toEqual({
      rows: [
        { date: '2026-11-01', AmazonEC2: 9, AWSELB: 0.54 },
        { date: '2026-11-02', AmazonEC2: 10 },
      ],
      keys: ['AWSELB', 'AmazonEC2'],
    })
  })

  it('folds the smallest services into Other when there are too many', () => {
    const points = ['A', 'B', 'C', 'D'].map((key, index) => ({ date: '2026-11-01', key, cost: String(index + 1) }))
    const { rows, keys } = pivotTrend({ group_by: 'service', points }, 3)
    expect(keys).toEqual(['C', 'D', OTHER])
    expect(rows).toEqual([{ date: '2026-11-01', C: 3, D: 4, [OTHER]: 3 }])
  })
})

describe('foldBreakdown', () => {
  const item = (key: string, cost: string) => ({ key, monthly_cost: cost, count: 1 })

  it('keeps every slice when they fit', () => {
    expect(foldBreakdown([item('aws', '2.50')], 8)).toEqual([{ name: 'aws', value: 2.5 }])
  })

  it('adds the smallest slices into Other', () => {
    const items = [item('a', '5'), item('b', '4'), item('c', '2'), item('d', '1')]
    expect(foldBreakdown(items, 3)).toEqual([
      { name: 'a', value: 5 },
      { name: 'b', value: 4 },
      { name: OTHER, value: 3 },
    ])
  })
})

describe('hasNoData', () => {
  it('is true only before any analysis or finding', () => {
    expect(hasNoData(emptySummary)).toBe(true)
    expect(hasNoData(summary)).toBe(false)
    expect(hasNoData({ ...emptySummary, resolved_findings: 1 })).toBe(false)
  })
})

describe('nextSort', () => {
  it('sorts descending first, then flips', () => {
    expect(nextSort('monthly_cost', undefined)).toBe('-monthly_cost')
    expect(nextSort('monthly_cost', '-monthly_cost')).toBe('monthly_cost')
    expect(nextSort('monthly_cost', 'monthly_cost')).toBe('-monthly_cost')
    expect(nextSort('region', '-monthly_cost')).toBe('-region')
  })
})

describe('finding filters in the URL', () => {
  it('uses defaults and ignores unknown values', () => {
    const filters = filtersFromParams(new URLSearchParams('provider=gcp&status=bogus&page=0'))
    expect(filters.provider).toBeUndefined()
    expect(filters.status).toEqual(['open', 'acknowledged'])
    expect(filters.page).toBe(1)
    expect(filters.sort).toBe('-monthly_cost')
  })

  it('resets the page on a filter change but not when opening a finding', () => {
    const params = new URLSearchParams('page=3')
    expect(withFilter(params, 'provider', 'aws').toString()).toBe('provider=aws')
    expect(withFilter(params, 'id', '42').toString()).toBe('page=3&id=42')
    expect(withFilter(params, 'status', ['open', 'resolved']).toString()).toBe('status=open&status=resolved')
  })
})

describe('unwrap', () => {
  it('turns an error envelope into an ApiError', () => {
    const response = new Response(null, { status: 409 })
    const error = { error: { code: 'duplicate_file', message: 'Already uploaded.', details: { ingestion_id: 7 } } }
    let thrown: unknown
    try {
      unwrap({ error, response })
    } catch (caught) {
      thrown = caught
    }
    expect(thrown).toBeInstanceOf(ApiError)
    expect(thrown).toMatchObject({ status: 409, code: 'duplicate_file', message: 'Already uploaded.', details: { ingestion_id: 7 } })
  })

  it('falls back to a generic message without an envelope', () => {
    expect(() => unwrap({ error: 'Bad Gateway', response: new Response(null, { status: 502 }) })).toThrow(
      'The request failed with status 502.',
    )
    expect(errorMessage('x')).toBe('Something went wrong.')
  })
})
