// Optional browser-only C4 experiment. Reposition labels, never paths or graph items.
type Rect = { x: number; y: number; w: number; h: number }

function overlaps(a: Rect, b: Rect) {
  return 2 * Math.abs(a.x - b.x) < a.w + b.w + 6 && 2 * Math.abs(a.y - b.y) < a.h + b.h + 6
}

const edges = document.getElementById('edges')!
const outside = document.getElementById('outside')!
const canvas = document.getElementById('canvas')!
const zoom = document.getElementById('scale')!

function reflow() {
  const cards = [...canvas.querySelectorAll<HTMLElement>('.node')].map(({ style: s }) => ({
    x: parseFloat(s.left) + parseFloat(s.width) / 2,
    y: parseFloat(s.top) + parseFloat(s.height) / 2,
    w: parseFloat(s.width),
    h: parseFloat(s.height),
  }))
  const placed: Rect[] = []
  const paths = [...edges.querySelectorAll<SVGPathElement>('.summary .curve')]
  const probes = paths.map((p) => {
    const step = p.getTotalLength() / 60
    return Array.from({ length: 61 }, (_, i) => p.getPointAtLength(i * step))
  })
  for (const [i, path] of paths.entries()) {
    const label = path.parentElement!.querySelector<SVGGElement>('.edge-label')!
    const rect = label.querySelector('rect')!
    const length = path.getTotalLength()
    // Keep space for a fractional search count even before typing. Test
    // positions in world coordinates, independent of cursor and viewport.
    const w = rect.width.baseVal.value + (label.textContent?.includes('/') ? 0 : 8)
    const candidates = [0.5, 0.37, 0.63, 0.27, 0.73, 0.18, 0.82].map((t) => {
      const { x, y } = path.getPointAtLength(t * length)
      return { x, y, w, h: 22 }
    })
    const free = candidates.filter(
      (r) => !cards.some((c) => overlaps(r, c)) && !placed.some((c) => overlaps(r, c)),
    )
    const chosen =
      free.find(
        (r) =>
          !probes.some(
            (points, j) =>
              j !== i &&
              points.some((p) => Math.abs(p.x - r.x) < r.w / 2 + 3 && Math.abs(p.y - r.y) < r.h / 2 + 3),
          ),
      ) ??
      free[0] ??
      candidates[0]
    placed.push(chosen)
    label.setAttribute('transform', 'translate(' + chosen.x + ',' + chosen.y + ')')
  }
}

// Hints follow the screen boundary. Keep them clear of the cards they explain.
function hints() {
  canvas.classList.toggle('compact', parseFloat(zoom.textContent!) >= 107)
  const box = canvas.getBoundingClientRect()
  const occupied = [
    ...canvas.querySelectorAll('.node,.edge-label rect,.tools,#slice:not([hidden]),#trail:not([hidden])'),
  ].map((el) => el.getBoundingClientRect())
  for (const hint of outside.querySelectorAll<HTMLElement>('.offscreen')) {
    hint.style.translate = ''
    const vertical = hint.matches('.left,.right')
    const b = hint.getBoundingClientRect()
    for (const d of [0, -44, 44, -88, 88, -132, 132, -176, 176, -220, 220]) {
      const x = b.x + (vertical ? 0 : d)
      const y = b.y + (vertical ? d : 0)
      if (x < box.left || x + b.width > box.right || y < box.top || y + b.height > box.bottom) continue
      if (
        occupied.some(
          (r) => x < r.right + 5 && y < r.bottom + 5 && x + b.width > r.left - 5 && y + b.height > r.top - 5,
        )
      )
        continue
      hint.style.translate = vertical ? '0 ' + d + 'px' : d + 'px 0'
      occupied.push(hint.getBoundingClientRect())
      break
    }
  }
}
if (location.hash !== '#original') {
  new MutationObserver(reflow).observe(edges, { childList: true })
  const resize = new MutationObserver(hints)
  resize.observe(outside, { childList: true })
  resize.observe(zoom, { childList: true })
  reflow()
  hints()
}
