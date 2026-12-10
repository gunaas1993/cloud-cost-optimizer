/** Chart colors, in the order series are assigned. Chosen to stay distinct for common color blindness. */
export const SERIES_COLORS = ['#2563eb', '#ea580c', '#059669', '#9333ea', '#dc2626', '#0891b2', '#ca8a04', '#64748b']

export function seriesColor(index: number): string {
  return SERIES_COLORS[index % SERIES_COLORS.length]
}
