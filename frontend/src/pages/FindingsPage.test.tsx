import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { saveBlob } from '../lib/download'
import { apiError, mockApi } from '../test/api'
import { emptySummary, finding, otherFinding, page, remediation, rule, summary } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { FindingsPage } from './FindingsPage'

vi.mock('../lib/download', () => ({ saveBlob: vi.fn() }))

function mockFindings(overrides = {}) {
  return mockApi({
    'GET /api/v1/summary': summary,
    'GET /api/v1/findings': page([otherFinding, finding]),
    'GET /api/v1/rules': [rule],
    'GET /api/v1/findings/42': finding,
    'GET /api/v1/findings/42/remediation': remediation,
    ...overrides,
  })
}

describe('FindingsPage', () => {
  it('asks for open and acknowledged findings, most expensive first, by default', async () => {
    const api = mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    expect(await screen.findByText('old-build-cache')).toBeInTheDocument()
    const query = api.callsTo('GET', '/api/v1/findings')[0].url.searchParams
    expect(query.getAll('status')).toEqual(['open', 'acknowledged'])
    expect(query.get('sort')).toBe('-monthly_cost')
    expect(query.get('page')).toBe('1')
  })

  it('sends filters and sort from the URL and the controls', async () => {
    const api = mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings?provider=aws&status=resolved' })
    await screen.findByText('old-build-cache')
    expect(api.callsTo('GET', '/api/v1/findings')[0].url.searchParams.getAll('status')).toEqual(['resolved'])

    await userEvent.click(screen.getByRole('button', { name: 'Monthly cost' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('sort=monthly_cost'))
    await userEvent.type(screen.getByRole('searchbox'), 'vol-0a{enter}')
    await waitFor(() => expect(api.calls.at(-1)?.url.searchParams.get('q')).toBe('vol-0a'))
  })

  it('opens the drawer with evidence and remediation in each format', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    await userEvent.click(await screen.findByText('old-build-cache'))
    const drawer = await screen.findByRole('dialog', { name: finding.title })
    expect(within(drawer).getByText('8.00 USD billed over 30 days')).toBeInTheDocument()
    expect(await within(drawer).findByText(/describe-volumes/)).toBeInTheDocument()
    expect(within(drawer).getByText('Risk: medium')).toBeInTheDocument()
    expect(within(drawer).getByText('Not reversible')).toBeInTheDocument()

    await userEvent.click(within(drawer).getByRole('tab', { name: 'Dry run' }))
    expect(within(drawer).getByText(/delete-volume --dry-run/)).toBeInTheDocument()
    await userEvent.click(within(drawer).getByRole('tab', { name: 'SDK' }))
    expect(within(drawer).getByText(/ec2.delete_volume/)).toBeInTheDocument()

    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('copies a command', async () => {
    mockFindings()
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    await userEvent.click(await screen.findByRole('button', { name: 'Copy step 1' }))
    expect(writeText).toHaveBeenCalledWith(remediation.steps[0].cli)
    expect(await screen.findByText('Copied')).toBeInTheDocument()
  })

  it('explains a blocked remediation instead of showing commands', async () => {
    mockFindings({
      'GET /api/v1/findings/42/remediation': { ...remediation, blocked: true, blocked_reason: 'resource_id is an IP address', steps: [] },
    })
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    expect(await screen.findByText('resource_id is an IP address')).toBeInTheDocument()
    expect(screen.queryByRole('tab')).not.toBeInTheDocument()
  })

  it('acknowledges a finding', async () => {
    const api = mockFindings({ 'PATCH /api/v1/findings/42': { ...finding, status: 'acknowledged' } })
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    await userEvent.click(await screen.findByRole('button', { name: 'Acknowledge' }))
    await waitFor(() => expect(api.callsTo('PATCH', '/api/v1/findings/42')).toHaveLength(1))
    expect(JSON.parse(api.callsTo('PATCH', '/api/v1/findings/42')[0].body)).toEqual({ status: 'acknowledged', reason: null })
  })

  it('asks for a reason before suppressing', async () => {
    const api = mockFindings({ 'PATCH /api/v1/findings/42': { ...finding, status: 'suppressed' } })
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    await userEvent.click(await screen.findByRole('button', { name: 'Suppress' }))
    const submit = screen.getByRole('button', { name: 'Suppress finding' })
    expect(submit).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Why should CCO ignore this finding?'), 'Kept for audit')
    await userEvent.click(submit)
    await waitFor(() => expect(api.callsTo('PATCH', '/api/v1/findings/42')).toHaveLength(1))
    expect(JSON.parse(api.callsTo('PATCH', '/api/v1/findings/42')[0].body)).toEqual({ status: 'suppressed', reason: 'Kept for audit' })
  })

  it('shows the API message when a status change is refused', async () => {
    mockFindings({ 'PATCH /api/v1/findings/42': apiError(422, 'invalid_transition', 'A resolved finding cannot be set to open.') })
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    await userEvent.click(await screen.findByRole('button', { name: 'Acknowledge' }))
    expect(await screen.findByText('A resolved finding cannot be set to open.')).toBeInTheDocument()
  })

  it('offers no status actions for a resolved finding', async () => {
    mockFindings({ 'GET /api/v1/findings/42': { ...finding, status: 'resolved' } })
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    expect(await screen.findByText('Resolved findings cannot change status.')).toBeInTheDocument()
  })

  it('downloads a script for the selected findings', async () => {
    const api = mockFindings({
      'POST /api/v1/remediation-plans': new Response('#!/usr/bin/env bash\n', { headers: { 'Content-Type': 'text/x-shellscript' } }),
    })
    renderWithProviders(<FindingsPage />, { route: '/findings' })

    expect(screen.getByRole('button', { name: 'Download script' })).toBeDisabled()
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Select old-build-cache' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select nat-0a1b2c3d4e5f67890' }))
    await userEvent.click(screen.getByRole('button', { name: 'Download script (2)' }))

    await waitFor(() => expect(saveBlob).toHaveBeenCalledWith(expect.any(Blob), 'remediation-plan.sh'))
    expect(JSON.parse(api.callsTo('POST', '/api/v1/remediation-plans')[0].body)).toEqual({ finding_ids: [42, 43] })
  })

  it('selects every row on the page at once', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Select all rows on this page' }))
    expect(screen.getByRole('button', { name: 'Download script (2)' })).toBeEnabled()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select all rows on this page' }))
    expect(screen.getByRole('button', { name: 'Download script' })).toBeDisabled()
  })

  it('links each row to its finding and keeps the filters', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings?provider=aws' })
    const link = await screen.findByRole('link', { name: /old-build-cache/ })
    expect(link).toHaveAttribute('href', '/findings?provider=aws&id=42')
  })

  it('returns focus to the row link when the drawer closes', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    const link = await screen.findByRole('link', { name: /old-build-cache/ })
    await userEvent.click(link)
    const drawer = await screen.findByRole('dialog', { name: finding.title })
    await userEvent.click(within(drawer).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /old-build-cache/ })).toHaveFocus()
  })

  it('closes the drawer on a backdrop click but not on a click inside it', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    const drawer = await screen.findByRole('dialog', { name: finding.title })
    await userEvent.click(within(drawer).getByText('8.00 USD billed over 30 days'))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    await userEvent.click(drawer)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/findings$/)
  })

  it('moves between remediation tabs with the arrow keys', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    const cli = await screen.findByRole('tab', { name: 'CLI' })
    expect(cli).toHaveAttribute('tabindex', '0')
    expect(screen.getByRole('tab', { name: 'SDK' })).toHaveAttribute('tabindex', '-1')
    expect(screen.getByRole('tabpanel')).toHaveAccessibleName('CLI')
    cli.focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: 'Dry run' })).toHaveFocus()
    expect(screen.getByText(/delete-volume --dry-run/)).toBeInTheDocument()
    await userEvent.keyboard('{End}')
    expect(screen.getByRole('tab', { name: 'SDK' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: 'CLI' })).toHaveFocus()
  })

  it('selects the command when the clipboard is not available', async () => {
    mockFindings()
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: vi.fn().mockRejectedValue(new Error('denied')) } })
    renderWithProviders(<FindingsPage />, { route: '/findings?id=42' })
    await userEvent.click(await screen.findByRole('button', { name: 'Copy step 1' }))
    expect(await screen.findByText('Selected: press Ctrl+C or ⌘C to copy')).toBeInTheDocument()
    expect(window.getSelection()?.toString()).toBe(remediation.steps[0].cli)
  })

  it('applies a typed filter on Enter, not on every keystroke', async () => {
    const api = mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings?region=us-east-1' })
    const region = await screen.findByLabelText('Region')
    expect(region).toHaveValue('us-east-1')
    await userEvent.clear(region)
    await userEvent.type(region, 'eu-west-1')
    const loads = api.callsTo('GET', '/api/v1/findings').length
    expect(screen.getByTestId('location')).toHaveTextContent('region=us-east-1')
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('region=eu-west-1'))
    await waitFor(() => expect(api.callsTo('GET', '/api/v1/findings').length).toBe(loads + 1))
    await userEvent.type(screen.getByLabelText('Min. monthly cost (USD)'), '20')
    await userEvent.tab()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('min_cost=20'))
  })

  it('keeps both filters when two change in the same render', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    const search = await screen.findByRole('searchbox')
    await userEvent.type(search, 'old')
    act(() => {
      fireEvent.focusOut(search)
      fireEvent.change(screen.getByLabelText('Provider'), { target: { value: 'aws' } })
    })
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('q=old'))
    expect(screen.getByTestId('location')).toHaveTextContent('provider=aws')
  })

  it('keeps at least one status checked', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings?status=resolved' })
    expect(await screen.findByRole('checkbox', { name: 'resolved' })).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox', { name: 'open' }))
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'resolved' })).toBeEnabled())
  })

  it('sorts by severity', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    await userEvent.click(await screen.findByRole('button', { name: 'Severity' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('sort=-severity'))
  })

  it('clears the selection when the sort changes, or on request', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Select old-build-cache' }))
    await userEvent.click(screen.getByRole('button', { name: 'Clear selection' }))
    expect(screen.getByRole('button', { name: 'Download script' })).toBeDisabled()

    await userEvent.click(screen.getByRole('checkbox', { name: 'Select old-build-cache' }))
    expect(screen.getByRole('button', { name: 'Download script (1)' })).toBeEnabled()
    await userEvent.click(screen.getByRole('button', { name: 'Region' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Download script' })).toBeDisabled())
    expect(screen.queryByRole('button', { name: 'Clear selection' })).not.toBeInTheDocument()
  })

  it('offers the last page when the URL points past it', async () => {
    mockFindings({ 'GET /api/v1/findings': { items: [], total: 30, page: 9, page_size: 25 } })
    renderWithProviders(<FindingsPage />, { route: '/findings?page=9' })
    expect(await screen.findByText('Page 9 is past the last page (2).')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Go to last page' }))
    expect(screen.getByTestId('location')).toHaveTextContent('page=2')
  })

  it('offers demo data when there is no data at all', async () => {
    mockFindings({ 'GET /api/v1/summary': emptySummary, 'GET /api/v1/findings': page([]) })
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    expect(await screen.findByText('No data yet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to Data Sources' })).toHaveAttribute('href', '/data-sources')
  })
})
