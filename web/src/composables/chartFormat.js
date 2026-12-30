const UNITS = [
  { size: 1e9, suffix: 'B' },
  { size: 1e6, suffix: 'M' },
  { size: 1e3, suffix: 'k' },
]

// Number formatters, kept: toLocaleString makes a new one on every call, and a
// chart formats every label, some of them several times.
const formatters = {}
function formatNumber (value, digits, options) {
  const key = `${digits}${options ? options.currency : ''}`
  formatters[key] ??= new Intl.NumberFormat('en-US', {
    ...options,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
  return formatters[key].format(value)
}

/**
 * Money shortened to three significant figures, so figures stay narrow on a
 * phone: $20,000,000 -> $20.0M, $158,251 -> $158k, $15,820 -> $15.8k,
 * $1,234 -> $1.23k. Under $1,000 it is whole dollars ($950); pass `cents`
 * to keep cents there ($45.67) for amounts that are single purchases.
 */
export function shortMoney(value, { cents = false } = {}) {
  const n = Number(value) || 0
  const abs = Math.abs(n)
  const sign = n < 0 ? '-' : ''
  // Round to three figures first: 999,950 rounds to 1.00M, not 1000k.
  const rounded = abs >= 999.5 ? Number(abs.toPrecision(3)) : abs
  for (const { size, suffix } of UNITS) {
    if (rounded >= size) return `${sign}$${(rounded / size).toPrecision(3)}${suffix}`
  }
  const digits = cents && abs % 1 ? 2 : 0
  return `${sign}$${formatNumber(abs, digits)}`
}

/** Axis tick labels for money: the same short form. */
export const compactMoney = (value) => shortMoney(value)

/** The exact amount, for tooltips and anywhere every dollar matters. */
export function fullMoney(value, { cents = false } = {}) {
  return formatNumber(Number(value) || 0, cents ? 2 : 0, { style: 'currency', currency: 'USD' })
}

/**
 * Legend settings that never wrap over the plot: one scrollable row on
 * phones, where several series names do not fit across. It sits at the very
 * bottom of the chart; `grid.bottom` must leave room for it (about 32px a
 * row), or it covers the x-axis labels.
 */
export function responsiveLegend(isMobile, options) {
  const legend = { bottom: 0, ...options }
  return isMobile
    ? {
        type: 'scroll',
        pageIconColor: '#FFFFFF',
        pageIconInactiveColor: '#666666',
        pageTextStyle: { color: '#FFFFFF' },
        ...legend,
      }
    : legend
}
