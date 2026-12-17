import assert from 'node:assert/strict'
import { test } from 'node:test'
import { outsideGroups, type Line, type Row } from '../layout.ts'

const card = (target: string, x: number, y: number): Row => ({
  target,
  id: target,
  center: [x, y],
  size: [20, 10],
})
const line = (id: string, a: Row, b: Row): Line => ({
  edge: { id, type: 'relation', from: a.target, to: b.target, predicate: '调用', description: '' },
  a,
  b,
})
const camera = { x: 200, y: 100, k: 2 }
const groups = (lines: Line[]) => outsideGroups(lines, camera, 400, 200)
const hub = card('hub', 0, 0)
const left = card('left', -150, 0)
const right = card('right', 150, 0)

test('按视口四边合并外部提示，保留原始方向，角落只提示一次', () => {
  const lines = [
    line('a', left, hub),
    line('b', hub, right),
    line('c', hub, card('top', 150, -120)),
    line('d', card('bottom', 0, 100), hub),
    line('e', right, hub),
  ]
  assert.deepEqual(
    groups(lines).map(({ side, entries }) => [
      side,
      ...entries.map(({ outside, dir }) => [outside.target, dir]),
    ]),
    [
      ['left', ['left', 'in']],
      ['right', ['right', 'out'], ['right', 'in']],
      ['top', ['top', 'out']],
      ['bottom', ['bottom', 'in']],
    ],
  )
})

test('只提示一端可见的连线，部分露出的卡片算可见，包围整个视口的框不算', () => {
  const partial = card('partial', -105, 0)
  const frame: Row = { ...hub, size: [400, 200] }
  const link = line('one', partial, right)
  const hidden = [line('both', hub, partial), line('neither', left, right), line('frame', frame, right)]
  assert.deepEqual(groups(hidden), [])
  assert.deepEqual(groups([link]), [{ side: 'right', entries: [{ line: link, outside: right, dir: 'out' }] }])
  assert.deepEqual(outsideGroups([link], { ...camera, k: 1 }, 400, 200), [])
})

test('同侧同向同一外部概念按原边去重，不改动汇总线', () => {
  const first = line('a', hub, right)
  const copy = line('a', hub, { ...right, id: 'copy' })
  const next = line('b', hub, right)
  const summary = { ...first, members: [first.edge, next.edge] }
  const lines = [first, copy, summary]
  const before = structuredClone(lines)
  const result = groups(lines)
  assert.equal(result.length, 1)
  assert.deepEqual(
    result[0].entries.map(({ line }) => line.edge.id),
    ['a', 'b'],
  )
  assert.deepEqual(result[0].entries[1].line.members, [next.edge])
  assert.deepEqual(lines, before)
})
