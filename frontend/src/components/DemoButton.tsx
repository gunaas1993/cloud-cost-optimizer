import { useMeta, useSeedDemo } from '../api/queries'
import { Button } from './Button'
import { InlineError } from './States'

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
      {seed.isError && <InlineError error={seed.error} />}
    </span>
  )
}
