import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { mockApi } from '../test/api'
import { meta, page, rule, run } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { HistoryPage } from './HistoryPage'
import { RulesPage } from './RulesPage'

describe('RulesPage', () => {
  it('lists rules with thresholds and open counts', async () => {
    mockApi({ 'GET /api/v1/rules': [rule, { ...rule, id: 'AWS-NAT-IDLE', title: 'Idle NAT gateway', thresholds: {}, enabled: false }] })
    renderWithProviders(<RulesPage />)
    expect(await screen.findByText('Unattached EBS volume')).toBeInTheDocument()
    expect(screen.getByText('min_age_days')).toBeInTheDocument()
    expect(screen.getByText('none')).toBeInTheDocument()
    expect(screen.getByText('off')).toBeInTheDocument()
  })
})

describe('HistoryPage', () => {
  it('lists analysis runs', async () => {
    mockApi({ 'GET /api/v1/analyses': page([run, { ...run, id: 2, status: 'failed' }]) })
    renderWithProviders(<HistoryPage />)
    expect(await screen.findByText('#3')).toBeInTheDocument()
    expect(screen.getByText('failed')).toBeInTheDocument()
    expect(screen.getAllByText('$416.48')).toHaveLength(2)
  })

  it('explains an empty history and offers demo data', async () => {
    mockApi({ 'GET /api/v1/analyses': page([]), 'GET /api/v1/meta': meta })
    renderWithProviders(<HistoryPage />)
    expect(await screen.findByText('No analysis runs yet')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Load demo data' })).toBeInTheDocument()
  })

  it('says when it shows only the latest runs', async () => {
    mockApi({ 'GET /api/v1/analyses': { ...page([run]), total: 250 } })
    renderWithProviders(<HistoryPage />)
    expect(await screen.findByText('Latest 1 of 250 runs.')).toBeInTheDocument()
  })
})
