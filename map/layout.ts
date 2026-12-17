export type Point = [number, number]
export type Source = {
  path: string
  start?: number
  end?: number
  columns?: Point
  sha256: string
  file_sha256?: string
  context_sha256?: string
}

type Sourced = { sources?: Source[] }
export type Concept = Sourced & { type: 'abstraction'; name: string; description: string }
export type Relation = Sourced & {
  type: 'relation'
  from: string
  predicate: string
  to: string
  description: string
}
export type Note = Sourced & {
  type: 'annotation'
  target: string
  content: string
  origin: string
  rule?: string
}
export type Placement = Sourced & {
  type: 'placement'
  target: string
  level: number
  center: Point
  size: Point
  primary: boolean
}
export type Item = Concept | Relation | Note | Placement
export type Items = Record<string, Item>

type Indexed<T extends Item> = T & { id: string }
type Link = { edge: Indexed<Relation>; other: string; dir: 'in' | 'out' }
export type Graph = ReturnType<typeof index>
export type Route = { nodes: string[]; edges: string[] }
export type View = {
  root: string
  all: boolean
  expanded: Set<string>
  level: number
  path: Route | null
}

// A projection never mutates the graph. Each row on the canvas is one
// appearance, while expansion and path searches always follow concept IDs.
export type Row = { id: string | null; target: string; center: Point; size: Point }
export type Edge = Indexed<Relation>
// A summary has no ID of its own. Its first edge only supplies the shared predicate.
export type Line = { edge: Edge; a: Row; b: Row; members?: Edge[]; ambiguous?: boolean }
export const cardSize: Point = [198, 86]

// Coordinates are local to a level. Rebasing both the camera and geometry
// keeps world coordinates continuous without storing a transform per region.
export const ratio = 4
// At 4^12 a single unit spans the browser's layout coordinate limit.
// Do not draw distant ancestor frames or convert unbounded u32 gaps.
export const maxVisibleGap = 12
export type Camera = { x: number; y: number; k: number }
export function convert([x, y]: Point, from: number, to: number): Point {
  const factor = ratio ** (to - from)
  return [x * factor, y * factor]
}

export function zoomAt(camera: Camera, level: number, requested: number, [x, y]: Point, levels: number[]) {
  // Enter at 2.4 (= 0.60 at the next level). Return below 0.44 to
  // avoid flipping between representations on small wheel reversals.
  const next =
    requested > camera.k && requested >= 2.4 && levels.includes(level + 1)
      ? level + 1
      : requested < camera.k && requested < 0.44 && levels.includes(level - 1)
        ? level - 1
        : level
  const factor = ratio ** (next - level)
  const k = Math.max(0.08, Math.min(3, requested / factor))
  const scale = (k * factor) / camera.k
  return { level: next, camera: { x: x - (x - camera.x) * scale, y: y - (y - camera.y) * scale, k } }
}

type Position = Indexed<Placement>

// Spatial coverage has no effect on graph traversal or semantic containment.
// Keep all matches in overlapping regions, including duplicate placements.
function covers(outer: Position, inner: Position) {
  const scale = ratio ** (inner.level - outer.level)
  return outer.center.every(
    (v, i) => Math.abs(inner.center[i] - v * scale) * 2 + inner.size[i] <= outer.size[i] * scale,
  )
}

export function index(items: Items) {
  const concepts: Indexed<Concept>[] = [],
    relations: Indexed<Relation>[] = []
  const positions: Indexed<Placement>[] = [],
    notes: Indexed<Note>[] = []
  const links = new Map<string, Link[]>()
  for (const [id, item] of Object.entries(items)) {
    const row = { ...item, id }
    switch (row.type) {
      case 'abstraction':
        concepts.push(row)
        links.set(id, [])
        break
      case 'placement':
        positions.push(row)
        break
      case 'annotation':
        notes.push(row)
        break
      case 'relation':
        relations.push(row)
        break
    }
  }
  for (const edge of relations) {
    links.get(edge.from)?.push({ edge, other: edge.to, dir: 'out' })
    if (edge.to !== edge.from) links.get(edge.to)?.push({ edge, other: edge.from, dir: 'in' })
  }
  const primary = (id: string) => positions.find((p) => p.target === id && p.primary)
  const byLevel = Map.groupBy(positions, (p) => p.level)
  const levels = [...byLevel.keys()].sort((a, b) => a - b)
  const children = new Map<string, Position[]>()
  const parents = new Map<string, Position | null>()
  for (const pos of positions) {
    const inner = byLevel.get(pos.level + 1)?.filter((p) => covers(pos, p))
    if (inner?.length) children.set(pos.id, inner)
    for (const child of inner ?? []) parents.set(child.id, parents.has(child.id) ? null : pos)
  }
  const first = positions
    .filter((p) => p.primary)
    .sort((a, b) => a.level - b.level || Math.hypot(...a.center) - Math.hypot(...b.center))[0]
  const home = first?.target ?? concepts[0]?.id ?? ''
  return { items, concepts, relations, notes, positions, links, primary, home, levels, children, parents }
}

export function pathBetween(graph: Graph, start: string, end: string): Route | null {
  if (!graph.links.has(start) || !graph.links.has(end)) return null
  const queue = [start]
  const previous = new Map<string, { id: string; edge: string } | null>([[start, null]])
  for (const id of queue) {
    if (id === end) {
      const nodes = [id],
        edges: string[] = []
      for (let step = previous.get(id); step; step = previous.get(step.id)) {
        nodes.push(step.id)
        edges.push(step.edge)
      }
      return { nodes: nodes.reverse(), edges: edges.reverse() }
    }
    for (const { other, edge } of graph.links.get(id) ?? []) {
      if (previous.has(other)) continue
      previous.set(other, { id, edge: edge.id })
      queue.push(other)
    }
  }
  return null
}

export function freeSpace(rows: Pick<Row, 'center' | 'size'>[], [x, y]: Point, size = cardSize): Point {
  // Only provisional cards move. Never push a saved rectangle out of the way.
  for (let i = 0; ; i++) {
    const cy = y + Math.ceil(i / 2) * (i % 2 ? 142 : -142)
    if (
      !rows.some(
        (p) =>
          Math.abs(p.center[0] - x) < (p.size[0] + size[0]) / 2 + 15 &&
          Math.abs(p.center[1] - cy) < (p.size[1] + size[1]) / 2 + 15,
      )
    )
      return [x, cy]
  }
}

// Include a region in the highlight only when a real hit exists inside.
// This folds a set of target IDs up the map without manufacturing edges.
export function highlights(graph: Graph, targets: Set<string>) {
  const places = new Set<string>()
  for (const p of graph.positions) if (targets.has(p.target)) places.add(p.id)
  for (const n of graph.levels.toReversed()) {
    for (const p of graph.positions) {
      if (p.level === n && graph.children.get(p.id)?.some((q) => places.has(q.id))) places.add(p.id)
    }
  }
  return places
}

// Use distinct directions around a hub before stacking provisional neighbors
// in one column. Saved rectangles always keep their original positions.
function beside(rows: Row[], origin: Row, side: number): Point {
  const [x, y] = origin.center
  const slots = [
    [side, 0],
    [0, -1],
    [0, 1],
    [-side, 0],
    [side, -1],
    [side, 1],
    [-side, -1],
    [-side, 1],
  ]
  for (const [dx, dy] of slots) {
    const point: Point = [x + 310 * dx, y + 206 * dy]
    const free = freeSpace(rows, point)
    if (free[1] !== point[1]) continue
    // Avoid putting a provisional card on an existing spoke.
    if (
      rows.every((p) => {
        if (p === origin) return true
        const u = (p.center[0] - x) / 310,
          v = (p.center[1] - y) / 206
        return u * dx + v * dy <= 0 || Math.abs(u * dy - v * dx) > 0.7 * Math.hypot(u, v)
      })
    )
      return point
  }
  return [x + 310 * side, y]
}

function closestPair(from: Row[], to: Row[], preferred?: string | null) {
  const choose = (rows: Row[]) => {
    const focus = preferred && rows.find((r) => r.id === preferred)
    return focus ? [focus] : rows
  }
  const left = choose(from),
    right = choose(to)
  let pair = { a: left[0], b: right[0] },
    best = Infinity
  for (const a of left)
    for (const b of right) {
      const d = Math.hypot(a.center[0] - b.center[0], a.center[1] - b.center[1])
      if (d < best) {
        best = d
        pair = { a, b }
      }
    }
  return pair
}

// Match visible copies inside the smallest common frames. A frame is
// also an endpoint in its own context. Never fan out across unrelated copies.
function localPairs(graph: Graph, from: Row[], to: Row[], preferred?: string | null) {
  if (from.length === 1 && to.length === 1) return [{ a: from[0], b: to[0] }]
  function contexts(rows: Row[]) {
    const buckets = new Map<string, Row[]>()
    for (const row of rows) {
      const first = row.id && graph.children.has(row.id) ? row.id : graph.parents.get(row.id!)?.id
      for (let id = first; id; id = graph.parents.get(id)?.id) {
        if (!buckets.has(id)) buckets.set(id, [])
        buckets.get(id)!.push(row)
      }
    }
    return buckets
  }
  const left = contexts(from),
    right = contexts(to)
  const shared = [...left.keys()].filter((id) => right.has(id))
  if (!shared.length) {
    // This is a real edge between visible concepts. Routing to one copy
    // doesn't establish which module uses it.
    const spansAreas = (rows: Row[]) => new Set(rows.map((r) => graph.parents.get(r.id!)?.id)).size > 1
    return [{ ...closestPair(from, to, preferred), ambiguous: spansAreas(from) || spansAreas(to) }]
  }
  const ancestors = new Set(shared.map((id) => graph.parents.get(id)?.id))
  return shared
    .filter((id) => !ancestors.has(id))
    .map((id) => closestPair(left.get(id)!, right.get(id)!, preferred))
}

// Terminate at the border, even when the other end is inside the frame.
// Keep the original placement ID for navigation and parallel-edge grouping.
function border(frame: Row, other: Row): Row {
  const [x, y] = frame.center,
    [w, h] = frame.size
  const dx = other.center[0] - x,
    dy = other.center[1] - y
  const clamp = (d: number, size: number) => Math.max(-size / 2 + 18, Math.min(size / 2 - 18, d))
  const center: Point =
    Math.abs(dx) - w / 2 > Math.abs(dy) - h / 2
      ? [x + ((Math.sign(dx) || 1) * w) / 2, y + clamp(dy, h)]
      : [x + clamp(dx, w), y + ((Math.sign(dy) || -1) * h) / 2]
  return { ...frame, center, size: [2, 2] }
}

function spatialLines(
  graph: Graph,
  level: number,
  shown: Row[],
  regions: Position[],
  preferred?: string | null,
) {
  const lines: Line[] = [],
    unresolved: Edge[] = []
  const internal = new Map<string, Edge[]>()
  const bundles = new Map<string, Line>()
  const frames = new Set<Row>(regions)
  const visible = Map.groupBy([...shown, ...regions], (row) => row.target)
  const byId = new Map(shown.map((row) => [row.id, row]))
  const hidden = Map.groupBy(
    graph.positions.filter((p) => p.level > level),
    (p) => p.target,
  )
  // A missing or overlapping link anywhere in the chain prevents attribution.
  const owners = new Map<string, Row[]>()
  for (const [id, copies] of hidden) {
    const areas = new Set<Row>()
    for (let p of copies) {
      while (p.level > level && graph.parents.get(p.id)) p = graph.parents.get(p.id)!
      const area = byId.get(p.id)
      if (!area) {
        areas.clear()
        break
      }
      areas.add(area)
    }
    if (areas.size) owners.set(id, [...areas])
  }
  for (const edge of graph.relations) {
    const from = visible.get(edge.from),
      to = visible.get(edge.to)
    if (from && to) {
      for (const pair of localPairs(graph, from, to, preferred)) lines.push({ ...pair, edge })
      continue
    }
    const left = from ?? owners.get(edge.from) ?? []
    const right = to ?? owners.get(edge.to) ?? []
    const inside = left.filter((area) => right.includes(area))
    if (inside.length) {
      for (const area of inside) {
        if (!internal.has(area.id!)) internal.set(area.id!, [])
        internal.get(area.id!)!.push(edge)
      }
    } else if (left.length === 1 && right.length === 1) {
      const a = left[0],
        b = right[0]
      const key = JSON.stringify([a.id, b.id, edge.predicate])
      const bundle = bundles.get(key)
      if (bundle) bundle.members!.push(edge)
      else bundles.set(key, { a, b, edge, members: [edge] })
    } else unresolved.push(edge)
  }
  lines.push(...bundles.values())
  for (const line of lines) {
    const { a, b } = line
    if (frames.has(a)) line.a = border(a, b)
    if (frames.has(b)) line.b = a === b ? line.a : border(b, a)
  }
  return { lines, internal, unresolved }
}

export function project(graph: Graph, view: View, preferred?: string | null) {
  const visible = new Set<string>()
  if (!view.all && graph.links.has(view.root)) {
    visible.add(view.root)
    for (const id of view.path?.nodes ?? []) if (graph.links.has(id)) visible.add(id)
    // Set iteration visits newly added neighbors once. Collapsing a branch
    // hides descendants unless another expanded route still reaches them.
    for (const id of visible) {
      if (!view.expanded.has(id)) continue
      for (const { other } of graph.links.get(id) ?? []) visible.add(other)
    }
  }
  const regions: Position[] = []
  const shown: Row[] = []
  const anchor = graph.positions.find((p) => p.id === preferred)
  let opened = false
  // A parent becomes a frame as details appear. Keep older leaf cards in
  // sparse areas. Local expansion only opens the region being explored.
  const localRegions = graph.positions.filter(
    (p) =>
      !view.all &&
      !view.path &&
      p.level < view.level &&
      view.expanded.has(p.target) &&
      graph.children.has(p.id) &&
      (p.target !== anchor?.target || p.id === anchor.id),
  )
  for (const p of graph.positions) {
    if (p.level > view.level || view.level - p.level > maxVisibleGap) continue
    const center = convert(p.center, p.level, view.level)
    const group = graph.children.has(p.id)
    if (p.level < view.level && group) {
      regions.push({ ...p, center, size: convert(p.size, p.level, view.level) })
      continue
    }
    if (!view.all) {
      if (localRegions.some((r) => p.level > r.level && covers(r, p))) opened = true
      else if (!visible.has(p.target) || (p.level < view.level && p.target !== view.root)) continue
    }
    // The placement reserves space. A collapsed label need not fill it.
    const size: Point = group
      ? [Math.min(Math.max(198, p.size[0]), 240), Math.min(Math.max(124, p.size[1]), 144)]
      : [Math.min(Math.max(198, p.size[0]), 238), cardSize[1]]
    shown.push({ id: p.id, target: p.target, center, size })
  }
  if (opened) visible.clear()
  const groups = Map.groupBy(shown, (p) => p.target)
  // Unplaced hubs can have many more callers than callees. Keep both sides
  // readable and retain the actual direction on every arrow.
  const hints = new Map<string, Point>()
  if (!shown.length && view.expanded.size === 1 && !view.path) {
    const links = graph.links.get(view.root) ?? []
    const neighbors = [...visible].filter((id) => id !== view.root)
    const left = neighbors.filter((id) => links.find((l) => l.other === id)?.dir === 'in')
    const right = neighbors.filter((id) => !left.includes(id))
    if (neighbors.length > 4) {
      const [more, less] = left.length > right.length ? [left, right] : [right, left]
      less.push(...more.splice(Math.ceil(neighbors.length / 2)))
    }
    for (const side of [left, right]) {
      side.forEach((id, i) => hints.set(id, [side === left ? -310 : 310, (i - (side.length - 1) / 2) * 130]))
    }
  }
  for (const target of visible) {
    if (groups.has(target)) continue
    const origin = anchor?.target === target ? anchor : graph.primary(target)
    let point: Point =
      origin && Math.abs(origin.level - view.level) <= maxVisibleGap
        ? convert(origin.center, origin.level, view.level)
        : [0, 0]
    if (target !== view.root) {
      const neighbors = graph.links.get(target) ?? []
      const rootLink = neighbors.find((l) => l.other === view.root)
      for (const { other, dir } of rootLink ? [rootLink, ...neighbors] : neighbors) {
        const copies = groups.get(other)
        const neighbor = copies?.find((p) => p.id === preferred) ?? copies?.[0]
        if (!neighbor) continue
        point = beside(shown, neighbor, dir === 'out' ? -1 : 1)
        break
      }
    }
    const row: Row = {
      id: null,
      target,
      center: freeSpace(shown, hints.get(target) ?? point),
      size: cardSize,
    }
    shown.push(row)
    groups.set(target, [row])
  }
  if (view.all)
    return { shown, groups, regions, ...spatialLines(graph, view.level, shown, regions, preferred) }

  // In a neighborhood or path, provisional cards already represent the
  // original endpoints. Keep a single line for each traversed relation.
  const lines: Line[] = []
  for (const edge of graph.relations) {
    if (
      !opened &&
      !view.expanded.has(edge.from) &&
      !view.expanded.has(edge.to) &&
      !view.path?.edges.includes(edge.id)
    )
      continue
    const from = groups.get(edge.from),
      to = groups.get(edge.to)
    if (!from || !to) continue
    lines.push({ edge, ...closestPair(from, to, preferred) })
  }
  return { shown, lines, groups, regions, internal: new Map<string, Edge[]>(), unresolved: [] as Edge[] }
}

// Draw in (along, across) coordinates so vertical and horizontal bundles
// can spread their arrowheads and leave room for labels independently.
export function connector({ a, b }: Pick<Line, 'a' | 'b'>, lane = 0, cards: Row[] = []) {
  const [x, y] = a.center,
    [u, v] = b.center
  if (a === b) {
    const top = y - a.size[1] / 2
    return { d: `M${x - 18},${top}c-75,-75 111,-75 36,-4`, mx: x, my: top - 54 }
  }
  const horizontal =
    Math.abs(u - x) >= 2 * Math.abs(v - y) ||
    (Math.abs(u - x) > (a.size[0] + b.size[0]) / 2 + 10 &&
      Math.abs(v - y) <= (a.size[1] + b.size[1]) / 2 + 10)
  const along = horizontal ? 0 : 1,
    across = 1 - along
  const point = (s: number, t: number): Point => (horizontal ? [s, t] : [t, s])
  const side = Math.sign(b.center[along] - a.center[along]) || 1
  const start = a.center[along] + (side * a.size[along]) / 2
  const end = b.center[along] - side * (b.size[along] / 2 + 3)
  const port = (row: Row, other: Row) => {
    const room = Math.max(0, row.size[across] / 2 - 14)
    const shift = (other.center[across] - row.center[across]) * 0.2 + lane * (horizontal ? 20 : 44)
    return row.center[across] + Math.max(-room, Math.min(room, shift))
  }
  const p = port(a, b),
    q = port(b, a)
  const mid = (start + end) / 2
  let cross = (a.center[across] + b.center[across]) / 2 + lane * (horizontal ? 29 : 82)
  let d = `M${point(start, p)}`
  // Route long aligned connections around intervening cards. An edge
  // running underneath a card can look like two unrelated assertions.
  const blockers =
    Math.abs(p - q) < 2 && Math.abs(end - start) > 200
      ? cards.filter(
          (r) =>
            r !== a &&
            r !== b &&
            (r.center[along] - start) * side > 0 &&
            (end - r.center[along]) * side > 0 &&
            Math.abs(r.center[across] - cross) < r.size[across] / 2 + 10,
        )
      : []
  if (blockers.length) {
    const lo = Math.min(...blockers.map((r) => r.center[across] - r.size[across] / 2)) - 26
    const hi = Math.max(...blockers.map((r) => r.center[across] + r.size[across] / 2)) + 26
    cross = cross - lo <= hi - cross ? lo : hi
    const step = side * 32
    d += `C${point(start + step, p)} ${point(start + step, cross)} ${point(start + 2 * step, cross)}`
    d += `L${point(end - 2 * step, cross)}C${point(end - step, cross)} ${point(end - step, q)} ${point(end, q)}`
  } else {
    const bend = ((cross - (p + q) / 2) * 4) / 3
    d += `C${point(mid, p + bend)} ${point(mid, q + bend)} ${point(end, q)}`
  }
  const [mx, my] = point(mid, cross)
  return { d, mx, my }
}

export function outsideGroups(lines: Line[], camera: Camera, width: number, height: number) {
  type Side = 'left' | 'right' | 'top' | 'bottom'
  type Entry = { line: Line; outside: Row; dir: 'in' | 'out' }
  const groups = new Map<Side, Entry[]>()
  const seen = new Set<string>()
  function sideOf(row: Row): Side | null | undefined {
    const x = camera.x + row.center[0] * camera.k - width / 2
    const y = camera.y + row.center[1] * camera.k - height / 2
    // Compare the near edges in viewport units, including at diagonal exits.
    const dx = (2 * Math.abs(x) - row.size[0] * camera.k) / width
    const dy = (2 * Math.abs(y) - row.size[1] * camera.k) / height
    if (dx < -1 && dy < -1) return undefined // No border of this frame is visible.
    if (dx < 1 && dy < 1) return null // Even a partially visible card counts.
    if (dx >= dy) return x < 0 ? 'left' : 'right'
    return y < 0 ? 'top' : 'bottom'
  }
  if (width <= 0 || height <= 0) return []
  for (const line of lines) {
    const a = sideOf(line.a)
    const b = sideOf(line.b)
    const side = a === null ? b : b === null ? a : null
    if (!side) continue
    const outside = a ? line.a : line.b
    const dir = a ? 'in' : 'out'
    const edges = line.members ?? [line.edge]
    const members = edges.filter(({ id }) => {
      const key = JSON.stringify([side, dir, outside.target, id])
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
    if (!members.length) continue
    const entries = groups.get(side) ?? []
    entries.push({
      line: members.length === edges.length ? line : { ...line, edge: members[0], members },
      outside,
      dir,
    })
    groups.set(side, entries)
  }
  return Array.from(groups, ([side, entries]) => ({ side, entries }))
}
