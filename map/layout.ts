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
  const first = positions
    .filter((p) => p.primary)
    .sort((a, b) => a.level - b.level || Math.hypot(...a.center) - Math.hypot(...b.center))[0]
  const home = first?.target ?? concepts[0]?.id ?? ''
  return { items, concepts, relations, notes, positions, links, primary, home }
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

export function project(graph: Graph, view: View) {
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
  const shown: Row[] = graph.positions.filter(
    (p) => p.level === view.level && (view.all || visible.has(p.target)),
  )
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
      side.forEach((id, i) =>
        hints.set(id, [side === left ? -310 : 310, (i - (side.length - 1) / 2) * 130]),
      )
    }
  }
  for (const target of visible) {
    if (groups.has(target)) continue
    let point: Point = [0, 0]
    if (target !== view.root) {
      for (const { other, dir } of graph.links.get(target) ?? []) {
        const neighbor = groups.get(other)?.[0]
        if (!neighbor) continue
        const [x, y] = neighbor.center
        point = [x + (dir === 'out' ? -310 : 310), y]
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
  // One relation, one line. A second appearance must not multiply the
  // number of edges drawn between two abstractions.
  for (const edge of graph.relations) {
    if (
      !view.all &&
      !view.expanded.has(edge.from) &&
      !view.expanded.has(edge.to) &&
      !view.path?.edges.includes(edge.id)
    )
      continue
    const from = groups.get(edge.from),
      to = groups.get(edge.to)
    if (!from || !to) continue
    const pairs = from.map((a) => ({ a, b: nearest(a, to) }))
    const pair = pairs.reduce((p, q) => (distance(p.a, p.b) <= distance(q.a, q.b) ? p : q))
    lines.push({ edge, ...pair })
  }
  return { shown, lines, groups }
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
