import { add } from './analytics.mjs'

// Each holding type keeps one colour. Values live in src/styles/tokens.css.
const palette = {
  USStock: 'var(--qd-series-1)',
  Crypto: 'var(--qd-series-2)',
  Fund: 'var(--qd-series-3)',
  HKStock: 'var(--qd-series-4)',
  CNStock: 'var(--qd-series-5)',
  contracts: 'var(--qd-series-6)',
  Futures: 'var(--qd-series-7)',
  Forex: 'var(--qd-series-8)',
  Cash: 'var(--qd-series-9)',
  Other: 'var(--qd-series-10)'
}
const series = Object.values(palette)

export function categoryColor (type) {
  return palette[type] || palette.Other
}

export function allocationSlices (rows, byCategory) {
  const items = rows.filter(row => row.gross > 0)
  const total = add(items, 'gross')
  return items.map((row, index) => ({
    ...row,
    color: byCategory ? categoryColor(row.name) : series[index % series.length],
    weight: row.gross / total
  }))
}
