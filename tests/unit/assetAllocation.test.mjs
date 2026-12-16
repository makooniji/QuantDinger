import test from 'node:test'
import assert from 'node:assert/strict'
import { allocationSlices, categoryColor } from '../../src/views/asset-overview/allocation.mjs'

test('allocation preserves small weights and matches holding colors independently of order', () => {
  const rows = ['Cash', 'HKStock', 'Crypto', 'USStock'].map((name, i) => ({ name, gross: [9748, 104, 87, 61][i] }))
  const items = allocationSlices(rows, true)
  assert.deepEqual(items.map(item => item.weight), rows.map(row => row.gross / 10000))
  assert.equal(new Set(items.map(item => item.color)).size, 4)
  for (const item of allocationSlices(rows.reverse(), true)) assert.equal(item.color, categoryColor(item.name))
})

test('empty groups have no slices and a single holding fills the bar', () => {
  assert.deepEqual(allocationSlices([{ gross: 0 }], false), [])
  const [only] = allocationSlices([{ name: 'USD', gross: 1 }], false)
  assert.equal(only.weight, 1)
})
