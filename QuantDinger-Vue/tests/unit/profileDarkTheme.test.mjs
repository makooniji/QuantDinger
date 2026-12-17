import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const profile = fs.readFileSync(path.join(root, 'src/views/profile/index.vue'), 'utf8')
const sharedUi = fs.readFileSync(path.join(root, 'src/styles/qd-ui.less'), 'utf8')

test('profile role badges use theme-aware colors', () => {
  assert.match(profile, /class="profile-role-tag" :color="getRoleColor\(profile\.role\)"/)
  assert.match(profile, /class="profile-page[^"]*\bqd-ui\b/)
  assert.match(sharedUi, /\.ant-tag-red \{[^}]*color: var\(--qd-loss\); background: var\(--qd-loss-soft\)/)
  assert.match(sharedUi, /\.ant-tag-blue \{[^}]*color: var\(--qd-accent-text\); background: var\(--qd-tint\)/)
})
