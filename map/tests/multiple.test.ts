import assert from 'node:assert/strict'
import { test } from 'node:test'
import { index, project, type Items, type Placement, type View } from '../layout.ts'

const view: View = { level: 0, all: true, expanded: new Set(), root: 'client', path: null }
function fixture(): Items {
  const items: Items = {}
  for (const name of ['client', 'server', 'report', 'state', 'admit']) {
    items[name] = { type: 'abstraction', name, description: '' }
  }
  const place = (target: string, level: number, x: number, primary = true): Placement => ({
    type: 'placement',
    target,
    level,
    center: [x, 0],
    size: [210, 120],
    primary,
  })
  items.left = place('client', 0, -200)
  items.right = place('server', 0, 200)
  items.reader = place('report', 1, -950)
  items.snapshot = place('state', 1, -650, false)
  items.writer = place('admit', 1, 650)
  items.authority = place('state', 1, 950)
  items.read = { type: 'relation', from: 'report', predicate: '读取', to: 'state', description: '回查' }
  items.write = { type: 'relation', from: 'state', predicate: '通知', to: 'admit', description: '' }
  return items
}

test('本地连线及内部原边保留另一端点所在区域的提示，主副位置互换不影响结果', () => {
  const items = fixture()
  for (const flip of [false, true]) {
    ;(items.snapshot as Placement).primary = flip
    ;(items.authority as Placement).primary = !flip
    const before = structuredClone(items)
    const graph = index(items)
    for (const level of [0, 1]) {
      const { multiple, lines, internal, unresolved } = project(graph, { ...view, level })
      assert.deepEqual([...multiple.keys()].sort(), ['read', 'write'])
      assert.deepEqual(
        multiple.get('read')?.map((p) => p.id),
        ['authority'],
      )
      assert.deepEqual(
        multiple.get('write')?.map((p) => p.id),
        ['snapshot'],
      )
      assert.deepEqual(unresolved, [])
      if (level === 0) {
        assert.deepEqual(
          internal.get('left')?.map((e) => e.id),
          ['read'],
        )
        assert.deepEqual(
          internal.get('right')?.map((e) => e.id),
          ['write'],
        )
        assert.deepEqual(lines, [])
      } else {
        assert.deepEqual(
          lines.map((l) => [l.a.id, l.b.id]),
          [
            ['reader', 'snapshot'],
            ['authority', 'writer'],
          ],
        )
      }
    }
    assert.deepEqual(items, before)
  }
})

test('同区副本或两地均可就地展示时不推断交叉连接', () => {
  const items = fixture()
  items.duplicate = { ...(items.snapshot as Placement), center: [-650, 130] }
  items.readerCopy = { ...(items.reader as Placement), center: [650, 130], primary: false }
  const graph = index(items)
  const folded = project(graph, view)
  assert.equal(folded.multiple.has('read'), false)
  assert.equal(folded.multiple.get('write')?.length, 1)
  assert.equal(folded.lines.length, 0)
  const detail = project(graph, { ...view, level: 1 })
  assert.equal(detail.multiple.has('read'), false)
  const local = detail.lines.filter((l) => l.edge.id === 'read')
  assert.equal(local.length, 2)
  for (const { a, b } of local) assert.equal(graph.parents.get(a.id!), graph.parents.get(b.id!))
})

test('副位置缺少可靠归属时保留原边待核实', () => {
  const items = fixture()
  items.overlap = { ...(items.right as Placement), primary: false }
  const { multiple, unresolved, lines } = project(index(items), view)
  assert.equal(multiple.size, 0)
  assert.deepEqual(
    unresolved.map((e) => e.id),
    ['read', 'write'],
  )
  assert.deepEqual(lines, [])
})
