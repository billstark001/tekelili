import assert from 'node:assert/strict'
import { test } from 'node:test'
import { arrangeLabels, labelPositions, samplePiece, slide } from '../labels.ts'
import type { Line, Row } from '../layout.ts'
import type { Stroke } from '../routing.ts'

const box = (x = 0, y = 0, w = 56, h = 22) => ({ x, y, w, h })
const horizontal = Array.from({ length: 17 }, (_, i) => ({ x: (i - 8) * 24, y: 0 }))
const vertical = horizontal.map(({ x }) => ({ x: 0, y: x }))

test('samples follow arc length on a cubic with nonuniform speed', () => {
  const points = samplePiece([
    [0, 0],
    [0, 200],
    [200, 200],
    [200, 0],
  ])
  assert.equal(points.length, 17)
  for (const [i, p] of points.entries()) {
    // On this curve y = 600t(1-t) and the integrated speed is a cubic.
    let lo = 0,
      hi = 1
    for (let n = 0; n < 40; n++) {
      const t = (lo + hi) / 2
      if (600 * (t - t * t) + 400 * t ** 3 < i * 25) lo = t
      else hi = t
    }
    const x = 200 * lo * lo * (3 - 2 * lo),
      y = 600 * lo * (1 - lo)
    assert.ok(Math.hypot(p.x - x, p.y - y) < 0.05)
  }
})

test('long detours sample across cubic joins and tolerate zero-length stems', () => {
  const points = samplePiece([
    [0, 0],
    [0, 0],
    [0, 80],
    [0, 80],
    [0, 80],
    [0, 80],
    [0, 80],
    [0, 80],
    [560, 80],
    [560, 80],
  ])
  assert.equal(points.length, 49)
  assert.deepEqual(points[6], { x: 0, y: 80 })
  assert.deepEqual(points[12], { x: 80, y: 80 })
  assert.deepEqual(points[48], { x: 560, y: 80 })
  const collapsed = samplePiece([
    [2, -5],
    [2, -5],
    [2, -5],
    [2, -5],
  ])
  assert.ok(collapsed.every((p) => p.x === 2 && p.y === -5))
})

test('negative-coordinate neighbors include tall cards and pinned labels across bands', () => {
  const labels = [
    { box: box(0, -1), paths: [horizontal] },
    { box: box(), paths: [horizontal] },
  ]
  const [first, second] = labelPositions(labels, [box(-48, -45, 64, 78)], [], [box(0, -1)])
  assert.equal(first.y, -1)
  assert.ok(second.x > 56 && second.y === 0)
})

test('path strips include nearby warning corners and long crossings regardless of distant lines', () => {
  const path = horizontal.map(({ x }) => ({ x, y: -12 }))
  const labels = [{ box: box(0, -12, 112, 44), paths: [path] }]
  const distant = Array.from({ length: 80 }, (_, i) => [
    { x: 900, y: (i - 40) * 128 },
    { x: 910, y: (i - 40) * 128 },
  ])
  for (const trunk of [
    [
      { x: 0, y: 8 },
      { x: 0, y: 70 },
    ],
    [
      { x: 0, y: -5000 },
      { x: 0, y: 5000 },
    ],
  ]) {
    const expected = labelPositions(labels, [], [trunk])
    assert.notEqual(expected[0].x, 0)
    assert.deepEqual(labelPositions(labels, [], [...distant, trunk]), expected)
  }
})

test('labels exclude trunks, reserve warning space and return unscaled hint dimensions', () => {
  const a: Row = { id: 'a', target: 'a', center: [-100, 0], size: [20, 22] }
  const b: Row = { id: 'b', target: 'b', center: [300, 0], size: [20, 22] }
  const line: Line = {
    a,
    b,
    edge: { type: 'relation', id: 'ab', from: 'a', to: 'b', predicate: 'x', description: '' },
  }
  const trunk: Stroke = {
    lines: [line, line],
    arrow: false,
    d: '',
    pieces: [
      [
        [0, 20],
        [0, 20],
        [0, 80],
        [0, 80],
      ],
    ],
    mid: [0, 20],
  }
  const branch: Stroke = {
    ...trunk,
    lines: [{ ...line, ambiguous: true }],
    pieces: [
      [
        [-192, 0],
        [-192, 0],
        [192, 0],
        [192, 0],
      ],
    ],
    mid: [0, 0],
  }
  const routes = [trunk, branch]
  assert.deepEqual(arrangeLabels([a, b], routes, [56]), [box(96, 0)])
  assert.deepEqual(arrangeLabels([a, b], [trunk, { ...branch, lines: [line] }], [56]), [box()])
})

test('直连与汇总沿原线错开，避开无关线和卡片，重绘保持投影', () => {
  const routes = [
    { box: box(), paths: [horizontal] },
    { box: box(), paths: [vertical] },
  ]
  const cards = [box(-70, 0, 78, 54)]
  const before = structuredClone({ routes, cards })
  const chosen = labelPositions(routes, cards)
  assert.equal(chosen[0].y, 0)
  assert.ok(chosen[0].x > 30)
  assert.equal(chosen[1].x, 0)
  assert.ok(Math.abs(chosen[1].y) > 12)
  assert.deepEqual(labelPositions(routes, cards), chosen)
  assert.deepEqual({ routes, cards }, before)
})

test('不连续的分支不跨间隔挡住标签，长共享段可避开', () => {
  const labels = [{ box: box(), paths: [horizontal] }]
  assert.deepEqual(labelPositions(labels, [], [vertical.slice(0, 5), vertical.slice(12)]), [box()])
  const [chosen] = labelPositions(labels, [], [[vertical[0], vertical.at(-1)!]])
  assert.ok(Math.abs(chosen.x) > 30)
  assert.equal(chosen.y, 0)
})

test('a translation only repositions labels whose measured bounds changed', () => {
  const fixed = box(-40, 0)
  const changed = box(0, 0, 110)
  const routes = [
    { box: box(), paths: [horizontal] },
    { box: changed, paths: [horizontal] },
  ]
  const [first, second] = labelPositions(routes, [], [], [fixed, box(20, 0)])
  assert.equal(first, fixed)
  assert.equal(second.w, changed.w)
  assert.ok(Math.abs(second.x - fixed.x) > (fixed.w + changed.w) / 2)
})

test('标签宽于整段可用路线时，仍让中心避开其它边的透明点击区', () => {
  const short = horizontal.map(({ x, y }) => ({ x: x / 6, y }))
  const [chosen] = labelPositions([{ box: box(), paths: [short] }], [], [vertical])
  assert.ok(Math.abs(chosen.x) > 10 && Math.abs(chosen.x) < chosen.w / 2)
})

test('屏外提示沿边缘寻找最近可用间隔，同时避开其它提示和控件', () => {
  const view = box(300, 240, 600, 480)
  const hint = box(60, 240, 100, 30)
  const card = box(40, 240, 80, 80)
  const tools = box(300, 170, 600, 40)
  assert.equal(slide(hint, true, view, [card, tools]), 60)
  const top = box(300, 25, 120, 30)
  assert.equal(slide(top, false, view, [box(310, 15, 90, 25)]), -100)
  assert.equal(slide(top, false, view, [card, tools]), 0)
  const shift = slide(hint, true, view, [view])
  assert.ok(Math.abs(shift) + hint.h / 2 <= view.h / 2)
})
