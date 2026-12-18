// node experiments/longitudinal/spatial/swaps.mts target/latexmk-c4/shared.json
// Dry run. Visit modules and equal-size slot pairs in ID order, one pass.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { index, type Items, type Placement } from '../../../map/layout.ts'
import { audit } from './readability.mts'

const path = process.argv[2]
if (!path) throw new Error('Usage: node swaps.mts <shared.json>')
const { current } = JSON.parse(readFileSync(path, 'utf8'))
const start = index(current.items)
const modules = Map.groupBy(
  start.positions.filter((p) => p.level === 2),
  (p) => start.parents.get(p.id)?.id,
)
assert.ok(modules.size && !modules.has(undefined), 'Each L2 slot must have one L1 owner')

function metrics(items: Items) {
  const { lineCardPairs, lineCrossings, labelPairs, labelCardPairs, lineLabelPairs } = audit(index(items), 2)
  return { lineCardPairs, lineCrossings, labelPairs, labelCardPairs, lineLabelPairs }
}

let items: Items = current.items
const before = metrics(items)
let after = before,
  candidates = 0,
  displacement = 0,
  maxMove = 0
const pairs: string[][] = []
for (const owner of [...modules.keys()].sort()) {
  const slots = modules
    .get(owner)!
    .map((p) => p.id)
    .sort()
  let best = 0
  let winner: { a: string; b: string; trial: Items; result: typeof before; distance: number } | undefined
  for (const [i, a] of slots.entries()) {
    for (const b of slots.slice(i + 1)) {
      const left = items[a] as Placement,
        right = items[b] as Placement
      if (left.size.some((v, k) => v !== right.size[k])) continue
      const trial = {
        ...items,
        [a]: { ...left, center: right.center },
        [b]: { ...right, center: left.center },
      }
      candidates++
      const result = metrics(trial)
      const reductions = Object.entries(after).map(([key, n]) => n - result[key as keyof typeof after])
      if (reductions.some((n) => n < 0)) continue
      // Charge one conflict per pair moved by one C4 row (192 units each).
      const distance = Math.hypot(left.center[0] - right.center[0], left.center[1] - right.center[1])
      const gain = reductions.reduce((a, b) => a + b) - distance / 192
      if (gain > best) {
        best = gain
        winner = { a, b, trial, result, distance }
      }
    }
  }
  if (!winner) continue
  items = winner.trial
  after = winner.result
  pairs.push([winner.a, winner.b])
  displacement += 2 * winner.distance
  maxMove = Math.max(maxMove, winner.distance)
}
const end = index(items)
for (const p of end.positions) assert.equal(end.parents.get(p.id)?.id, start.parents.get(p.id)?.id)
for (const level of [0, 1]) assert.deepEqual(audit(end, level), audit(start, level))
console.log(
  JSON.stringify(
    {
      baseRevision: current.revision,
      modules: modules.size,
      candidates,
      pairs,
      displacement,
      maxMove,
      before,
      after,
    },
    null,
    2,
  ),
)
