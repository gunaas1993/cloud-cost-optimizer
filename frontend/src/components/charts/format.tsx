/** Formatting shared by every chart: money on axes and in tooltips, and legend labels. */
import { formatMoney } from '../../lib/format'

/** Axis tick label: "$1,234.56". */
export const moneyTick = (value: number): string => formatMoney(value)

/** Tooltip value. Recharts passes the raw value, which may be a number or a string. */
export const moneyTooltip = (value: unknown): string => formatMoney(Number(value))

/** Legend text in the normal text color; the swatch beside it carries the series color. */
export const legendLabel = (value: string) => <span className="text-slate-700">{value}</span>
