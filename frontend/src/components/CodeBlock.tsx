import { useEffect, useRef, useState } from 'react'

/** How long the "Copied" message stays. */
const MESSAGE_MS = 1500

type CopyState = 'idle' | 'copied' | 'selected'

const MESSAGES: Record<CopyState, string> = {
  idle: '',
  copied: 'Copied',
  selected: 'Selected: press Ctrl+C or ⌘C to copy',
}

/**
 * A command or code snippet with a copy button above it. Where the clipboard is not available
 * (plain HTTP, or a refused permission), the button selects the code so the user can copy it.
 */
export function CodeBlock({ code, label }: { code: string; label: string }) {
  const [state, setState] = useState<CopyState>('idle')
  const codeRef = useRef<HTMLElement>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  useEffect(() => () => clearTimeout(timer.current), [])

  async function copy() {
    clearTimeout(timer.current)
    try {
      await navigator.clipboard.writeText(code)
      setState('copied')
      timer.current = setTimeout(() => setState('idle'), MESSAGE_MS)
    } catch {
      selectCode()
      setState('selected')
    }
  }

  function selectCode() {
    const selection = window.getSelection()
    if (!codeRef.current || !selection) return
    const range = document.createRange()
    range.selectNodeContents(codeRef.current)
    selection.removeAllRanges()
    selection.addRange(range)
  }

  return (
    <div className="overflow-hidden rounded-md bg-slate-900">
      <div className="flex items-center justify-end gap-2 border-b border-slate-700 px-2 py-1">
        <span aria-live="polite" className="text-xs text-slate-300">
          {MESSAGES[state]}
        </span>
        <button
          type="button"
          onClick={copy}
          aria-label={`Copy ${label}`}
          className="rounded px-2 py-0.5 text-xs text-slate-200 hover:bg-slate-700"
        >
          Copy
        </button>
      </div>
      <pre className="overflow-x-auto p-3 text-xs leading-relaxed text-slate-100">
        <code ref={codeRef}>{code}</code>
      </pre>
    </div>
  )
}
