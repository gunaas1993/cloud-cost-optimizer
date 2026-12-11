import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { apiError, mockApi } from '../test/api'
import { emptySummary, meta, run, summary, trend } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { OverviewPage } from './OverviewPage'

describe('OverviewPage', () => {
  it('shows the four KPIs from the summary', async () => {
    mockApi({ 'GET /api/v1/summary': summary, 'GET /api/v1/costs/trend': trend })
    renderWithProviders(<OverviewPage />)
    expect(await screen.findByText('$416.48')).toBeInTheDocument()
    expect(screen.getByText('$4,997.76')).toBeInTheDocument()
    expect(screen.getByText('19')).toBeInTheDocument()
    expect(screen.getByText('$12.50')).toBeInTheDocument()
    expect(screen.getByText('2 resolved findings')).toBeInTheDocument()
  })

  it('lists the top findings as links to each finding', async () => {
    mockApi({ 'GET /api/v1/summary': summary, 'GET /api/v1/costs/trend': trend })
    renderWithProviders(<OverviewPage />)
    const link = await screen.findByRole('link', { name: /old-build-cache/ })
    expect(link).toHaveAttribute('href', '/findings?id=42')
    await userEvent.click(link)
    expect(screen.getByTestId('location')).toHaveTextContent('/findings?id=42')
  })

  it('says there is no open waste when every finding is resolved', async () => {
    mockApi({
      'GET /api/v1/summary': { ...emptySummary, resolved_findings: 3, last_analysis: run },
      'GET /api/v1/costs/trend': trend,
    })
    renderWithProviders(<OverviewPage />)
    expect(await screen.findAllByText('No open waste.')).toHaveLength(2)
    expect(screen.getByText('No open findings.')).toBeInTheDocument()
  })

  it('switches the donut between provider and region', async () => {
    mockApi({ 'GET /api/v1/summary': summary, 'GET /api/v1/costs/trend': trend })
    renderWithProviders(<OverviewPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Region' }))
    expect(screen.getByText('Monthly waste by region')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Region' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('offers demo data when there is nothing yet', async () => {
    const api = mockApi({
      'GET /api/v1/summary': emptySummary,
      'GET /api/v1/meta': meta,
      'POST /api/v1/demo/seed': run,
    })
    renderWithProviders(<OverviewPage />)
    expect(await screen.findByText('No data yet')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: 'Load demo data' }))
    await waitFor(() => expect(api.callsTo('POST', '/api/v1/demo/seed')).toHaveLength(1))
  })

  it('hides the demo button when demo mode is off', async () => {
    mockApi({ 'GET /api/v1/summary': emptySummary, 'GET /api/v1/meta': { ...meta, demo_mode: false } })
    renderWithProviders(<OverviewPage />)
    expect(await screen.findByText('No data yet')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Load demo data' })).not.toBeInTheDocument()
  })

  it('shows the API error message', async () => {
    mockApi({ 'GET /api/v1/summary': apiError(503, 'database_unavailable', 'The database is not reachable.') })
    renderWithProviders(<OverviewPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The database is not reachable.')
  })
})
