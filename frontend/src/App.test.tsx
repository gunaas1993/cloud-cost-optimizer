import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import App from './App.tsx'
import { NAV_ITEMS } from './components/nav.ts'

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

describe('App layout', () => {
  it('shows a sidebar link for each of the five pages', () => {
    renderAt('/')
    for (const item of NAV_ITEMS) {
      expect(screen.getByRole('link', { name: item.label })).toBeInTheDocument()
    }
  })

  it.each(NAV_ITEMS)('renders the $label page at $to', ({ to, label }) => {
    renderAt(to)
    expect(screen.getByRole('heading', { level: 1, name: label })).toBeInTheDocument()
  })
})
