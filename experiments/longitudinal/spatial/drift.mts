// node experiments/longitudinal/spatial/drift.mts target/latexmk-c4/shared.json
// Full map, no selection or viewport clipping. Distances use the coarser level's units.
import { readFileSync } from 'node:fs'
import { trace } from './readability.mts'
import { connector, convert, index, project, type Point, type Row } from '../../../map/layout.ts'

const file = process.argv[2]
if (!file) throw Error('Usage: node drift.mts <graph.json>')
const { current } = JSON.parse(readFileSync(file, 'utf8'))
const graph = index(current.items)
const positions = new Map(graph.positions.map((p) => [p.id, p]))
const round = (x: number) => Math.round(x * 100) / 100
type Route = { a: Row; b: Row; points: Point[]; angle: number }

function routes(level: number, coarse: number) {
  const { shown, lines } = project(graph, {
    level,
    all: true,
    root: graph.home,
    expanded: new Set(),
    path: null,
  })
  const groups = Map.groupBy(lines, ({ a, b }) => JSON.stringify([a.id, b.id].sort()))
  const result = new Map<string, Route | null>()
  for (const group of groups.values()) {
    for (const [i, line] of group.entries()) {
      const { a, b } = line
      const { d } = connector(line, i - (group.length - 1) / 2, shown)
      const points = a.target === b.target ? [] : trace(d, 256).map((p) => convert(p, level, coarse))
      const start = points[0],
        end = points.at(-1)
      const angle = end && (Math.atan2(end[1] - start[1], end[0] - start[0]) * 180) / Math.PI
      for (const { id } of line.members ?? [line.edge]) {
        // Do not choose a convenient copy or measure a loop as a directed chord.
        const skip = result.has(id) || angle == null || start.every((x, j) => x === end![j])
        result.set(id, skip ? null : { a, b, points, angle })
      }
    }
  }
  return result
}

function crossing(points: Point[], axis: number, sign: number, x: number) {
  let y: number | undefined
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1],
      b = points[i],
      s = sign * a[axis],
      t = sign * b[axis]
    if (s > x && t <= x) return // ambiguous crossing
    if (s <= x && x < t) y = a[1 - axis] + ((x - s) / (t - s)) * (b[1 - axis] - a[1 - axis])
  }
  return y
}

function shift(old: Route, next: Route, level: number) {
  // Exclude newly revealed interiors. Use the larger gap between old rectangles.
  const a = positions.get(old.a.id!)!,
    b = positions.get(old.b.id!)!
  const [{ axis, sign, left, right }] = [0, 1]
    .map((axis) => {
      const x = convert(a.center, a.level, level)[axis],
        y = convert(b.center, b.level, level)[axis]
      const sign = Math.sign(y - x) || 1
      const left = sign * x + convert(a.size, a.level, level)[axis] / 2
      const right = sign * y - convert(b.size, b.level, level)[axis] / 2
      return { axis, sign, left, right, gap: right - left }
    })
    .sort((a, b) => b.gap - a.gap)
  const lo = Math.max(left, sign * old.points[0][axis], sign * next.points[0][axis])
  const hi = Math.min(right, sign * old.points.at(-1)![axis], sign * next.points.at(-1)![axis])
  if (hi <= lo) return null
  let sum = 0
  for (let i = 0; i < 25; i++) {
    const x = lo + ((hi - lo) * (i + 0.5)) / 25
    const u = crossing(old.points, axis, sign, x),
      v = crossing(next.points, axis, sign, x)
    if (u == null || v == null) return null
    sum += Math.abs(u - v)
  }
  return round(sum / 25)
}

function stats(values: (number | null)[]) {
  const a = values.filter((n) => n != null).sort((x, y) => x - y),
    n = a.length
  const median = n ? round((a[Math.floor((n - 1) / 2)] + a[Math.floor(n / 2)]) / 2) : null
  return { n, median, p90: a[Math.ceil(n * 0.9) - 1] ?? null, max: a.at(-1) ?? null }
}

function compare(level: number) {
  const before = routes(level, level),
    after = routes(level + 1, level)
  const shared = [...before.keys()].filter((id) => after.has(id))
  const measured = shared.flatMap((id) => {
    const a = before.get(id),
      b = after.get(id)
    if (!a || !b) return []
    const degrees = round(Math.abs(((a.angle - b.angle + 540) % 360) - 180))
    return [{ id, degrees, meanShift: shift(a, b, level) }]
  })
  const turn = stats(measured.map((e) => e.degrees)),
    drift = stats(measured.map((e) => e.meanShift))
  const examples = measured.filter(({ id }) => id === 'e7' || id === 'e9')
  return {
    level,
    shared: shared.length,
    skipped: shared.length - turn.n,
    noGap: turn.n - drift.n,
    turn,
    drift,
    examples,
  }
}

const transitions = graph.levels.filter((l) => graph.levels.includes(l + 1)).map(compare)
console.log(JSON.stringify({ revision: current.revision, transitions }, null, 2))
