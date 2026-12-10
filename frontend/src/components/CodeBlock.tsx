import { useState } from 'react'

/** A command or code snippet with a copy button above it. */
export function CodeBlock({ code, label }: { code: string; label: string }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    await navigator.clipboard.writeText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  return (
    <div className="overflow-hidden rounded-md bg-slate-900">
      <div className="flex justify-end border-b border-slate-700 px-2 py-1">
        <button
          type="button"
          onClick={copy}
          aria-label={`Copy ${label}`}
          className="rounded px-2 py-0.5 text-xs text-slate-200 hover:bg-slate-700"
        >
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 text-xs leading-relaxed text-slate-100">
        <code>{code}</code>
      </pre>
    </div>
  )
}
