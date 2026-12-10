import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { saveBlob } from '../lib/format'
import { apiError, mockApi } from '../test/api'
import { finding, otherFinding, page, remediation, rule } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { FindingsPage } from './FindingsPage'

vi.mock('../lib/format', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../lib/format')>()),
  saveBlob: vi.fn(),
}))

function mockFindings(overrides = {}) {
  return mockApi({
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

    await userEvent.click(screen.getByRole('button', { name: 'Monthly cost ▼' }))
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
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Select row 42' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select row 43' }))
    await userEvent.click(screen.getByRole('button', { name: 'Download script (2)' }))

    await waitFor(() => expect(saveBlob).toHaveBeenCalledWith(expect.any(Blob), 'remediation-plan.sh'))
    expect(JSON.parse(api.callsTo('POST', '/api/v1/remediation-plans')[0].body)).toEqual({ finding_ids: [42, 43] })
  })

  it('selects every row on the page at once', async () => {
    mockFindings()
    renderWithProviders(<FindingsPage />, { route: '/findings' })
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Select all rows' }))
    expect(screen.getByRole('button', { name: 'Download script (2)' })).toBeEnabled()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select all rows' }))
    expect(screen.getByRole('button', { name: 'Download script' })).toBeDisabled()
  })
})
