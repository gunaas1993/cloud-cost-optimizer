import { lazy } from 'react'
import { Route, Routes } from 'react-router'
import { Layout } from './components/Layout.tsx'

// Each page loads on first visit, so the charting library only downloads with the pages that use it.
const OverviewPage = lazy(() => import('./pages/OverviewPage.tsx').then((m) => ({ default: m.OverviewPage })))
const FindingsPage = lazy(() => import('./pages/FindingsPage.tsx').then((m) => ({ default: m.FindingsPage })))
const DataSourcesPage = lazy(() =>
  import('./pages/DataSourcesPage.tsx').then((m) => ({ default: m.DataSourcesPage })),
)
const RulesPage = lazy(() => import('./pages/RulesPage.tsx').then((m) => ({ default: m.RulesPage })))
const HistoryPage = lazy(() => import('./pages/HistoryPage.tsx').then((m) => ({ default: m.HistoryPage })))

/** The routes: five pages inside the shared layout. Unknown paths show the Overview. */
export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="findings" element={<FindingsPage />} />
        <Route path="data-sources" element={<DataSourcesPage />} />
        <Route path="rules" element={<RulesPage />} />
        <Route path="history" element={<HistoryPage />} />
        <Route path="*" element={<OverviewPage />} />
      </Route>
    </Routes>
  )
}
