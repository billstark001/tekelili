import assert from 'node:assert/strict'
import { test } from 'node:test'
import { index, project, type Items, type View, type Placement } from '../layout.ts'
import { routeScene } from '../routing.ts'

const place = (target: string, x: number, y: number, level = 0): Placement => ({
  type: 'placement',
  target,
  center: [x, y],
  size: [240, 144],
  level,
  primary: true,
})

function fixture() {
  const items: Items = {}
  for (const name of ['a', 'b', 'c', 'd', 'x', 'y', 'z'])
    items[name] = { type: 'abstraction', name, description: '' }
  items.left = place('a', -300, 0)
  items.right = place('b', 300, 0)
  items.reader = place('x', -1200, -130, 1)
  items.viewer = place('y', -1200, 130, 1)
  items.value = place('z', 1200, 0, 1)
  for (const from of ['x', 'y'])
    items[from + 'z'] = { type: 'relation', predicate: '读取', from, to: 'z', description: '' }
  items.direct = { type: 'relation', from: 'a', to: 'b', predicate: '读取', description: '' }
  return items
}

function route(items: Items, level: number) {
  const graph = index(items)
  const view: View = { level, all: true, path: null, root: graph.home, expanded: new Set() }
  const scene = project(graph, view)
  const before = structuredClone(scene)
  const result = routeScene(graph, view, scene)
  assert.deepEqual(scene, before)
  return result
}

test('公共段和相同终点的分支各画一次，保留原始方向及单独的直接关系', () => {
  const items = fixture()
  const { logical, trunks } = route(items, 1)
  assert.equal(logical.length, 3)
  assert.equal(trunks.length, 2)
  assert.equal(trunks.filter((s) => s.arrow).length, 1)
  for (const t of trunks) {
    assert.deepEqual(
      t.lines.map((l) => l.edge.id),
      ['xz', 'yz'],
    )
    assert.ok(t.lines.every((l) => l.edge.from !== 'z'))
    assert.ok(logical.every((r) => !r.stroke.d.includes(t.d)))
  }
  assert.ok(logical.find((l) => l.line.edge.id === 'direct')!.stroke.arrow)
  for (const { line, stroke, full } of logical) {
    if (line.edge.id === 'direct') continue
    assert.equal(stroke.arrow, false)
    assert.equal(stroke.d + trunks.map((t) => t.d).join(''), full)
  }
})

test('无关位置、存储顺序不改变路线；入口处出现新障碍时局部重画', () => {
  const items = fixture()
  const before = route(items, 1).logical.map((r) => r.full)
  items.far = place('c', -5000, 4000, 1)
  assert.deepEqual(
    route(Object.fromEntries(Object.entries(items).reverse()), 1).logical.map((r) => r.full),
    before,
  )
  items.blocker = place('d', 0, 58, 1)
  const result = route(items, 1)
  assert.equal(result.trunks.length, 0)
  assert.equal(result.logical[0].full, before[0])
  assert.ok(result.logical.slice(1).every(({ full }, i) => full !== before[i + 1]))
  for (const { full } of result.logical.slice(1)) {
    const [x, y, u, v, m, n, a, b] = full.slice(1).split(/[, C]/).map(Number)
    for (let i = 0; i <= 100; i++) {
      const t = i / 100,
        s = 1 - t
      const cubic = (p: number, q: number, r: number, o: number) =>
        s ** 3 * p + 3 * s * t * (s * q + t * r) + t ** 3 * o
      assert.ok(Math.abs(cubic(x, u, m, a)) >= 119 || Math.abs(cubic(y, v, n, b) - 58) >= 43)
    }
  }
})

test('极远的空层、原始自环均不生成无效坐标', () => {
  const items = fixture()
  const level = 2 ** 32 - 1
  items.p = place('c', 100, 100, level)
  items.loop = { type: 'relation', from: 'c', to: 'c', predicate: '调用', description: '' }
  const { logical } = route(items, level)
  assert.equal(logical.length, 1)
  assert.equal(logical[0].line.edge.id, 'loop')
  assert.doesNotMatch(logical[0].full, /Infinity|NaN/)
})
