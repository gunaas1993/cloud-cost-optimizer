import { useMeta, useSeedDemo } from '../api/queries'
import { Button } from './Button'
import { errorMessage } from '../lib/errors'

/** "Load demo data", shown only when the server runs in demo mode (R8.3). */
export function DemoButton() {
  const meta = useMeta()
  const seed = useSeedDemo()
  if (!meta.data?.demo_mode) return null
  return (
    <span className="inline-flex items-center gap-3">
      <Button onClick={() => seed.mutate()} disabled={seed.isPending}>
        {seed.isPending ? 'Loading demo data...' : 'Load demo data'}
      </Button>
      {seed.isError && (
        <span role="alert" className="text-sm text-red-700">
          {errorMessage(seed.error)}
        </span>
      )}
    </span>
  )
}
