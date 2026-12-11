/**
 * Chart colors, assigned to series in this order and never cycled: charts fold extra series into
 * "Other" (lib/trend.ts) so there are never more series than colors. The order passes the dataviz
 * palette validator on a white surface: every adjacent pair stays apart under the common forms of
 * color blindness. Slots 2 to 5 are below 3:1 contrast, so every chart that uses them has a legend
 * and a tooltip.
 */
export const SERIES_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'] as const

/** The most series one chart shows. */
export const MAX_SERIES = SERIES_COLORS.length

/** The color of the series at this position. */
export function seriesColor(index: number): string {
  return SERIES_COLORS[Math.min(index, MAX_SERIES - 1)]
}
