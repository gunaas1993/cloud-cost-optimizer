import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { RouteErrorBoundary } from './RouteErrorBoundary'

let broken = true

function Page() {
  if (broken) throw new Error('Cannot read the summary.')
  return <p>Page content</p>
}

describe('RouteErrorBoundary', () => {
  it('shows the error instead of a blank page, and tries again on request', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    render(
      <RouteErrorBoundary>
        <Page />
      </RouteErrorBoundary>,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('Cannot read the summary.')
    broken = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(screen.getByText('Page content')).toBeInTheDocument()
  })
})
