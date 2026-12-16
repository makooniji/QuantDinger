import assert from 'node:assert/strict'
import fs from 'node:fs'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const componentPath = fileURLToPath(
  new URL('../../src/components/Watchlist/AddWatchlistModal.vue', import.meta.url)
)
const source = fs.readFileSync(componentPath, 'utf8')

test('logical-asset search results have complete dark theme coverage', () => {
  assert.match(source, /wrap-class-name="qd-ui watchlist-asset-modal"/)
  assert.ok(!source.includes('initialExchange'))
  assert.ok(!source.includes('initialMarketType'))
})

test('selected add-symbol result is outlined with the accent token in both themes', () => {
  assert.match(
    source,
    /\.watchlist-result\.selected[^{]*\{ border-color: var\(--qd-accent\); outline: 2px solid var\(--qd-accent\)/
  )
})
