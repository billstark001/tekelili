// Routes, including their shared pieces, live only for one projection. Construct
// coarser levels first so a direct jump and a wheel zoom give identical results.
import {
  project,
  ratio,
  maxVisibleGap,
  type Graph,
  type View,
  type Line,
  type Point,
  type Row,
} from './layout.ts'

type Scene = ReturnType<typeof project>
// Each piece is one or more connected cubics (start, control, control, end, ...).
type Piece = Point[]
function bounds(points: Point[]) {
  const xs = points.map((p) => p[0]),
    ys = points.map((p) => p[1])
  return {
    points,
    left: Math.min(...xs),
    right: Math.max(...xs),
    top: Math.min(...ys),
    bottom: Math.max(...ys),
  }
}
type Trail = ReturnType<typeof bounds>
type Route = { line: Line; core: Piece[] }
export type Stroke = { lines: Line[]; d: string; arrow: boolean; mid: Point }
const first = (p: Piece) => p[0]
const last = (p: Piece) => p[p.length - 1]
const same = (a: Point, b: Point) => a[0] === b[0] && a[1] === b[1]
function path(piece: Piece) {
  let d = 'M' + first(piece)
  for (let i = 1; i < piece.length; i += 3) d += 'C' + piece[i] + ' ' + piece[i + 1] + ' ' + piece[i + 2]
  return d
}
const distance = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1])
function sample(p: Piece) {
  const points = [first(p)]
  for (let i = 0; i + 3 < p.length; i += 3) {
    for (let step = 1; step <= 12; step++) {
      const t = step / 12,
        s = 1 - t
      const axis = (j: number) =>
        s ** 3 * p[i][j] + 3 * s * t * (s * p[i + 1][j] + t * p[i + 2][j]) + t ** 3 * p[i + 3][j]
      points.push([axis(0), axis(1)])
    }
  }
  return points
}

// Segment/rectangle separating axes. Test whole intervals to catch even a
// thin card on a long connector, leaving a little clearance for the stroke.
function blocked(points: Point[], row: Row) {
  const [x, y] = row.center,
    w = row.size[0] + 12,
    h = row.size[1] + 12
  for (let i = 1; i < points.length; i++) {
    const [a, b] = points[i - 1],
      [c, d] = points[i]
    if (
      Math.abs(a + c - 2 * x) < w + Math.abs(c - a) &&
      Math.abs(b + d - 2 * y) < h + Math.abs(d - b) &&
      2 * Math.abs((c - a) * (y - b) - (d - b) * (x - a)) < Math.abs(c - a) * h + Math.abs(d - b) * w
    )
      return true
  }
  return false
}

function port(r: Row, other: Row, axis: number, offset: number) {
  const j = 1 - axis,
    c: Point = [...r.center]
  const limit = Math.max(0, r.size[j] / 2 - 14)
  const shift = (other.center[j] - c[j]) * 0.2 + offset * (axis ? 44 : 20)
  c[j] += Math.min(limit, Math.max(-limit, shift))
  c[axis] += ((Math.sign(other.center[axis] - c[axis]) || 1) * r.size[axis]) / 2
  return c
}

// Only count actual crossings. Meeting at a shared portal is intentional.
function side(a: Point, b: Point, c: Point) {
  return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
}
function intersects(points: Point[], other: Point[]) {
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1],
      b = points[i]
    for (let j = 1; j < other.length; j++) {
      const c = other[j - 1],
        d = other[j]
      if (side(a, b, c) > 0 !== side(a, b, d) > 0 && side(c, d, a) > 0 !== side(c, d, b) > 0) return true
    }
  }
  return false
}

function connect(a: Row, b: Row, lane: number, cards: Row[], used: Trail[]) {
  if (a === b) {
    const [x, y] = a.center,
      top = y - a.size[1] / 2
    return [
      [x - 18, top],
      [x - 93, top - 75],
      [x + 93, top - 75],
      [x + 18, top - 4],
    ] as Piece
  }
  const dx = Math.abs(b.center[0] - a.center[0]),
    dy = Math.abs(b.center[1] - a.center[1])
  const gapX = dx - (a.size[0] + b.size[0]) / 2,
    gapY = dy - (a.size[1] + b.size[1]) / 2
  const i = gapX > 0 && (dx >= 2 * dy || gapY <= 10) ? 0 : 1,
    j = 1 - i
  const pt = (x: number, y: number): Point => (i ? [y, x] : [x, y])
  function free(r: Row, other: Row) {
    const p = port(r, other, i, lane)
    if (r.size[j] < 50) return p
    for (const delta of [0, 16, -16, 32, -32]) {
      const y = p[j] + delta
      if (Math.abs(y - r.center[j]) > r.size[j] / 2 - 14) continue
      const occupied = (x: Point) => x[i] === p[i] && Math.abs(x[j] - y) < 1
      if (!used.some(({ points }) => occupied(first(points)) || occupied(last(points)))) {
        p[j] = y
        break
      }
    }
    return p
  }
  const p = free(a, b),
    q = free(b, a)
  const mid = (p[i] + q[i]) / 2
  // Only parallel lanes need an offset. On a lone branch the last control
  // point must line up with the port, since SVG uses that tangent for the arrow.
  const bend = lane
    ? ((lane * (i ? 82 : 29) + (a.center[j] + b.center[j] - p[j] - q[j]) / 2) * 4) / 3
    : 0
  // Give the arrow a longer straight approach when most of the travel is sideways.
  const approach = !lane && Math.abs(q[j] - p[j]) > Math.abs(q[i] - p[i]) ? p[i] : mid
  const direct = [p, pt(mid, p[j] + bend), pt(approach, q[j] + bend), q]
  const obstacles = cards.filter((r) => r !== a && r !== b)
  let best = direct,
    points = sample(direct)
  const hits = obstacles.filter((r) => blocked(points, r))
  let count = hits.length
  const crossings = (line: Point[]) => {
    const b = bounds(line)
    return used.filter(
      (r) =>
        r.left <= b.right &&
        r.right >= b.left &&
        r.top <= b.bottom &&
        r.bottom >= b.top &&
        !same(first(r.points), p) &&
        !same(last(r.points), q) &&
        intersects(line, r.points),
    ).length
  }
  let cost = crossings(points)
  function tryPath(candidate: Piece, detour: number) {
    const line = sample(candidate)
    const n = obstacles.filter((r) => blocked(line, r)).length
    if (n > count) return
    const penalty = crossings(line) + detour
    if (n < count || penalty < cost) {
      best = candidate
      points = line
      count = n
      cost = penalty
    }
  }
  // Only adjust a conflicting segment. Keep both ports, prefer a gentle
  // bend, then try short detours just outside the obstructing rectangles.
  if (count || (cost && !lane)) {
    for (const fraction of [0.14, 0.86]) {
      const x = p[i] + fraction * (q[i] - p[i])
      tryPath([p, pt(x, p[j]), pt(x, q[j]), q], 0.15)
    }
    const candidates = new Set<number>()
    for (const r of hits) {
      for (const side of [-1, 1])
        for (const margin of [24, 42]) candidates.add(r.center[j] + side * (r.size[j] / 2 + margin))
    }
    for (const via of candidates) {
      const delta = Math.sign(q[i] - p[i]) * Math.min(42, Math.abs(q[i] - p[i]) / 4)
      const left = pt(p[i] + delta, via),
        right = pt(q[i] - delta, via)
      tryPath(
        [p, pt(left[i], p[j]), pt(p[i], via), left, left, right, right, pt(q[i], via), pt(right[i], q[j]), q],
        0.4 + (distance(p, left) + distance(right, q)) / Math.max(128, distance(p, q) * 0.4),
      )
    }
  }
  used.push(bounds(points))
  return best
}

// Short stems connect a collapsed card to its reserved boundary. Opening the
// card replaces only the stem, keeping the external curve and its tangent.
function stem(stems: Map<Point, Piece>, row: Row, boundary: Point, incoming: boolean): Piece[] {
  const p: Point = [...row.center]
  for (const i of [0, 1]) p[i] += Math.max(-row.size[i] / 2, Math.min(row.size[i] / 2, boundary[i] - p[i]))
  if (same(p, boundary)) return []
  if (!stems.has(boundary))
    stems.set(boundary, incoming ? [boundary, boundary, p, p] : [p, p, boundary, boundary])
  return [stems.get(boundary)!]
}

function routeLevel(graph: Graph, scene: Scene, coarser: Route[]) {
  const old = new Map<string, Route[]>()
  for (const route of coarser)
    for (const edge of route.line.members ?? [route.line.edge]) {
      const list = old.get(edge.id) ?? []
      list.push(route)
      old.set(edge.id, list)
    }
  const scaled = new Map<Piece, Piece>()
  function expand(piece: Piece) {
    if (!scaled.has(piece))
      scaled.set(
        piece,
        piece.map(([x, y]) => [x * ratio, y * ratio]),
      )
    return scaled.get(piece)!
  }
  const frames = new Set(scene.regions.map((r) => r.id))
  const cards = scene.shown.map((row) => {
    if (!row.id || !graph.children.has(row.id)) return row
    const placement = graph.items[row.id]
    if (placement.type !== 'placement') return row
    const [w, h] = placement.size
    return { ...row, size: [Math.max(w, row.size[0]), Math.max(h, row.size[1])] as Point }
  })
  const boxes = new Map(scene.shown.map((r, i) => [r, cards[i]]))
  const within = (row: Row, parent: Row) =>
    !!row.id && (row.id === parent.id || graph.parents.get(row.id)?.id === parent.id)
  // If a newly revealed card occupies the old corridor (e.g. a placement
  // outside any frame), favor a local redraw over a line through that card.
  const obstructed = new Map<Piece, boolean>()
  function blockedAtThisLevel(piece: Piece) {
    if (!obstructed.has(piece)) {
      const points = sample(piece)
      obstructed.set(
        piece,
        scene.shown.some((r) => blocked(points, r)),
      )
    }
    return obstructed.get(piece)
  }
  function inherit(line: Line) {
    if (line.ambiguous || line.a === line.b) return
    const matches = old
      .get(line.edge.id)
      ?.filter(({ line: p }) => !p.ambiguous && p.a !== p.b && within(line.a, p.a) && within(line.b, p.b))
    if (matches?.length !== 1) return
    const prev = matches[0]
    if (line.members?.some((e) => !old.get(e.id)?.includes(prev))) return
    const core = prev.core.map(expand)
    if (!core.some(blockedAtThisLevel)) return core
  }
  const routes: Route[] = []
  const used: Trail[] = []
  // Several children can reach the same card via the same inherited
  // portal. Share that branch too, without merging unrelated predicates.
  const branches = new Map<Point, Map<string, Piece>>()
  function leg(row: Row, anchor: Point, lane: number, out: boolean) {
    const byRow = branches.get(anchor) ?? new Map<string, Piece>()
    branches.set(anchor, byRow)
    const key = JSON.stringify([row.id, lane, out])
    if (!byRow.has(key)) {
      const portal: Row = { ...row, center: anchor, size: [0, 0] }
      byRow.set(key, out ? connect(row, portal, lane, cards, used) : connect(portal, row, lane, cards, used))
    }
    return byRow.get(key)!
  }
  // Assign parallel lanes by stable IDs, independently of selection and storage order.
  const ordered = scene.lines.toSorted(
    (a, b) =>
      Number(!!a.members) - Number(!!b.members) ||
      (a.edge.id < b.edge.id ? -1 : a.edge.id > b.edge.id ? 1 : 0),
  )
  const groups = Map.groupBy(ordered, ({ a, b }) =>
    JSON.stringify([a.id ?? a.target, b.id ?? b.target].sort()),
  )
  for (const group of groups.values()) {
    for (const [i, source] of group.entries()) {
      const line = { ...source },
        lane = i - (group.length - 1) / 2
      const a = boxes.get(line.a) ?? line.a,
        b = boxes.get(line.b) ?? line.b
      const core = inherit(line)
      if (core) {
        for (const side of ['a', 'b'] as const) {
          const row = side === 'a' ? a : b,
            anchor = side === 'a' ? first(core[0]) : last(core.at(-1)!)
          if (row.id && frames.has(row.id)) line[side] = { ...row, center: anchor }
          else if (side === 'a') core.unshift(leg(row, anchor, lane, true))
          else core.push(leg(row, anchor, lane, false))
        }
      }
      routes.push({ line, core: core ?? [connect(a, b, lane, cards, used)] })
    }
  }
  return routes
}

export function routeScene(graph: Graph, view: View, scene: Scene, preferred?: string | null) {
  let routes: Route[] = []
  let from = view.level
  while (view.all && view.level - from < maxVisibleGap && graph.levels.includes(from - 1)) from--
  for (let level = from; level <= view.level; level++) {
    routes = routeLevel(
      graph,
      level === view.level ? scene : project(graph, { ...view, level }, preferred),
      routes,
    )
  }
  const stems = new Map<Point, Piece>()
  const owners = new Map<Piece, Line[]>()
  const ends = new Set<Piece>()
  const paths = routes.map(({ line, core }) => {
    const pieces = [
      ...stem(stems, line.a, first(core[0]), false),
      ...core,
      ...stem(stems, line.b, last(core.at(-1)!), true),
    ]
    ends.add(pieces.at(-1)!)
    for (const piece of pieces) {
      const lines = owners.get(piece) ?? []
      lines.push(line)
      owners.set(piece, lines)
    }
    return { line, pieces }
  })
  const trunks: Stroke[] = []
  const logical = paths.map(({ line, pieces }) => {
    const own: Piece[] = []
    for (const p of pieces) {
      const lines = owners.get(p)!
      if (lines.length === 1) own.push(p)
      else if (lines[0] === line) trunks.push({ lines, d: path(p), arrow: ends.has(p), mid: first(p) })
    }
    const candidates = own.length ? own : pieces
    const longest = candidates.reduce((a, b) =>
      distance(first(a), last(a)) > distance(first(b), last(b)) ? a : b,
    )
    const points = sample(longest)
    const mid = points[(points.length - 1) / 2]
    return {
      line,
      full: pieces.map(path).join(''),
      stroke: { lines: [line], d: own.map(path).join(''), arrow: own.at(-1) === pieces.at(-1), mid },
    }
  })
  return { logical, trunks }
}
