/** Display helpers. The API sends money as decimal strings; these format them for reading only. */

const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const dateTime = new Intl.DateTimeFormat('en-GB', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
})
const shortDate = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })

/** "$1,234.56". The API's decimal strings and chart numbers both work. */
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
