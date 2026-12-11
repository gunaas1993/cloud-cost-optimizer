import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'

/** One tab: its label and the panel it shows. */
export interface Tab {
  id: string
  label: string
  content: ReactNode
}

/** Keys that move between tabs, and where each one goes. */
const MOVES: Record<string, (index: number, count: number) => number> = {
  ArrowRight: (index, count) => (index + 1) % count,
  ArrowLeft: (index, count) => (index - 1 + count) % count,
  Home: () => 0,
  End: (_, count) => count - 1,
}

/**
 * Tabs that follow the WAI-ARIA tabs pattern: only the selected tab is in the Tab order, and the
 * arrow keys, Home, and End move between tabs.
 */
export function Tabs({ tabs, label }: { tabs: Tab[]; label: string }) {
  const baseId = useId()
  const [active, setActive] = useState(tabs[0]?.id)
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const currentIndex = Math.max(0, tabs.findIndex((tab) => tab.id === active))
  const current = tabs[currentIndex]

  function onKeyDown(event: KeyboardEvent) {
    const move = MOVES[event.key]
    if (!move) return
    event.preventDefault()
    const next = move(currentIndex, tabs.length)
    setActive(tabs[next].id)
    buttons.current[next]?.focus()
  }

  return (
    <div>
      <div role="tablist" aria-label={label} className="mb-3 flex gap-1 border-b border-slate-200">
        {tabs.map((tab, index) => {
          const selected = index === currentIndex
          return (
            <button
              key={tab.id}
              ref={(element) => {
                buttons.current[index] = element
              }}
              id={`${baseId}-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`${baseId}-panel`}
              tabIndex={selected ? 0 : -1}
              onClick={() => setActive(tab.id)}
              onKeyDown={onKeyDown}
              className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${
                selected ? 'border-slate-900 font-medium' : 'border-transparent text-slate-500'
              }`}
            >
              {tab.label}
            </button>
          )
        })}
      </div>
      {current && (
        <div role="tabpanel" id={`${baseId}-panel`} aria-labelledby={`${baseId}-tab-${current.id}`}>
          {current.content}
        </div>
      )}
    </div>
  )
}
