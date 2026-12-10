/** Clicking a column sorts by it descending first; clicking again flips the direction. */
export function nextSort(key: string, current?: string): string {
  return current === `-${key}` ? key : `-${key}`
}
