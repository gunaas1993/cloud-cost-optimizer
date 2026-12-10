import { describe, expect, it, vi } from 'vitest'
import { ApiError, unwrap } from '../api/client'
import { filtersFromParams, withFilter } from '../pages/findings/filters'
import { errorMessage } from './errors'
import { formatDateTime, formatMoney, humanize, saveBlob } from './format'
import { nextSort } from './sort'
import { pivotTrend } from './trend'
import { trend } from '../test/fixtures'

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
  it('clicks a temporary download link', () => {
    const created: string[] = []
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: () => 'blob:plan' })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: (url: string) => created.push(url) })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      created.push(this.download)
    })
    saveBlob(new Blob(['x']), 'remediation-plan.sh')
    expect(click).toHaveBeenCalledOnce()
    expect(created).toEqual(['remediation-plan.sh', 'blob:plan'])
  })
})

describe('pivotTrend', () => {
  it('makes one row per date with a column per service', () => {
    expect(pivotTrend(trend)).toEqual({
      rows: [
        { date: '2026-11-01', AmazonEC2: 9, AWSELB: 0.54 },
        { date: '2026-11-02', AmazonEC2: 10 },
      ],
      keys: ['AWSELB', 'AmazonEC2'],
    })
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
