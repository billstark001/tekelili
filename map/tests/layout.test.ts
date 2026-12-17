import assert from 'node:assert/strict'
import { test } from 'node:test'
import { index, pathBetween, project } from '../layout.ts'
import type { Concept, Items, Placement, Relation, View } from '../layout.ts'

const concept = (name: string): Concept => ({ type: 'abstraction', name, description: '' })
const uses = (from: string, to: string): Relation => ({
  type: 'relation',
  from,
  to,
  predicate: '使用',
  description: '',
})
const place = (target: string, x: number, primary = true, level = 0): Placement => ({
  type: 'placement',
  target,
  center: [x, 0],
  size: [198, 86],
  primary,
  level,
})

function fixture(): Items {
  return {
    quick: concept('快速排序'),
    bubble: concept('冒泡排序'),
    swap: concept('交换元素'),
    q: uses('quick', 'swap'),
    b: uses('bubble', 'swap'),
    left: place('quick', -600),
    right: place('bubble', 600),
    s1: place('swap', -300),
    s2: place('swap', 300, false),
    detail: place('quick', 0, false, 1),
  }
}
const view: View = { root: 'quick', all: false, expanded: new Set(), level: 0, path: null }

test('改名同步到两处位置，移除一处不会让两种排序算法产生依赖', () => {
  const items = fixture()
  items.swap = concept('交换两项')
  const graph = index(items)
  const { groups, lines } = project(graph, { ...view, all: true })
  assert.deepEqual(
    groups.get('swap')?.map((p) => p.id),
    ['s1', 's2'],
  )
  const names = groups.get('swap')?.map((p) => graph.concepts.find((c) => c.id === p.target)?.name)
  assert.deepEqual(names, ['交换两项', '交换两项'])
  assert.equal(lines.length, 2)
  assert.deepEqual(new Set(lines.map((l) => l.edge.id)), new Set(['q', 'b']))
  delete items.s2
  const reduced = project(index(items), { ...view, all: true })
  assert.deepEqual(
    reduced.lines.map((l) => [l.a.target, l.b.target]),
    [
      ['quick', 'swap'],
      ['bubble', 'swap'],
    ],
  )
})

test('折叠后隐藏失去连接的展开分支，原图和展开记录保持不变', () => {
  const items = fixture(),
    before = structuredClone(items)
  const graph = index(items),
    expanded = new Set(['quick', 'swap', 'bubble'])
  assert.ok(project(graph, { ...view, expanded }).groups.has('bubble'))
  expanded.delete('swap')
  const collapsed = project(graph, { ...view, expanded })
  assert.deepEqual(new Set(collapsed.groups.keys()), new Set(['quick', 'swap']))
  assert.deepEqual(expanded, new Set(['quick', 'bubble']))
  assert.deepEqual(items, before)
})

test('未放置的概念仍可反向查找，箭头方向和各层的已保存位置保持不变', () => {
  const items = fixture()
  delete items.s1
  delete items.s2
  const graph = index(items)
  const path = pathBetween(graph, 'quick', 'bubble')
  assert.deepEqual(path, { nodes: ['quick', 'swap', 'bubble'], edges: ['q', 'b'] })
  const local = project(graph, { ...view, path })
  assert.equal(local.groups.get('swap')?.[0]?.id, null)
  assert.deepEqual(
    local.lines.map((l) => l.b.target),
    ['swap', 'swap'],
  )
  assert.equal(project(graph, { ...view, all: true }).groups.has('swap'), false)
  const detail = project(graph, { ...view, all: true, level: 1 })
  assert.deepEqual(
    detail.shown.map((p) => p.id),
    ['detail'],
  )
  assert.equal(graph.positions.length, 3)
})
