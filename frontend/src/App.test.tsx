import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import App from './App'
import { NAV_ITEMS } from './components/nav'
import { mockApi } from './test/api'
import { emptySummary, meta, page, run, summary } from './test/fixtures'
import { renderWithProviders } from './test/render'

function mockEverything(overrides = {}) {
  return mockApi({
    'GET /api/v1/summary': summary,
    'GET /api/v1/meta': meta,
    'GET /api/v1/costs/trend': { group_by: 'service', points: [] },
    'GET /api/v1/findings': page([]),
    'GET /api/v1/rules': [],
    'GET /api/v1/analyses': page([]),
    'GET /api/v1/ingestions': page([]),
    ...overrides,
  })
}

describe('App layout', () => {
  it('shows a sidebar link for each of the five pages', () => {
    mockEverything()
    renderWithProviders(<App />)
    for (const item of NAV_ITEMS) {
      expect(screen.getByRole('link', { name: item.label })).toBeInTheDocument()
    }
  })

  it.each(NAV_ITEMS)('renders the $label page at $to', async ({ to, label }) => {
    mockEverything()
    renderWithProviders(<App />, { route: to })
    expect(await screen.findByRole('heading', { level: 1, name: label })).toBeInTheDocument()
  })

  it('shows the last analysis time in the top bar', async () => {
    mockEverything()
    renderWithProviders(<App />)
    expect(await screen.findByText('Last analysis: 11 Dec 2026, 09:00 UTC')).toBeInTheDocument()
  })

  it('runs an analysis from the top bar', async () => {
    const api = mockEverything({ 'GET /api/v1/summary': emptySummary, 'POST /api/v1/analyses': run })
    renderWithProviders(<App />)
    expect(await screen.findByText('No analysis yet')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Run analysis' }))
    await waitFor(() => expect(api.callsTo('POST', '/api/v1/analyses')).toHaveLength(1))
  })
})
