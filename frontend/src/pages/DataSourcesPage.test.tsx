import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiError, mockApi } from '../test/api'
import { ingestion, meta, page, run, scan } from '../test/fixtures'
import { MAX_SCAN_POLLS, SCAN_POLL_MS } from '../api/queries'
import { renderWithProviders } from '../test/render'
import { DataSourcesPage } from './DataSourcesPage'

const csv = () => new File(['line_item_usage_type\n'], 'cur.csv', { type: 'text/csv' })

describe('DataSourcesPage', () => {
  it('uploads a file and shows the result', async () => {
    const api = mockApi({
      'GET /api/v1/meta': meta,
      'GET /api/v1/ingestions': page([]),
      'POST /api/v1/ingestions': ingestion,
    })
    renderWithProviders(<DataSourcesPage />)
    await userEvent.upload(screen.getByLabelText('Billing or inventory file'), csv())
    expect(await screen.findByText('118 of 120 rows ingested, 2 rejected.')).toBeInTheDocument()
    expect(screen.getByText('Row 5: unsupported currency: EUR')).toBeInTheDocument()
    const body = api.callsTo('POST', '/api/v1/ingestions')[0].body
    // jsdom's File loses its name and content inside Node's fetch; a real browser sends both.
    expect(body).toContain('name="file"')
    expect(body).toContain('name="force"\r\n\r\nfalse')
  })

  it('offers to replace a duplicate upload', async () => {
    let attempts = 0
    const api = mockApi({
      'GET /api/v1/meta': meta,
      'GET /api/v1/ingestions': page([]),
      'POST /api/v1/ingestions': () =>
        ++attempts === 1 ? apiError(409, 'duplicate_file', 'This file was already uploaded as ingestion 7.') : ingestion,
    })
    renderWithProviders(<DataSourcesPage />)
    await userEvent.upload(screen.getByLabelText('Billing or inventory file'), csv())
    expect(await screen.findByText('This file was already uploaded as ingestion 7.')).toBeInTheDocument()
    expect(screen.getByText('Replacing it deletes the earlier upload and its rows, then loads this file.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Upload again and replace it' }))
    await waitFor(() => expect(api.callsTo('POST', '/api/v1/ingestions')).toHaveLength(2))
    expect(api.callsTo('POST', '/api/v1/ingestions')[1].body).toContain('name="force"\r\n\r\ntrue')
  })

  it.each([
    [
      'the columns it found for an unknown format',
      apiError(422, 'unknown_format', 'The file format is not supported.', { headers_found: ['date', 'amount'] }),
      /Columns found: date, amount\./,
    ],
    [
      'the problems in an inventory',
      apiError(422, 'invalid_inventory', 'The inventory document is not valid.', { problems: ['account_id is required'] }),
      'account_id is required',
    ],
    [
      'sample rows when no row is valid',
      apiError(422, 'no_valid_rows', 'No row in the file is valid.', {
        ingestion_id: null,
        errors_sample: [{ row: 2, reason: 'usage_start is not a date' }],
      }),
      'Row 2: usage_start is not a date',
    ],
  ])('shows %s', async (_, response, detail) => {
    mockApi({ 'GET /api/v1/meta': meta, 'GET /api/v1/ingestions': page([]), 'POST /api/v1/ingestions': response })
    renderWithProviders(<DataSourcesPage />)
    await userEvent.upload(screen.getByLabelText('Billing or inventory file'), csv())
    expect(await screen.findByText(detail)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Upload again and replace it' })).not.toBeInTheDocument()
  })

  it('sends the chosen format', async () => {
    const api = mockApi({ 'GET /api/v1/meta': meta, 'GET /api/v1/ingestions': page([]), 'POST /api/v1/ingestions': ingestion })
    renderWithProviders(<DataSourcesPage />)
    await screen.findByRole('option', { name: 'focus' })
    await userEvent.selectOptions(screen.getByLabelText('Format'), 'focus')
    await userEvent.upload(screen.getByLabelText('Billing or inventory file'), csv())
    await waitFor(() => expect(api.callsTo('POST', '/api/v1/ingestions')).toHaveLength(1))
    expect(api.callsTo('POST', '/api/v1/ingestions')[0].body).toContain('name="source_type"\r\n\r\nfocus')
  })

  it('lists uploads and deletes one after confirmation', async () => {
    const api = mockApi({
      'GET /api/v1/meta': meta,
      'GET /api/v1/ingestions': page([ingestion]),
      'DELETE /api/v1/ingestions/7': undefined,
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderWithProviders(<DataSourcesPage />)
    expect(await screen.findByRole('cell', { name: '2026-11-01 to 2026-12-01' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: `Delete ${ingestion.filename}` }))
    await waitFor(() => expect(api.callsTo('DELETE', '/api/v1/ingestions/7')).toHaveLength(1))
  })

  it('keeps the upload when deletion is not confirmed', async () => {
    const api = mockApi({ 'GET /api/v1/meta': meta, 'GET /api/v1/ingestions': page([ingestion]) })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderWithProviders(<DataSourcesPage />)
    await userEvent.click(await screen.findByRole('button', { name: `Delete ${ingestion.filename}` }))
    expect(api.callsTo('DELETE', '/api/v1/ingestions/7')).toHaveLength(0)
  })

  it('loads demo data', async () => {
    const api = mockApi({ 'GET /api/v1/meta': meta, 'GET /api/v1/ingestions': page([]), 'POST /api/v1/demo/seed': run })
    renderWithProviders(<DataSourcesPage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Load demo data' }))
    await waitFor(() => expect(api.callsTo('POST', '/api/v1/demo/seed')).toHaveLength(1))
  })

  describe('AWS scan', () => {
    afterEach(() => vi.useRealTimers())

    it('starts a scan, polls every 2 seconds until it succeeds, then refreshes the page', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      const statuses = ['running', 'running', 'succeeded'] as const
      let polls = 0
      const api = mockApi({
        'GET /api/v1/meta': { ...meta, scan_regions: ['eu-north-1', 'us-east-1'] },
        'GET /api/v1/ingestions': page([]),
        'GET /api/v1/scans': page([]),
        'POST /api/v1/scans/aws': { ...scan, status: 'queued', regions: ['eu-north-1'], finished_at: null },
        'GET /api/v1/scans/5': () => ({ ...scan, status: statuses[Math.min(polls++, 2)] }),
      })
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      renderWithProviders(<DataSourcesPage />)
      await user.click(await screen.findByRole('checkbox', { name: 'us-east-1' }))
      await user.click(screen.getByRole('button', { name: 'Start scan' }))

      expect(await screen.findByText('running')).toBeInTheDocument()
      expect(JSON.parse(api.callsTo('POST', '/api/v1/scans/aws')[0].body)).toEqual({ regions: ['eu-north-1'] })
      expect(screen.getByRole('button', { name: 'Scanning...' })).toBeDisabled()
      const ingestionLoads = api.callsTo('GET', '/api/v1/ingestions').length

      await vi.advanceTimersByTimeAsync(4000)
      expect(await screen.findByText(/Found 12 resources/)).toBeInTheDocument()
      expect(screen.getByRole('link', { name: 'View findings' })).toHaveAttribute('href', '/findings')
      await waitFor(() => expect(api.callsTo('GET', '/api/v1/ingestions').length).toBeGreaterThan(ingestionLoads))
      // The scan stops polling once it has finished.
      const scanLoads = api.callsTo('GET', '/api/v1/scans/5').length
      await vi.advanceTimersByTimeAsync(6000)
      expect(api.callsTo('GET', '/api/v1/scans/5')).toHaveLength(scanLoads)
    })

    it('refreshes the page even when the scan finishes before the first poll', async () => {
      const api = mockApi({
        'GET /api/v1/meta': meta,
        'GET /api/v1/ingestions': page([]),
        'GET /api/v1/scans': page([]),
        'POST /api/v1/scans/aws': { ...scan, status: 'queued', finished_at: null },
        'GET /api/v1/scans/5': scan,
      })
      renderWithProviders(<DataSourcesPage />)
      await userEvent.click(await screen.findByRole('button', { name: 'Start scan' }))
      expect(await screen.findByText(/Found 12 resources/)).toBeInTheDocument()
      await waitFor(() => expect(api.callsTo('GET', '/api/v1/ingestions').length).toBeGreaterThan(1))
    })

    it('shows a scan started elsewhere without blocking a new one', async () => {
      const running = { ...scan, status: 'running' as const, finished_at: null }
      mockApi({
        'GET /api/v1/meta': meta,
        'GET /api/v1/ingestions': page([]),
        'GET /api/v1/scans': page([running]),
        'GET /api/v1/scans/5': running,
      })
      renderWithProviders(<DataSourcesPage />)
      expect(await screen.findByText('running')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Start scan' })).toBeEnabled()
    })

    it('stops polling a scan that never finishes', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      const running = { ...scan, status: 'running' as const, finished_at: null }
      const api = mockApi({
        'GET /api/v1/meta': meta,
        'GET /api/v1/ingestions': page([]),
        'GET /api/v1/scans': page([]),
        'POST /api/v1/scans/aws': { ...running, status: 'queued' },
        'GET /api/v1/scans/5': running,
      })
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      renderWithProviders(<DataSourcesPage />)
      await user.click(await screen.findByRole('button', { name: 'Start scan' }))
      expect(await screen.findByRole('button', { name: 'Scanning...' })).toBeDisabled()

      await vi.advanceTimersByTimeAsync(MAX_SCAN_POLLS * SCAN_POLL_MS)
      expect(await screen.findByText(/Still not finished after 15 minutes/)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Start scan' })).toBeEnabled()
      const polls = api.callsTo('GET', '/api/v1/scans/5').length
      await vi.advanceTimersByTimeAsync(10 * SCAN_POLL_MS)
      expect(api.callsTo('GET', '/api/v1/scans/5')).toHaveLength(polls)
    })

    it('shows why the latest scan failed', async () => {
      const failed = { ...scan, status: 'failed' as const, error: 'AccessDenied: ec2:DescribeVolumes in eu-north-1.' }
      mockApi({
        'GET /api/v1/meta': meta,
        'GET /api/v1/ingestions': page([]),
        'GET /api/v1/scans': page([failed]),
        'GET /api/v1/scans/5': failed,
      })
      renderWithProviders(<DataSourcesPage />)
      expect(await screen.findByText(failed.error)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Start scan' })).toBeEnabled()
    })

    it('shows a rejected request', async () => {
      mockApi({
        'GET /api/v1/meta': meta,
        'GET /api/v1/ingestions': page([]),
        'GET /api/v1/scans': page([]),
        'POST /api/v1/scans/aws': apiError(422, 'region_not_allowed', 'These regions are not enabled for scanning: eu-north-1.'),
      })
      renderWithProviders(<DataSourcesPage />)
      await screen.findByRole('checkbox', { name: 'eu-north-1' })
      await userEvent.click(screen.getByRole('button', { name: 'Start scan' }))
      expect(await screen.findByText('These regions are not enabled for scanning: eu-north-1.')).toBeInTheDocument()
    })

    it('needs at least one region', async () => {
      mockApi({ 'GET /api/v1/meta': meta, 'GET /api/v1/ingestions': page([]), 'GET /api/v1/scans': page([]) })
      renderWithProviders(<DataSourcesPage />)
      await userEvent.click(await screen.findByRole('checkbox', { name: 'eu-north-1' }))
      expect(screen.getByRole('button', { name: 'Start scan' })).toBeDisabled()
    })
  })
})
