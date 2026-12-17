import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

test('every language has the complete agent desk copy', async () => {
  const source = readFileSync(new URL('../../src/locales/lang/multi-agent.js', import.meta.url), 'utf8')
  const messages = (await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'))).default
  const lists = [...source.matchAll(/^ {2}'[a-z]{2}-[A-Z]{2}': \[(.*)\],?$/gm)].map(match => new Function(`return [${match[1]}]`)()) // eslint-disable-line no-new-func
  assert.equal(Object.keys(messages).length, 11)
  assert.equal(lists.length, 11)
  const count = Object.keys(messages['en-US']).length - 1
  for (const list of lists) assert.equal(list.length, count, list[0])
})
