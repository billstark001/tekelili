// node experiments/longitudinal/spatial/readability.mts <graph.json>
// Full layer, no query, labels visible. Count geometric pairs, not pixels or
// user outcomes. Ignore arrowheads, stroke widths, region frames and clipping.
import { routeScene } from '../../../map/routing.ts'
import { readFileSync } from 'node:fs'
import { index, project, type Edge, type Graph, type Point, type Row } from '../../../map/layout.ts'

const distinct = (edges: Edge[]) => new Set(edges.map((edge) => edge.id)).size

type Segment = [Point, Point]
type Box = Pick<Row, 'center' | 'size'>

// Supports both the original connector and the current cubic paths.
export function trace(d: string, samples: number) {
  const points: Point[] = []
  for (const [, cmd, args] of d.matchAll(/([MLCc])([^MLCc]*)/g)) {
    const [x, y, u, v, a, b] = args.trim().split(/[ ,]+/).map(Number)
    if (cmd === 'M' || cmd === 'L') points.push([x, y])
    else {
      const start = points.at(-1)!
      const cubic = (i: number, p: number, q: number, end: number, t: number) => {
        const s = 1 - t
        const origin = cmd === 'c' ? start[i] : 0
        return origin + s ** 3 * (start[i] - origin) + 3 * s * t * (s * p + t * q) + t ** 3 * end
      }
      for (let j = 1; j <= samples; j++)
        points.push([cubic(0, x, u, a, j / samples), cubic(1, y, v, b, j / samples)])
    }
  }
  return points
}

function side([a, b]: Segment, p: Point) {
  return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
}

function crosses(a: Segment, b: Segment) {
  const u = side(a, b[0]),
    v = side(a, b[1])
  // Include a crossing at a subdivision point, exclude collinear runs.
  return u * v <= 0 && (u !== 0 || v !== 0) && side(b, a[0]) * side(b, a[1]) <= 0
}

function overlaps(a: Box, b: Box) {
  return a.center.every((x, i) => 2 * Math.abs(x - b.center[i]) < a.size[i] + b.size[i])
}

// Test the rectangle axes and the segment normal. A simple point sample
// would miss small cards along a long straight link between two bends.
function through(curve: Segment[], { center, size: [w, h] }: Box) {
  const [x, y] = center
  return curve.some((s) => {
    const [[a, b], [c, d]] = s
    return (
      Math.abs(a + c - 2 * x) < w + Math.abs(a - c) &&
      Math.abs(b + d - 2 * y) < h + Math.abs(b - d) &&
      2 * Math.abs(side(s, center)) < Math.abs(a - c) * h + Math.abs(b - d) * w
    )
  })
}

export function audit(graph: Graph, level: number) {
  const view = { level, all: true, root: graph.home, expanded: new Set<string>(), path: null }
  const scene = project(graph, view)
  const { logical, trunks } = routeScene(graph, view, scene)
  const { shown, regions, lines, internal, unresolved, multiple } = scene
  const direct = lines.filter((l) => !l.members).map((l) => l.edge)
  const summary = lines.flatMap((l) => l.members ?? [])
  const inside = [...internal.values()].flat()
  const total = distinct([...direct, ...summary, ...inside, ...unresolved])
  if (total !== graph.relations.length) throw new Error(`Level ${level} lost original edges`)

  // Count logical paths, including the section shared by several branches.
  // The label estimates below precede DOM collision avoidance (see spatial.ts).
  const pieces = new Map<Segment, string>()
  const paths = logical.map(
    ({
      line,
      full: d,
      stroke: {
        mid: [mx, my],
      },
    }) => {
      const { predicate } = line.edge
      const text = predicate.length > 8 ? predicate.slice(0, 7) + '…' : predicate
      const extra = line.members
        ? 6 + (line.members.length > 1 ? `${line.members.length - 1}/${line.members.length}`.length : 2) * 8
        : line.ambiguous
          ? 66
          : 0
      const label: Box = { center: [mx, my], size: [Array.from(text).length * 12 + 18 + extra, 22] }
      const curve = d.split(/(?=M)/).flatMap((piece) => {
        const points = trace(piece, 64)
        return points.slice(1).map((p, i) => {
          const segment: Segment = [points[i], p]
          pieces.set(segment, piece)
          return segment
        })
      })
      const points = curve.flat()
      const xs = points.map((p) => p[0]),
        ys = points.map((p) => p[1])
      const bounds = {
        left: Math.min(...xs),
        right: Math.max(...xs),
        top: Math.min(...ys),
        bottom: Math.max(...ys),
      }
      return { ends: [line.a.id, line.b.id], curve, bounds, label, summary: !!line.members }
    },
  )

  // Counterfactual: change only the summary label box and text around the
  // same center. Keep the routes, visible cards and direct labels fixed.
  function labels(scale: number) {
    const boxes = paths.map(({ label, summary }): Box => {
      const [w, h] = label.size
      return summary ? { center: label.center, size: [w * scale, h * scale] } : label
    })
    let labelPairs = 0,
      labelCardPairs = 0,
      lineLabelPairs = 0
    for (const [i, box] of boxes.entries()) {
      for (const card of shown) if (overlaps(box, card)) labelCardPairs++
      for (const [j, p] of paths.entries()) {
        if (i !== j && through(p.curve, box)) lineLabelPairs++
        if (i < j && overlaps(box, boxes[j])) labelPairs++
      }
    }
    return { labelPairs, labelCardPairs, lineLabelPairs }
  }

  let lineCardPairs = 0,
    lineCrossings = 0
  // Count distinct crossing sites too. Multiple logical routes can share
  // the same ink; the ends of an intentional trunk are junctions.
  const site = (x: number, y: number) => Math.round(x * 10) + ':' + Math.round(y * 10)
  const junctions = new Set<string>()
  for (const { d } of trunks) {
    const points = trace(d, 1)
    for (const p of [points[0], points.at(-1)!]) junctions.add(site(...p))
  }
  const sites = new Set<string>()
  const hits = new Map<Row, number>()
  for (const [i, p] of paths.entries()) {
    for (const card of shown) {
      if (!p.ends.includes(card.id) && through(p.curve, card)) {
        hits.set(card, (hits.get(card) ?? 0) + 1)
        lineCardPairs++
      }
    }
    for (const [j, q] of paths.entries()) {
      if (j >= i) continue
      if (p.ends.some((id) => q.ends.includes(id))) continue
      const a = p.bounds,
        b = q.bounds
      if (a.left > b.right || b.left > a.right || a.top > b.bottom || b.top > a.bottom) continue
      let pair = false
      for (const s of p.curve)
        for (const t of q.curve) {
          if (!crosses(s, t)) continue
          pair = true
          if (pieces.get(s) === pieces.get(t)) continue
          const u = side(t, s[0]),
            v = side(t, s[1])
          if (Math.abs(u - v) < 1e-9) continue
          const pos = (axis: number) => s[0][axis] + ((s[1][axis] - s[0][axis]) * u) / (u - v)
          const key = site(pos(0), pos(1))
          if (!junctions.has(key)) sites.add(key)
        }
      if (pair) lineCrossings++
    }
  }
  const normal = labels(1)
  return {
    level,
    cards: shown.length,
    regions: regions.length,
    lines: lines.length,
    sharedPieces: trunks.length,
    multiple: multiple.size,
    summaryLines: lines.filter((l) => l.members).length,
    originals: {
      total,
      direct: distinct(direct),
      summary: distinct(summary),
      internal: distinct(inside),
      unresolved: distinct(unresolved),
    },
    unresolvedIds: unresolved.map((edge) => edge.id),
    internalByPlace: Object.fromEntries([...internal].map(([key, edges]) => [key, edges.map((e) => e.id)])),
    lineCardPairs,
    cardsCrossed: hits.size,
    lineCrossings,
    crossingSites: sites.size,
    ...normal,
    compact: summary.length ? labels(0.86) : normal,
    mostCrossed: [...hits]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([p, n]) => [p.target, p.id, n]),
  }
}

if (import.meta.main) {
  const path = process.argv[2]
  if (!path) throw new Error('Usage: node readability.mts <graph.json>')
  const { current } = JSON.parse(readFileSync(path, 'utf8'))
  const graph = index(current.items)
  console.log(
    JSON.stringify(
      {
        revision: current.revision,
        concepts: graph.concepts.length,
        relations: graph.relations.length,
        placements: graph.positions.length,
        levels: (graph.levels.length ? graph.levels : [0]).map((level) => audit(graph, level)),
      },
      null,
      2,
    ),
  )
}
