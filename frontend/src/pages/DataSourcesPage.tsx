import { DemoButton } from '../components/DemoButton'
import { IngestionTable } from './data-sources/IngestionTable'
import { ScanCard } from './data-sources/ScanCard'
import { UploadCard } from './data-sources/UploadCard'

/** Upload files, scan AWS, load demo data, and manage what has been ingested (design section 11.2). */
export function DataSourcesPage() {
  return (
    <section className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Data Sources</h1>
        <DemoButton />
      </div>
      <UploadCard />
      <ScanCard />
      <IngestionTable />
    </section>
  )
}
