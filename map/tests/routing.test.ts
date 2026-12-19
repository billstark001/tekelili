import assert from 'node:assert/strict'
import { test } from 'node:test'
import { index, project, type Items, type View, type Placement } from '../layout.ts'
import { dragPath, routeScene } from '../routing.ts'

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
  return renderLevel(graph, level)
}

function renderLevel(graph: ReturnType<typeof index>, level: number, preferred?: string) {
  const view: View = { level, all: true, path: null, root: graph.home, expanded: new Set() }
  const scene = project(graph, view, preferred)
  const before = structuredClone(scene)
  const result = routeScene(graph, view, scene, preferred)
  assert.deepEqual(scene, before)
  return result
}

test('stepping in matches a direct jump across edits, local views and temporary displacements', () => {
  const items = fixture()
  const expected = route(items, 1)
  const graph = index(items)
  renderLevel(graph, 0)
  assert.deepEqual(renderLevel(graph, 1), expected)

  const local: View = { level: 0, all: false, root: 'a', expanded: new Set(['a']), path: null }
  routeScene(graph, local, project(graph, local))
  assert.deepEqual(renderLevel(graph, 1), expected)

  const full = { ...local, all: true }
  const temporary = project(graph, full)
  temporary.shown[0].center[0] += 40
  routeScene(graph, full, temporary)
  assert.deepEqual(renderLevel(graph, 1), expected)

  items.left = place('a', -260, 0)
  const edited = route(items, 1)
  assert.notDeepEqual(edited, expected)
  renderLevel(graph, 0)
  assert.deepEqual(renderLevel(index(items), 1), edited)
})

test('another preferred copy changes the parent corridor even when endpoint IDs survive', () => {
  const items = fixture()
  items.copy = { ...place('a', 0, -170), primary: false }
  const graph = index(items)
  renderLevel(graph, 0, 'left')
  const original = renderLevel(graph, 1, 'left')
  const alternate = renderLevel(graph, 1, 'copy')
  assert.notEqual(alternate.logical[1].full, original.logical[1].full)
  assert.deepEqual(alternate, renderLevel(index(items), 1, 'copy'))
})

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

test('dragging a shared target moves its terminal branch but leaves the common corridor alone', () => {
  const { logical, trunks } = route(fixture(), 1)
  const { line, stroke } = logical.find((l) => l.line.edge.id === 'xz')!
  const branch = trunks.find((t) => t.arrow)!
  const corridor = trunks.find((t) => !t.arrow)!
  const before = structuredClone(branch)
  const [p, q, c, d] = branch.pieces[0]
  assert.equal(
    dragPath(branch, line.b, [11, -8]),
    `M${p}C${q} ${c[0] + 11},${c[1] - 8} ${d[0] + 11},${d[1] - 8}`,
  )
  assert.equal(dragPath(branch, line.b, [0, 0]), branch.d)
  assert.equal(dragPath(stroke, line.b, [11, -8]), null)
  assert.equal(dragPath(corridor, line.b, [11, -8]), null)
  assert.deepEqual(branch, before)
})

test('a branch preview preserves subpath gaps, other appearances and endpoint tangents', () => {
  const items = fixture()
  items.value = place('z', 1200, -130, 1)
  items.peer = place('d', 1200, 130, 1)
  items.yz = { type: 'relation', predicate: '读取', from: 'y', to: 'd', description: '' }
  const { logical } = route(items, 1)
  const { line, stroke } = logical.find((l) => l.line.edge.id === 'xz')!
  assert.equal(stroke.pieces.length, 2)
  const [p, q, c, d] = stroke.pieces[0]
  const tail = stroke.d.slice(stroke.d.lastIndexOf('M'))
  assert.equal(
    dragPath(stroke, line.a, [-13, 4]),
    `M${p[0] - 13},${p[1] + 4}C${q[0] - 13},${q[1] + 4} ${c} ${d}${tail}`,
  )
  assert.equal(dragPath(stroke, { ...line.a, id: 'copy' }, [-13, 4]), null)
})

test('the route broad phase keeps clearance even between samples of a long segment', () => {
  const items = fixture()
  items.left = place('a', -10000, 0)
  items.right = place('b', 10000, 0)
  items.blocker = place('c', 3200, 50)
  const direct = () => route(items, 0).logical.find((r) => r.line.edge.id === 'direct')!.stroke
  // Card half-height 43, stroke clearance 6. The near miss needs no detour.
  assert.equal(direct().pieces[0].length, 4)
  items.blocker = place('c', 3200, 48)
  assert.equal(direct().pieces[0].length, 10)
})

test('a short branch from a shared boundary enters the target without turning back', () => {
  const items: Items = {}
  for (const name of ['rule', 'map', 'submit', 'refresh'])
    items[name] = { type: 'abstraction', name, description: '' }
  items.top = { ...place('rule', 0, -332), size: [238, 86] }
  items.area = { ...place('map', 0, -150), size: [242, 164] }
  items.right = { ...place('submit', 155, -840, 1), size: [198, 86] }
  items.left = { ...place('refresh', -155, -840, 1), size: [198, 86] }
  for (const to of ['submit', 'refresh'])
    items['rule-' + to] = { type: 'relation', from: 'rule', to, predicate: '约束', description: '' }
  const { logical } = route(items, 1)
  assert.equal(logical.length, 2)
  for (const { stroke, line } of logical) {
    assert.ok(stroke.arrow)
    // SVG orients the marker along the tangent from the final control point.
    const [, , cx, cy, x, y] = stroke.d.split('C').at(-1)!.split(/[, ]/).map(Number)
    assert.equal(y, line.b.center[1] - line.b.size[1] / 2)
    assert.equal(cx, x)
    assert.ok(cy < y)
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
  const { line, stroke } = logical[0]
  const moved = stroke.d.replace(/(-?\d+),(-?\d+)/g, (_, x, y) => `${Number(x) + 2},${Number(y) + 3}`)
  assert.equal(dragPath(stroke, line.a, [2, 3]), moved)
})
