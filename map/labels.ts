import type { Stroke } from './routing.ts'
import type { Camera, Line, Row } from './layout.ts'

// Place labels in map coordinates. Only the edge hints follow the camera.
type Point = { x: number; y: number }
type Sample = Point & { distance: number }
type Box = Point & { w: number; h: number }
type Label = { box: Box; paths: Point[][] }

function overlaps(a: Box, b: Box) {
  return 2 * Math.abs(a.x - b.x) < a.w + b.w + 6 && 2 * Math.abs(a.y - b.y) < a.h + b.h + 6
}

// A band is as tall as the largest box plus its clearance. Only the current
// band and its two neighbors can contain a conflicting center.
function bands(height: number) {
  const rows = new Map<number, Box[]>()
  return {
    add(box: Box) {
      const row = Math.floor(box.y / height)
      const boxes = rows.get(row)
      if (boxes) boxes.push(box)
      else rows.set(row, [box])
    },
    blocked(box: Box) {
      const row = Math.floor(box.y / height)
      for (let offset = -1; offset <= 1; offset++) {
        const boxes = rows.get(row + offset)
        if (!boxes) continue
        for (const b of boxes) if (overlaps(box, b)) return true
      }
      return false
    },
  }
}

function boundsOfPath(path: Point[], owner: number) {
  let left = Infinity,
    top = Infinity,
    right = -Infinity,
    bottom = -Infinity
  for (const p of path) {
    left = Math.min(left, p.x)
    top = Math.min(top, p.y)
    right = Math.max(right, p.x)
    bottom = Math.max(bottom, p.y)
  }
  return { path, owner, left, top, right, bottom }
}

// A candidate only needs paths in its horizontal strip. Expand each path by
// the tallest label's clearance and cap the number of strips even on long edges.
function pathBands(lines: ReturnType<typeof boundsOfPath>[], height: number) {
  let low = Infinity,
    high = -Infinity
  for (const line of lines) {
    low = Math.min(low, line.top)
    high = Math.max(high, line.bottom)
  }
  if (lines.length < 64 || !Number.isFinite(high - low)) return () => lines
  const margin = Math.max(height, 16) / 2 + 4
  const count = 128
  const step = Math.max(2 * margin, (high - low) / count)
  const row = (y: number) => Math.max(0, Math.min(count - 1, Math.floor((y - low) / step)))
  const rows = Array.from({ length: count }, (): typeof lines => [])
  for (const line of lines) {
    const last = row(line.bottom + margin)
    for (let j = row(line.top - margin); j <= last; j++) rows[j].push(line)
  }
  return (y: number) => rows[row(y)]
}

// Test the line between samples too. Straight sections of long routes can
// easily cross a label without any sample falling inside the box.
function crosses({ x, y, w, h }: Box, path: Point[]) {
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1],
      b = path[i]
    const dx = b.x - a.x,
      dy = b.y - a.y
    if (
      Math.abs(a.x + b.x - 2 * x) >= w + 6 + Math.abs(dx) ||
      Math.abs(a.y + b.y - 2 * y) >= h + 6 + Math.abs(dy)
    )
      continue
    if (2 * Math.abs(dx * (a.y - y) - dy * (a.x - x)) < Math.abs(dx) * (h + 6) + Math.abs(dy) * (w + 6))
      return true
  }
  return false
}

// Try the original label spot first, then candidates from the center out.
// Give short, boxed-in routes first choice. Never move a card or reroute a line.
const fractions = [8, 6, 10, 4, 12, 3, 13, 7, 9, 5, 11, 2, 14]
export function labelPositions(labels: Label[], cards: Box[], trunks: Point[][] = [], previous: Box[] = []) {
  let labelHeight = 0
  for (const { box } of labels) labelHeight = Math.max(labelHeight, box.h)
  const placed = bands(labelHeight + 3)
  let obstacleHeight = labelHeight
  for (const card of cards) obstacleHeight = Math.max(obstacleHeight, card.h)
  const obstacles = bands(obstacleHeight + 3)
  cards.forEach(obstacles.add)
  const result: Box[] = []
  const order = []
  for (let i = 0; i < labels.length; i++) {
    const { box, paths } = labels[i]
    // The same routes and cards let us pin unchanged labels while a translated
    // predicate or a different count is fitted into the remaining space.
    const old = previous[i]
    if (old && old.w === box.w && old.h === box.h) {
      result[i] = old
      placed.add(old)
      continue
    }
    const choices = [box]
    for (const path of paths) {
      for (const n of fractions) {
        const { x, y } = path[Math.round((n * (path.length - 1)) / 16)]
        choices.push({ x, y, w: box.w, h: box.h })
      }
    }
    const free = choices.filter((p) => !obstacles.blocked(p))
    order.push({ i, choices: free.length ? free : choices, room: free.length })
  }
  if (!order.length) return result
  const lines = trunks.map((path) => boundsOfPath(path, -1))
  labels.forEach(({ paths }, i) => {
    for (const path of paths) lines.push(boundsOfPath(path, i))
  })
  const nearby = pathBands(lines, labelHeight)
  for (const { i, choices } of order.sort((a, b) => a.room - b.room)) {
    const unobstructed = (p: Box) => {
      const dx = p.w / 2 + 3,
        dy = p.h / 2 + 3
      for (const line of nearby(p.y)) {
        if (
          line.owner === i ||
          line.right <= p.x - dx ||
          line.left >= p.x + dx ||
          line.bottom <= p.y - dy ||
          line.top >= p.y + dy
        )
          continue
        if (crosses(p, line.path)) return false
      }
      return true
    }
    // Most labels fit near their midpoint. Only test later choices if an
    // earlier one is blocked. Keep the clear choices for the fallback pass.
    const clear: Box[] = []
    for (const p of choices) {
      if (placed.blocked(p)) continue
      if (unobstructed(p)) {
        result[i] = p
        break
      }
      clear.push(p)
    }
    result[i] ??=
      // Even if a corner crosses a route, keep the label center clickable
      // outside the other route's 20 px transparent hit stroke.
      clear.find(({ x, y }) => unobstructed({ x, y, w: 16, h: 16 })) ?? clear[0] ?? choices[0]
    placed.add(result[i])
  }
  return result
}

// A piece starts at a move command and continues through one or more cubics.
// Flatten it once, then walk the cumulative length for all the label choices.
// Sampling each piece independently keeps gaps in a shared route empty.
export function samplePiece(piece: Stroke['pieces'][number]): Point[] {
  return sample(piece, [])
}

function sample(piece: Stroke['pieces'][number], points: Sample[]): Point[] {
  const [x, y] = piece[0]
  points[0] = { x, y, distance: 0 }
  let used = 1
  let length = 0
  for (let i = 0; i + 3 < piece.length; i += 3) {
    const [ax, ay] = piece[i],
      [bx, by] = piece[i + 1],
      [cx, cy] = piece[i + 2],
      [dx, dy] = piece[i + 3]
    // Linear interpolation error per axis is bounded by max |B''| / (8 n²).
    // For a cubic, |B''| is at most six times its largest second difference.
    // Aim below 1/40 map pixel, with bounded work even for very distant cards.
    const second = Math.max(
      Math.abs(ax - 2 * bx + cx),
      Math.abs(ay - 2 * by + cy),
      Math.abs(bx - 2 * cx + dx),
      Math.abs(by - 2 * cy + dy),
    )
    const straight = ax === bx && ay === by && cx === dx && cy === dy
    const steps = straight ? 1 : Math.max(1, Math.min(512, Math.ceil(Math.sqrt(32 * second))))
    for (let j = 1; j <= steps; j++) {
      const t = j / steps,
        s = 1 - t
      const x = s * s * s * ax + 3 * s * t * (s * bx + t * cx) + t * t * t * dx
      const y = s * s * s * ay + 3 * s * t * (s * by + t * cy) + t * t * t * dy
      const last = points[used - 1]
      if (x === last.x && y === last.y) continue
      length += Math.hypot(x - last.x, y - last.y)
      const next = points[used]
      if (next) {
        next.x = x
        next.y = y
        next.distance = length
      } else points.push({ x, y, distance: length })
      used++
    }
  }
  if (!length || !Number.isFinite(length)) return Array<Point>(17).fill({ x, y })
  const steps = length > 500 ? 48 : 16
  const samples = [{ x, y }]
  let j = 1
  for (let i = 1; i < steps; i++) {
    const distance = length * (i / steps)
    while (points[j].distance < distance) j++
    const a = points[j - 1],
      b = points[j]
    const t = (distance - a.distance) / (b.distance - a.distance)
    samples.push({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t })
  }
  const end = points[used - 1]
  samples.push({ x: end.x, y: end.y })
  return samples
}

// A projection can be rebuilt in another language or after a font change.
// Only keep its placed boxes, so unchanged labels stay pinned. The sampled
// paths can be collected as soon as the layer has been built.
const layouts = new WeakMap<object, Box[]>()

export function arrangeLabels(cards: Row[], routes: Stroke[], widths: number[], projection: object = routes) {
  // Reuse the temporary arc-length table. Every returned path owns its
  // samples, so a shorter piece can safely overwrite the start of the table.
  const points: Sample[] = []
  const samplePath = (piece: Stroke['pieces'][number]) => sample(piece, points)
  // Routes start with all shared trunks. Widths and results index only the
  // logical strokes, including those whose SVG is outside the current view.
  const offset = routes.length - widths.length
  const trunks = routes.slice(0, offset).flatMap((stroke) => stroke.pieces.map(samplePath))
  const geometry = widths.map((width, i) => {
    const {
      lines,
      pieces,
      mid: [x, y],
    } = routes[offset + i]
    // Reserve the enlarged warning at every zoom, but return the unscaled
    // dimensions so the camera can position hints against the actual ink.
    const scale = lines[0].ambiguous ? 2 : 1
    return { paths: pieces.map(samplePath), box: { x, y, w: width * scale, h: 22 * scale } }
  })
  const obstacles = cards.map(({ center: [x, y], size: [w, h] }) => ({ x, y, w, h }))
  const positions = labelPositions(geometry, obstacles, trunks, layouts.get(projection))
  layouts.set(projection, positions)
  return positions.map(({ x, y }, i) => ({ x, y, w: widths[i], h: 22 }))
}

// Slide on one axis only. The closest open slot starts at a blocker boundary.
// In a packed viewport choose the least occluded slot, keeping the hint usable.
export function slide(box: Box, vertical: boolean, view: Box, occupied: Box[]) {
  const axis = vertical ? 'y' : 'x',
    size = vertical ? 'h' : 'w'
  const cross = vertical ? 'x' : 'y',
    width = vertical ? 'w' : 'h'
  const room = Math.max(0, (view[size] - box[size]) / 2 - 4)
  const points = [box[axis], view[axis] - room, view[axis] + room]
  const spans = []
  for (const r of occupied) {
    if (Math.abs(r[cross] - box[cross]) >= (r[width] + box[width]) / 2 + 5) continue
    const margin = (r[size] + box[size]) / 2 + 5
    points.push(r[axis] - margin, r[axis] + margin)
    spans.push({ center: r[axis], margin })
  }
  let distance = 0,
    loss = Infinity
  for (const p of points) {
    if (Math.abs(p - view[axis]) > room) continue
    const delta = p - box[axis]
    const cost = spans.reduce((n, s) => n + Math.max(0, s.margin - Math.abs(s.center - p)), 0)
    if (cost < loss || (cost === loss && Math.abs(delta) < Math.abs(distance))) {
      loss = cost
      distance = delta
    }
  }
  return distance
}

function bounds(el: Element): Box {
  const { left, top, width: w, height: h } = el.getBoundingClientRect()
  return { x: left + w / 2, y: top + h / 2, w, h }
}

export function arrangeHints(
  canvas: HTMLElement,
  camera: Camera,
  cards: Row[],
  labels: (Box & { line: Line })[],
) {
  const hints = [...canvas.querySelectorAll<HTMLElement>('.offscreen')]
  if (!hints.length) return
  // Batch viewport measurements before writing the final translations.
  for (const hint of hints) hint.style.translate = ''
  const view = bounds(canvas)
  const occupied = [...canvas.querySelectorAll('.region button,.tools,#slice,#trail')]
    .map(bounds)
    .filter((b) => b.w && b.h)
  const boxes = hints.map(bounds)
  // Project known geometry instead of measuring every card and SVG rect on
  // every wheel and pan event. Keep the CSS zoom thresholds in sync.
  const { k } = camera
  const ox = view.x - view.w / 2 + camera.x,
    oy = view.y - view.h / 2 + camera.y
  function add(cx: number, cy: number, width: number, height: number) {
    const x = ox + k * cx,
      y = oy + k * cy,
      w = k * width,
      h = k * height
    if (2 * Math.abs(x - view.x) <= view.w + w + 10 && 2 * Math.abs(y - view.y) <= view.h + h + 10)
      occupied.push({ x, y, w, h })
  }
  for (const {
    center: [x, y],
    size: [w, h],
  } of cards)
    add(x, y, w, h)
  for (const { x, y, w, h, line } of labels) {
    if (k < 0.58 && !line.ambiguous) continue
    const scale = k < 0.58 ? 2 : k >= 1.07 && line.members ? 0.86 : 1
    add(x, y, w * scale, h * scale)
  }
  hints.forEach((hint, i) => {
    const vertical = hint.matches('.left,.right')
    const box = boxes[i]
    const d = slide(box, vertical, view, occupied)
    hint.style.translate = vertical ? `0 ${d}px` : `${d}px 0`
    box[vertical ? 'y' : 'x'] += d
    occupied.push(box)
  })
}
