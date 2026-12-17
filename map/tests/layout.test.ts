import assert from 'node:assert/strict'
import { test } from 'node:test'
import { index, pathBetween, project, convert, highlights, zoomAt } from '../layout.ts'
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
    ['left', 'right', 'detail'],
  )
  assert.equal(graph.positions.length, 3)
})

test('跨层缩放保持指针锚点，反向微调不切层', () => {
  const camera = { x: -413, y: 71, k: 1.2 }
  const cursor: [number, number] = [185, 307]
  const levels = [0, 1, 2]
  const enter = zoomAt(camera, 0, 2.4, cursor, levels)
  assert.equal(enter.level, 1)
  const start = [(185 - camera.x) / camera.k, (307 - camera.y) / camera.k] as [number, number]
  const [x, y] = convert(start, 0, 1)
  assert.equal(enter.camera.x + enter.camera.k * x, 185)
  assert.equal(enter.camera.y + enter.camera.k * y, 307)
  assert.equal(zoomAt(enter.camera, 1, 0.55, cursor, levels).level, 1)
  const leave = zoomAt(enter.camera, 1, 0.3, cursor, levels)
  assert.deepEqual(leave, { camera, level: 0 })
  assert.equal(zoomAt(camera, 2, 3, cursor, levels).level, 2)
  assert.equal(zoomAt(camera, 0, 3, cursor, [0, 2]).level, 0)
})

test('副位置在原区域展开，切片只高亮实际涵盖命中的位置，不改关系', () => {
  const items = fixture()
  delete items.detail
  items.step = concept('检查边界')
  items.child = place('step', 1200, true, 1)
  items.fine = concept('比较下标')
  items.grandchild = place('fine', 4800, true, 2)
  const before = structuredClone(items)
  const graph = index(items)
  const local = { ...view, root: 'swap', expanded: new Set(['swap']) }
  const fromCopy = project(graph, local, 's2')
  assert.deepEqual(
    fromCopy.lines.map((l) => l.b.id),
    ['s2', 's2'],
  )
  const detail = project(graph, { ...local, level: 1 }, 's2')
  assert.deepEqual(
    detail.regions.map((p) => p.id),
    ['s2'],
  )
  assert.deepEqual(detail.regions[0].center, [1200, 0])
  assert.ok(detail.shown.some((p) => p.id === 'child'))
  assert.deepEqual(highlights(graph, new Set(['fine'])), new Set(['grandchild', 'child', 's2']))
  assert.equal(highlights(graph, new Set()).size, 0)
  assert.equal(pathBetween(graph, 'swap', 'step'), null)
  assert.deepEqual(items, before)
})

test('没有内部细节时保留原卡片，不因相邻区域展开而丢失焦点', () => {
  const items = fixture()
  items.detail = place('quick', -1200, false, 1)
  const graph = index(items)
  const local = project(graph, { ...view, level: 1, root: 'bubble', expanded: new Set(['bubble']) })
  const leaf = local.groups.get('bubble')?.[0]
  assert.equal(leaf?.id, 'right')
  assert.deepEqual(leaf?.center, [2400, 0])
  assert.ok(!local.groups.has('quick'))
})
