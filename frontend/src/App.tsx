import { Route, Routes } from 'react-router'
import { Layout } from './components/Layout.tsx'
import { DataSourcesPage } from './pages/DataSourcesPage.tsx'
import { FindingsPage } from './pages/FindingsPage.tsx'
import { HistoryPage } from './pages/HistoryPage.tsx'
import { OverviewPage } from './pages/OverviewPage.tsx'
import { RulesPage } from './pages/RulesPage.tsx'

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
