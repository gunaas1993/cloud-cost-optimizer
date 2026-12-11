import { Suspense } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { useRunAnalysis, useSummary } from '../api/queries'
import { formatDateTime } from '../lib/format'
import { Button } from './Button'
import { NAV_ITEMS } from './nav'
import { RouteErrorBoundary } from './RouteErrorBoundary'
import { InlineError, Loading } from './States'

/** Sidebar navigation and the top bar with the last analysis time (design section 11.1). */
export function Layout() {
  const { pathname } = useLocation()
  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <aside className="w-56 shrink-0 border-r border-slate-200 bg-white">
        <div className="px-5 py-4 text-lg font-semibold">Cloud Cost Optimizer</div>
        <nav aria-label="Main" className="flex flex-col gap-1 px-3">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                `rounded-md px-3 py-2 text-sm ${
                  isActive ? 'bg-slate-900 text-white' : 'text-slate-700 hover:bg-slate-100'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main className="flex-1 p-6">
          <RouteErrorBoundary key={pathname}>
            <Suspense fallback={<Loading />}>
              <Outlet />
            </Suspense>
          </RouteErrorBoundary>
        </main>
      </div>
    </div>
  )
}

/** The last analysis time and the "Run analysis" button. */
function TopBar() {
  const summary = useSummary()
  const runAnalysis = useRunAnalysis()
  const last = summary.data?.last_analysis
  return (
    <header className="flex h-14 items-center justify-end gap-4 border-b border-slate-200 bg-white px-6">
      {runAnalysis.isError && <InlineError error={runAnalysis.error} />}
      <span className="text-sm text-slate-500">
        {last ? `Last analysis: ${formatDateTime(last.finished_at ?? last.started_at)}` : 'No analysis yet'}
      </span>
      <Button onClick={() => runAnalysis.mutate()} disabled={runAnalysis.isPending}>
        {runAnalysis.isPending ? 'Running...' : 'Run analysis'}
      </Button>
    </header>
  )
}
