import { useEffect, useId, useRef, type MouseEvent, type ReactNode, type SyntheticEvent } from 'react'

interface DrawerProps {
  title: string
  onClose: () => void
  children: ReactNode
}

/**
 * A modal panel on the right side of the screen, built on the native `<dialog>` element so the
 * browser traps focus and makes the page behind it inert. Escape, the close button, or a click on
 * the backdrop dismisses it, and focus returns to the element that opened it.
 */
export function Drawer({ title, onClose, children }: DrawerProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const element = dialog.current
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    if (element && !element.open) element.showModal()
    return () => {
      if (element?.open) element.close()
      if (opener?.isConnected) opener.focus()
    }
  }, [])

  function onCancel(event: SyntheticEvent) {
    // Let React unmount the dialog instead of the browser closing it underneath React.
    event.preventDefault()
    onClose()
  }

  function onBackdropClick(event: MouseEvent) {
    // The panel fills the dialog, so only a click on the backdrop targets the dialog itself.
    if (event.target === event.currentTarget) onClose()
  }

  return (
    // The dialog handles Escape through its cancel event; the click handler only serves the backdrop.
    // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      onCancel={onCancel}
      onClick={onBackdropClick}
      className="m-0 ml-auto h-full max-h-none w-full max-w-2xl bg-white p-0 shadow-xl backdrop:bg-slate-900/30"
    >
      <div className="h-full overflow-y-auto p-6">
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 id={titleId} className="text-lg font-semibold">
            {title}
          </h2>
          <button type="button" onClick={onClose} aria-label="Close" className="text-slate-500 hover:text-slate-900">
            ✕
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}
