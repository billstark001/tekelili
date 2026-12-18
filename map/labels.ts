// Place labels in map coordinates. Only the edge hints follow the camera.
type Point = { x: number; y: number }
type Box = Point & { w: number; h: number }
type Label = { box: Box; paths: Point[][] }

function overlaps(a: Box, b: Box) {
  return 2 * Math.abs(a.x - b.x) < a.w + b.w + 6 && 2 * Math.abs(a.y - b.y) < a.h + b.h + 6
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
export function labelPositions(labels: Label[], cards: Box[], trunks: Point[][] = [], previous: Box[] = []) {
  const result: Box[] = []
  const order = labels.flatMap(({ box, paths }, i) => {
    // The same routes and cards let us pin unchanged labels while a translated
    // predicate or a different count is fitted into the remaining space.
    const old = previous[i]
    if (old && old.w === box.w && old.h === box.h) {
      result[i] = old
      return []
    }
    const choices = [box]
    for (const path of paths) {
      for (const n of [8, 6, 10, 4, 12, 3, 13, 7, 9, 5, 11, 2, 14]) {
        const { x, y } = path[Math.round((n * (path.length - 1)) / 16)]
        choices.push({ ...box, x, y })
      }
    }
    const free = choices.filter((p) => !cards.some((card) => overlaps(p, card)))
    return [{ i, choices: free.length ? free : choices, room: free.length }]
  })
  for (const { i, choices } of order.sort((a, b) => a.room - b.room)) {
    const clear = choices.filter((p) => !result.some((r) => overlaps(p, r)))
    const unobstructed = (p: Box) =>
      !trunks.some((path) => crosses(p, path)) &&
      !labels.some((other, j) => j !== i && other.paths.some((path) => crosses(p, path)))
    result[i] =
      clear.find(unobstructed) ??
      // Even if a corner crosses a route, keep the label center clickable
      // outside the other route's 20 px transparent hit stroke.
      clear.find(({ x, y }) => unobstructed({ x, y, w: 16, h: 16 })) ??
      clear[0] ??
      choices[0]
  }
  return result
}

// A redraw after searching or selecting often has identical paths. Reuse
// samples by path data, retaining only the last projection per canvas.
type Layout = { routes: object; samples: Map<string, Point[]>; positions: Box[] }
const layouts = new WeakMap<HTMLElement, Layout>()

export function arrangeLabels(canvas: HTMLElement, routes: object) {
  const previous = layouts.get(canvas)
  const next = new Map<string, Point[]>()
  function sample(path: SVGPathElement) {
    const d = path.getAttribute('d')?.trim()
    if (!d) return []
    // Do not connect the gap between two branches of a shared route.
    return d.split(/(?=M)/).map((key) => {
      let points = next.get(key) ?? previous?.samples.get(key)
      if (!points) {
        const part = key === d ? path : (path.cloneNode(false) as SVGPathElement)
        if (part !== path) part.setAttribute('d', key)
        const length = part.getTotalLength()
        const steps = length > 500 ? 48 : 16
        points = Array.from({ length: steps + 1 }, (_, i) => {
          const { x, y } = part.getPointAtLength((i * length) / steps)
          return { x, y }
        })
      }
      next.set(key, points)
      return points
    })
  }
  const trunks = [...canvas.querySelectorAll<SVGPathElement>('.edge.trunk .curve')].flatMap(sample)
  const cards = [...canvas.querySelectorAll<HTMLElement>('.node')].map(({ style }) => {
    const w = parseFloat(style.width),
      h = parseFloat(style.height)
    return { x: parseFloat(style.left) + w / 2, y: parseFloat(style.top) + h / 2, w, h }
  })
  const labels = [...canvas.querySelectorAll<SVGGElement>('.edge-label')]
  const positions = labelPositions(
    labels.map((label) => {
      const edge = label.closest('.edge')!
      const paths = [...edge.querySelectorAll<SVGPathElement>('.curve')].flatMap(sample)
      const { e: x, f: y } = label.transform.baseVal.getItem(0).matrix
      const rect = label.querySelector('rect')!
      // Reserve the enlarged ambiguity warning even while the ordinary
      // labels are hidden at far zoom. Search count space comes from edgeSvg.
      const scale = edge.classList.contains('ambiguous') ? 2 : 1
      return {
        paths,
        box: { x, y, w: rect.width.baseVal.value * scale, h: rect.height.baseVal.value * scale },
      }
    }),
    cards,
    trunks,
    previous?.routes === routes ? previous.positions : [],
  )
  layouts.set(canvas, { routes, samples: next, positions })
  labels.forEach((label, i) => {
    const { x, y } = positions[i]
    label.setAttribute('transform', `translate(${x},${y})`)
  })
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

export function arrangeHints(canvas: HTMLElement, k: number) {
  canvas.classList.toggle('compact', k >= 1.07)
  const hints = [...canvas.querySelectorAll<HTMLElement>('.offscreen')]
  if (!hints.length) return
  // Batch viewport measurements before writing the final translations.
  for (const hint of hints) hint.style.translate = ''
  const view = bounds(canvas)
  const occupied = [...canvas.querySelectorAll('.node,.region button,.edge-label rect,.tools,#slice,#trail')]
    .map(bounds)
    .filter((b) => b.w && b.h)
  const boxes = hints.map(bounds)
  hints.forEach((hint, i) => {
    const vertical = hint.matches('.left,.right')
    const box = boxes[i]
    const d = slide(box, vertical, view, occupied)
    hint.style.translate = vertical ? `0 ${d}px` : `${d}px 0`
    box[vertical ? 'y' : 'x'] += d
    occupied.push(box)
  })
}
