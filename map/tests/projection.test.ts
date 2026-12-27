import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { index, project, type Items, type Placement, type View } from '../layout.ts'

const seed: Items = JSON.parse(readFileSync(new URL('../tekelili.json', import.meta.url), 'utf8')).current
  .items
const view: View = { all: true, level: 0, expanded: new Set(), root: 'map', path: null }

test('summaries keep built-ins separate from their translated or escaped names', () => {
  const items = structuredClone(seed)
  const edge = items.dispatch
  assert.equal(edge.type, 'relation')
  const keys = ['tkll:contains', '包含', 'text:tkll:contains']
  for (const [i, predicate] of keys.entries()) items['added-' + i] = { ...edge, predicate }
  const graph = index(items)
  for (const level of [0, 1, 2]) {
    const { lines } = project(graph, { ...view, level })
    for (const [i, key] of keys.entries()) {
      const matches = lines.filter(({ edge }) => edge.predicate === key)
      assert.equal(matches.length, 1)
      const { members, edge } = matches[0]
      assert.deepEqual(
        (members ?? [edge]).map((e) => e.id),
        ['added-' + i],
      )
    }
  }
})

test('自举图每个尺度都能还原同一组有向原边，模块不被替换成其内部操作', () => {
  const before = structuredClone(seed)
  const graph = index(seed)
  const ids = graph.relations.map((r) => r.id).sort()
  assert.equal(ids.length, 57)
  for (const [level, totals] of [
    [5, 14, 23, 29],
    [33, 6, 7, 17],
    [57, 0, 0, 0],
  ].entries()) {
    const { lines, internal, unresolved } = project(graph, { ...view, level })
    const direct = lines.filter((l) => !l.members)
    const collapsed = lines.flatMap((l) => l.members ?? [])
    const inside = [...internal.values()].flat()
    assert.deepEqual([direct.length, lines.length - direct.length, collapsed.length, inside.length], totals)
    assert.deepEqual(unresolved, [])
    const all = [...direct.map((l) => l.edge), ...collapsed, ...inside]
    assert.deepEqual(all.map((e) => e.id).sort(), ids)
    for (const { a, b, edge } of direct) assert.deepEqual([a.target, b.target], [edge.from, edge.to])
    for (const { a, b, members } of lines) {
      if (!members) continue
      assert.notEqual(a.id, b.id)
      assert.equal(new Set(members.map((e) => e.predicate)).size, 1)
    }
    if (level === 0) {
      const policy = lines.find(({ a, b }) => a.target === 'display-policy' && b.target === 'map')
      assert.equal(policy?.edge.predicate, '约束')
      assert.deepEqual(
        policy.members?.map((e) => e.to).sort(),
        ['map-commit', 'map-refresh', 'map-undo'],
      )
      const between = lines.filter(({ a, b }) => a.target === 'kernel' && b.target === 'store')
      assert.deepEqual(
        between.map((l) => l.edge.predicate).sort(),
        ['读写', '读取', '调用', '执行', '原子替换'].sort(),
      )
      const inverse = lines.find(
        (l) => l.a.target === 'store' && l.b.target === 'kernel' && l.edge.predicate === '调用',
      )
      assert.deepEqual(
        inverse?.members?.map((e) => e.id),
        ['loadcheck'],
      )
    }
    if (level === 1) {
      assert.deepEqual(
        internal
          .get('pos-write')
          ?.map((e) => e.id)
          .sort(),
        ['apply', 'collect', 'commit', 'finalcheck'],
      )
      assert.deepEqual(
        lines.find((l) => l.a.target === 'write' && l.b.target === 'source')?.members?.map((e) => e.id),
        ['precheck', 'recheck'],
      )
    }
  }
  assert.deepEqual(seed, before)
})

test('位置重叠、缺少上层或完全未放置时，保留原边供查阅', () => {
  for (const mode of ['overlap', 'gap', 'unplaced']) {
    const items = structuredClone(seed)
    if (mode === 'overlap') items.copy = { ...(items['pos-kernel'] as Placement), primary: false }
    if (mode === 'gap') (items['pos-write'] as Placement).center = [5000, 5000]
    if (mode === 'unplaced') delete items['pos-write']
    const { lines, unresolved } = project(index(items), view)
    assert.ok(
      unresolved.some((edge) => edge.id === 'dispatch'),
      mode,
    )
    assert.ok(!lines.some((l) => (l.members ?? [l.edge]).some((e) => e.id === 'dispatch')), mode)
  }
})

test('同域多个副本只画一次，选中的副本优先；原有自环与折叠出的内部关系分开', () => {
  const items = structuredClone(seed)
  const edit = items['pos-edit'] as Placement
  items.another = { ...edit, center: [edit.center[0], edit.center[1] + 100], primary: false }
  items.loop = { type: 'relation', from: 'edit', to: 'edit', predicate: '引用', description: '' }
  const graph = index(items)
  const local = project(graph, { ...view, level: 2 }, 'another')
  for (const id of ['collect', 'loop']) {
    const copies = local.lines.filter((l) => l.edge.id === id)
    assert.equal(copies.length, 1)
    assert.equal(copies[0].a.id, 'another')
  }
  assert.deepEqual(
    local.lines.filter((l) => l.a === l.b).map((l) => l.edge.id),
    ['loop'],
  )
  const folded = project(graph, { ...view, level: 1 })
  assert.ok(!folded.lines.some((l) => l.a === l.b))
  assert.equal(folded.internal.get('pos-write')?.filter((r) => r.id === 'loop').length, 1)
})
