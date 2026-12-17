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
export type Line = { edge: Indexed<Relation>; a: Row; b: Row }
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
  for (const pos of positions) {
    const inner = byLevel.get(pos.level + 1)?.filter((p) => covers(pos, p))
    if (inner?.length) children.set(pos.id, inner)
  }
  const first = positions
    .filter((p) => p.primary)
    .sort((a, b) => a.level - b.level || Math.hypot(...a.center) - Math.hypot(...b.center))[0]
  const home = first?.target ?? concepts[0]?.id ?? ''
  return { items, concepts, relations, notes, positions, links, primary, home, levels, children }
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
  const lines: Line[] = []
  const distance = (a: Row, b: Row) => Math.hypot(a.center[0] - b.center[0], a.center[1] - b.center[1])
  const nearest = (p: Row, options: Row[]) =>
    options.reduce((a, b) => (distance(p, b) < distance(p, a) ? b : a))
  const focus = !view.all ? shown.find((p) => p.id === preferred) : undefined
  // One relation, one line. A second appearance must not multiply the
  // number of edges drawn between two abstractions.
  for (const edge of graph.relations) {
    if (
      !view.all &&
      !opened &&
      !view.expanded.has(edge.from) &&
      !view.expanded.has(edge.to) &&
      !view.path?.edges.includes(edge.id)
    )
      continue
    const from = groups.get(edge.from),
      to = groups.get(edge.to)
    if (!from || !to) continue
    const pairs = from
      .filter((a) => !focus || focus.target !== a.target || a === focus)
      .map((a) => ({ a, b: focus?.target === edge.to ? focus : nearest(a, to) }))
    const pair = pairs.reduce((p, q) => (distance(p.a, p.b) <= distance(q.a, q.b) ? p : q))
    lines.push({ edge, ...pair })
  }
  return { shown, lines, groups, regions }
}

// Meet the rectangle perpendicular to the side. Offsets separate parallel
// relations, including two opposite arrows between the same appearances.
export function connector({ a, b }: Pick<Line, 'a' | 'b'>, offset = 0) {
  const [x, y] = a.center,
    [u, v] = b.center
  if (a === b) {
    const top = y - a.size[1] / 2
    return { d: `M${x - 18},${top}c-75,-75 111,-75 36,-4`, mx: x, my: top - 54, angle: 47 }
  }
  const horizontal =
    Math.abs(u - x) > (a.size[0] + b.size[0]) / 2 + 10 || Math.abs(u - x) >= 2 * Math.abs(v - y)
  const side = Math.sign(horizontal ? u - x : v - y) || 1
  const startX = horizontal ? x + (side * a.size[0]) / 2 : x
  const startY = horizontal ? y : y + (side * a.size[1]) / 2
  const endX = horizontal ? u - side * (b.size[0] / 2 + 3) : u
  const endY = horizontal ? v : v - side * (b.size[1] / 2 + 3)
  const mx = (startX + endX) / 2,
    my = (startY + endY) / 2
  const bend = (4 * offset) / 3
  const c1: Point = horizontal ? [mx, y + bend] : [x + bend, my]
  const c2: Point = horizontal ? [mx, v + bend] : [u + bend, my]
  return {
    d: `M${startX},${startY}C${c1} ${c2} ${endX},${endY}`,
    mx: mx + (horizontal ? 0 : offset),
    my: my + (horizontal ? offset : 0),
    angle: (Math.atan2(endY - c2[1], endX - c2[0]) * 180) / Math.PI,
  }
}
