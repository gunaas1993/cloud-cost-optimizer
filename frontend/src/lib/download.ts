/** How long the browser keeps a download URL alive. Revoking it at once can cancel the download. */
const REVOKE_AFTER_MS = 60_000

/** Saves a Blob through the browser's download prompt. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  // Firefox ignores clicks on links that are not in the document.
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), REVOKE_AFTER_MS)
}
