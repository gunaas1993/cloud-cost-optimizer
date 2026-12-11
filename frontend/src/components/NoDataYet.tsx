import { Link } from 'react-router'
import { DemoButton } from './DemoButton'
import { EmptyState } from './States'

interface NoDataYetProps {
  title?: string
  message?: string
}

/** The empty state of a page that needs data: it offers demo data and the Data Sources page (R7.8). */
export function NoDataYet({
  title = 'No data yet',
  message = 'Upload a billing export or inventory on the Data Sources page, or load the demo data.',
}: NoDataYetProps) {
  return (
    <EmptyState
      title={title}
      message={message}
      action={
        <span className="inline-flex items-center gap-3">
          <DemoButton />
          <Link to="/data-sources" className="text-sm font-medium underline">
            Go to Data Sources
          </Link>
        </span>
      }
    />
  )
}
