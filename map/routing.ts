// Construct coarser levels first so a direct jump and a wheel zoom give
// identical results. A finer projection can reuse a finished parent route.
import {
  project,
  convert,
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
  let left = Infinity,
    right = -Infinity,
    top = Infinity,
    bottom = -Infinity
  for (const p of points) {
    left = Math.min(left, p[0])
    right = Math.max(right, p[0])
    top = Math.min(top, p[1])
    bottom = Math.max(bottom, p[1])
  }
  return { points, left, right, top, bottom }
}
type Trail = ReturnType<typeof bounds>
type Route = { line: Line; core: Piece[] }
export type Stroke = {
  lines: Line[]
  d: string
  pieces: readonly (readonly Point[])[]
  start?: Row
  end?: Row
  arrow: boolean
  mid: Point
}
const first = (p: readonly Point[]) => p[0]
const last = (p: Piece) => p[p.length - 1]
const same = (a: Point, b: Point) => a[0] === b[0] && a[1] === b[1]
function path(piece: readonly Point[]) {
  let d = 'M' + first(piece)
  for (let i = 1; i < piece.length; i += 3) d += 'C' + piece[i] + ' ' + piece[i + 1] + ' ' + piece[i + 2]
  return d
}

// Preview one drag in map coordinates. Only an actual endpoint and its
// tangent move. An intermediate shared corridor has neither attachment.
export function dragPath(stroke: Stroke, row: Row, [dx, dy]: Point): string | null {
  const start = stroke.start === row,
    end = stroke.end === row
  if (!start && !end) return null
  if (!dx && !dy) return stroke.d
  // A self-loop, including the short stem to its port, moves as one unit.
  const loop = start && end
  let d = ''
  for (const piece of stroke.pieces) {
    const moveStart = loop || (start && piece === stroke.pieces[0])
    const moveEnd = loop || (end && piece === stroke.pieces.at(-1))
    if (!moveStart && !moveEnd) {
      d += path(piece)
      continue
    }
    const points = piece.slice()
    for (let i = 0; i < points.length; i++)
      if (loop || (moveStart && i < 2) || (moveEnd && i >= points.length - 2))
        points[i] = [points[i][0] + dx, points[i][1] + dy]
    d += path(points)
  }
  return d
}

const distance = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1])
// Every cubic uses the same twelve samples. Keep their evaluation order so
// near-tangent intersections give the same result at every zoom level.
const weights = Array.from({ length: 12 }, (_, i) => {
  const t = (i + 1) / 12,
    s = 1 - t
  return { t, s, start: s ** 3, bend: 3 * s * t, end: t ** 3 }
})
function cubic(p: Piece, i: number, { s, t, start, bend, end }: (typeof weights)[number]): Point {
  const a = p[i],
    b = p[i + 1],
    c = p[i + 2],
    d = p[i + 3]
  return [
    start * a[0] + bend * (s * b[0] + t * c[0]) + end * d[0],
    start * a[1] + bend * (s * b[1] + t * c[1]) + end * d[1],
  ]
}
function sample(p: Piece) {
  const points = new Array<Point>(1 + weights.length * ((p.length - 1) / 3))
  points[0] = first(p)
  let n = 1
  for (let i = 0; i + 3 < p.length; i += 3) for (const step of weights) points[n++] = cubic(p, i, step)
  return points
}

// Label placement needs only the middle sample. Even-length chains have
// that point on a joint, odd-length chains halfway along the central cubic.
function midpoint(p: Piece): Point {
  const segments = (p.length - 1) / 3
  const i = Math.floor(segments / 2) * 3
  return segments % 2 ? cubic(p, i, weights[weights.length / 2 - 1]) : p[i]
}

// Segment/rectangle separating axes. Test whole intervals to catch even a
// thin card on a long connector, leaving a little clearance for the stroke.
function blocked(trail: Trail, row: Row) {
  const x = row.center[0],
    y = row.center[1],
    w = row.size[0] + 12,
    h = row.size[1] + 12
  // Most cards are nowhere near the proposed route. Include the stroke
  // clearance when culling them, including on inherited segments.
  if (trail.right < x - w / 2 || trail.left > x + w / 2 || trail.bottom < y - h / 2 || trail.top > y + h / 2)
    return false
  const { points } = trail
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1][0],
      b = points[i - 1][1],
      c = points[i][0],
      d = points[i][1]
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
function intersects(points: Point[], other: Trail) {
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1],
      b = points[i]
    if (
      Math.max(a[0], b[0]) < other.left ||
      Math.min(a[0], b[0]) > other.right ||
      Math.max(a[1], b[1]) < other.top ||
      Math.min(a[1], b[1]) > other.bottom
    )
      continue
    // Adjacent segments share an endpoint, so its orientation is already known.
    let c = other.points[0],
      above = side(a, b, c) > 0
    for (let j = 1; j < other.points.length; j++) {
      const d = other.points[j],
        next = side(a, b, d) > 0
      if (above !== next && side(c, d, a) > 0 !== side(c, d, b) > 0) return true
      c = d
      above = next
    }
  }
  return false
}

type Routing = { cards: Row[]; used: Trail[]; ports: Map<number, number[]>[] }

function connect(a: Row, b: Row, lane: number, { cards, used, ports }: Routing) {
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
    // Only existing endpoints on this axis can occupy a candidate port.
    const busy = ports[i].get(p[i])
    for (const delta of [0, 16, -16, 32, -32]) {
      const y = p[j] + delta
      if (Math.abs(y - r.center[j]) > r.size[j] / 2 - 14) continue
      if (!busy?.some((v) => Math.abs(v - y) < 1)) {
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
  const bend = lane ? ((lane * (i ? 82 : 29) + (a.center[j] + b.center[j] - p[j] - q[j]) / 2) * 4) / 3 : 0
  // Give the arrow a longer straight approach when most of the travel is sideways.
  const approach = !lane && Math.abs(q[j] - p[j]) > Math.abs(q[i] - p[i]) ? p[i] : mid
  const direct = [p, pt(mid, p[j] + bend), pt(approach, q[j] + bend), q]
  let best = direct,
    trail = bounds(sample(direct))
  const hits = cards.filter((r) => r !== a && r !== b && blocked(trail, r))
  let count = hits.length
  function crossings(b: Trail, detour = 0, limit = Infinity) {
    let n = 0
    for (const r of used) {
      if (
        r.left <= b.right &&
        r.right >= b.left &&
        r.top <= b.bottom &&
        r.bottom >= b.top &&
        !same(first(r.points), p) &&
        !same(last(r.points), q) &&
        intersects(b.points, r)
      ) {
        n++
        if (n + detour >= limit) break
      }
    }
    return n
  }
  let cost = crossings(trail)
  function tryPath(candidate: Piece, detour: number) {
    // Score only until this candidate has lost. Fewer card hits always win,
    // otherwise a tie on crossings plus detour keeps the earlier path.
    if (!count && detour >= cost) return
    const line = bounds(sample(candidate))
    let n = 0
    for (const r of cards) {
      if (r !== a && r !== b && blocked(line, r) && ++n > count) return
    }
    if (n === count && detour >= cost) return
    const penalty = crossings(line, detour, n === count ? cost : Infinity) + detour
    if (n < count || penalty < cost) {
      best = candidate
      trail = line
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
  used.push(trail)
  for (const axis of [0, 1]) {
    for (const point of [p, q]) {
      const busy = ports[axis].get(point[axis]) ?? []
      busy.push(point[1 - axis])
      ports[axis].set(point[axis], busy)
    }
  }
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
      const trail = bounds(sample(piece))
      obstructed.set(
        piece,
        scene.shown.some((r) => blocked(trail, r)),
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
  const routing: Routing = { cards, used: [], ports: [new Map(), new Map()] }
  // Several children can reach the same card via the same inherited
  // portal. Share that branch too, without merging unrelated predicates.
  const branches = new Map<Point, Map<string, Piece>>()
  function leg(row: Row, anchor: Point, lane: number, out: boolean) {
    const byRow = branches.get(anchor) ?? new Map<string, Piece>()
    branches.set(anchor, byRow)
    const key = JSON.stringify([row.id, lane, out])
    if (!byRow.has(key)) {
      const portal: Row = { ...row, center: anchor, size: [0, 0] }
      byRow.set(key, out ? connect(row, portal, lane, routing) : connect(portal, row, lane, routing))
    }
    return byRow.get(key)!
  }
  // Assign parallel lanes by stable IDs, independently of selection and storage order.
  const ordered = scene.lines.toSorted(
    (a, b) =>
      Number(!!a.members) - Number(!!b.members) ||
      (a.edge.id < b.edge.id ? -1 : a.edge.id > b.edge.id ? 1 : 0),
  )
  const groups = Map.groupBy(ordered, ({ a, b }) => {
    const left = a.id ?? a.target,
      right = b.id ?? b.target
    return JSON.stringify(left < right ? [left, right] : [right, left])
  })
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
      routes.push({ line, core: core ?? [connect(a, b, lane, routing)] })
    }
  }
  return routes
}

// Only retain the most recent full level with a successor. Index replacement
// invalidates the cache on edits or workspace changes. A different preferred
// appearance or a shifted maxVisibleGap window can change inherited geometry.
type Parent = { from: number; level: number; choice: string | null; routes: Route[] }
const parents = new WeakMap<Graph, Parent>()

function routesFor(graph: Graph, view: View, scene: Scene, preferred?: string | null) {
  if (!view.all) return routeLevel(graph, scene, [])
  const item = preferred && graph.items[preferred]
  const choice =
    item &&
    item.type === 'placement' &&
    graph.positions.some((p) => p.target === item.target && p.id !== preferred)
      ? preferred
      : null
  let from = view.level
  while (view.level - from < maxVisibleGap && graph.levels.includes(from - 1)) from--
  let routes: Route[] = []
  let next = from
  const parent = parents.get(graph)
  if (parent && parent.from === from && parent.level < view.level && parent.choice === choice) {
    routes = parent.routes
    next = parent.level + 1
  }
  for (let level = next; level <= view.level; level++) {
    routes = routeLevel(
      graph,
      level === view.level ? scene : project(graph, { ...view, level }, preferred),
      routes,
    )
  }
  // A temporary displacement in the supplied projection must never seed
  // another level. Saved layout changes will have their own graph index.
  if (
    view.level - from < maxVisibleGap &&
    graph.levels.includes(view.level + 1) &&
    scene.shown.every(({ id, center }) => {
      const row = id && graph.items[id]
      return row && row.type === 'placement' && same(center, convert(row.center, row.level, view.level))
    })
  )
    parents.set(graph, { from, level: view.level, choice, routes })
  return routes
}

export function routeScene(graph: Graph, view: View, scene: Scene, preferred?: string | null) {
  const routes = routesFor(graph, view, scene, preferred)
  const stems = new Map<Point, Piece>()
  const owners = new Map<Piece, { lines: Line[]; d: string; start?: Row; end?: Row }>()
  const paths = routes.map(({ line, core }) => {
    const pieces = [
      ...stem(stems, line.a, first(core[0]), false),
      ...core,
      ...stem(stems, line.b, last(core.at(-1)!), true),
    ]
    for (const piece of pieces) {
      const info = owners.get(piece) ?? { lines: [], d: path(piece) }
      info.lines.push(line)
      owners.set(piece, info)
    }
    owners.get(pieces[0])!.start = line.a
    owners.get(pieces.at(-1)!)!.end = line.b
    return { line, pieces }
  })
  const data = (p: Piece) => owners.get(p)!.d
  function stroke(lines: Line[], pieces: Piece[], mid: Point): Stroke {
    const start = owners.get(pieces[0])?.start,
      end = owners.get(pieces.at(-1)!)?.end
    return { lines, pieces, d: pieces.map(data).join(''), start, end, arrow: !!end, mid }
  }
  const trunks: Stroke[] = []
  const logical = paths.map(({ line, pieces }) => {
    const own: Piece[] = []
    for (const p of pieces) {
      const { lines } = owners.get(p)!
      if (lines.length === 1) own.push(p)
      else if (lines[0] === line) trunks.push(stroke(lines, [p], first(p)))
    }
    const candidates = own.length ? own : pieces
    const longest = candidates.reduce((a, b) =>
      distance(first(a), last(a)) > distance(first(b), last(b)) ? a : b,
    )
    const ink = stroke([line], own, midpoint(longest))
    const full = own.length === pieces.length ? ink.d : pieces.map(data).join('')
    return { line, full, stroke: ink }
  })
  return { logical, trunks }
}
