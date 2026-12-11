import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// Recharts measures its container with ResizeObserver, which jsdom does not provide.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

// jsdom has no modal dialogs. This stub opens and closes the dialog, and turns Escape into the
// cancel event a browser fires, which is all the Drawer relies on.
if (typeof HTMLDialogElement.prototype.showModal !== 'function') {
  const escapeListeners = new WeakMap<HTMLDialogElement, (event: KeyboardEvent) => void>()
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.setAttribute('open', '')
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') this.dispatchEvent(new Event('cancel', { cancelable: true }))
    }
    escapeListeners.set(this, onKeyDown)
    this.ownerDocument.addEventListener('keydown', onKeyDown)
  }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    const onKeyDown = escapeListeners.get(this)
    if (onKeyDown) this.ownerDocument.removeEventListener('keydown', onKeyDown)
  }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})
