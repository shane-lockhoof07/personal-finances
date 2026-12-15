/**
 * Axis labels for money: short enough that the value axis leaves the plot
 * most of the width on a phone ($180k, not $180000).
 */
export function compactMoney(value) {
  const n = Number(value) || 0
  const abs = Math.abs(n)
  const sign = n < 0 ? '-' : ''
  const trim = (x) => String(Number(x.toFixed(1)))
  if (abs >= 1e6) return `${sign}$${trim(abs / 1e6)}M`
  if (abs >= 1e3) return `${sign}$${trim(abs / 1e3)}k`
  return `${sign}$${Math.round(abs)}`
}

/**
 * Legend settings that never wrap over the plot: one scrollable row on
 * phones, where several series names do not fit across.
 */
export function responsiveLegend(isMobile, legend) {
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
