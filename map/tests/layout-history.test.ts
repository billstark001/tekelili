import test from 'node:test'
import assert from 'node:assert/strict'
import { LayoutHistory } from '../layout-history.ts'
import type { Placement } from '../layout.ts'

const place = (x: number, primary = true): Placement => ({
  type: 'placement',
  target: 'swap',
  primary,
  level: 0,
  center: [x, 0],
  size: [198, 86],
})

test('deletion and promotion are one local step, including the original placement order', () => {
  const base = { left: place(0), right: place(1, false) }
  const original = structuredClone(base)
  const draft = new LayoutHistory(base)
  draft.edit([['left', null], ['right', place(1)]], true)
  assert.deepEqual(draft.operations, [
    { op: 'delete', id: 'left' },
    { op: 'update', id: 'right', item: place(1) },
  ])
  draft.step('undo')
  assert.deepEqual(draft.operations, [])
  assert.deepEqual(Object.keys(draft.items), ['left', 'right'])
  draft.step('redo')
  assert.deepEqual(draft.items.right, place(1))
  assert.equal(Object.hasOwn(draft.items, 'left'), false)
  assert.deepEqual(base, original)
})

test('no-op edits preserve redo, a new branch drops it and cancelled placements leave no operation', () => {
  const draft = new LayoutHistory({})
  draft.edit([['a', place(0)]], true)
  draft.edit([['a', place(2)]], false)
  assert.deepEqual(draft.operations, [{ op: 'create', id: 'a', item: place(2) }])
  assert.equal(draft.step('undo')?.refit, false)
  draft.edit([['a', place(0)]], true)
  assert.equal(draft.available.redo, true)
  draft.edit([['a', null]], true)
  assert.deepEqual(draft.available, { undo: true, redo: false })
  assert.deepEqual(draft.operations, [])
  assert.equal(draft.step('redo'), undefined)
  draft.step('undo')
  assert.deepEqual(draft.items.a, place(0))
})

test('bounded history retains earlier edits in the save batch', () => {
  const draft = new LayoutHistory({ a: place(0) })
  for (let i = 1; i <= 66; i++) draft.edit([['a', place(i)]], false)
  for (let i = 0; i < 64; i++) assert.ok(draft.step('undo'))
  assert.equal(draft.step('undo'), undefined)
  assert.deepEqual(draft.operations, [{ op: 'update', id: 'a', item: place(2) }])
  for (let i = 0; i < 64; i++) assert.ok(draft.step('redo'))
  assert.deepEqual(draft.items.a, place(66))
})
