import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { apiError, mockApi } from '../test/api'
import { ingestion, meta, page, run } from '../test/fixtures'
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
    await userEvent.click(screen.getByRole('button', { name: 'Upload again and replace it' }))
    await waitFor(() => expect(api.callsTo('POST', '/api/v1/ingestions')).toHaveLength(2))
    expect(api.callsTo('POST', '/api/v1/ingestions')[1].body).toContain('name="force"\r\n\r\ntrue')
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
    expect(await screen.findByText('2026-11-01 to 2026-12-01')).toBeInTheDocument()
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
})
