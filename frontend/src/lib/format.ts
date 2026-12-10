/** Display helpers. The API sends money as decimal strings; these format them for reading only. */

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const dateTime = new Intl.DateTimeFormat('en-GB', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
})
const shortDate = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })

export function formatMoney(value: string | number): string {
  return usd.format(Number(value))
}

/** "11 Dec 2026, 09:00 UTC". Times are stored and shown in UTC. */
export function formatDateTime(iso: string | null | undefined): string {
  return iso ? `${dateTime.format(new Date(iso))} UTC` : '-'
}

/** "11 Dec" for chart axes. */
export function formatShortDate(iso: string): string {
  return shortDate.format(new Date(iso))
}

/** "idle_compute" becomes "Idle compute". */
export function humanize(value: string): string {
  const words = value.replaceAll('_', ' ').replaceAll('-', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** Saves a Blob through the browser's download prompt. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
