import { results } from './search.js'
import { batch, computed, effect, signal } from '@preact/signals'
import { type Snapshot, Failure } from './api.js'
import { LayoutHistory, type PlacementEdits } from './layout-history.js'
import { sameGeneration } from './sync.js'
import {
  project,
  index,
  zoomAt,
  convert,
  cardSize,
  ratio,
  maxVisibleGap,
  freeSpace,
  pathBetween,
  type Camera,
  type Placement,
  type Items,
  type Row,
  type View,
  type Point,
} from './layout.js'
import { createRenderer } from './renderer.js'
import { notify } from './feedback.js'
import { language } from './preferences.js'
import {
  graph,
  scene,
  view,
  selected,
  placement,
  pathStart,
  query,
  currentRow,
  activePosition,
  position,
  layoutBase,
  edits,
  checkIndex,
  backAvailable,
  zoomPercent,
  libraryOpen,
  detailsOpen,
  narrow,
  uid,
  panel,
  noteFocus,
  type Panel,
} from './state.js'

let snapshot: Snapshot
let canvas: HTMLElement
let renderer: ReturnType<typeof createRenderer>
let camera: Camera = { x: 0, y: 0, k: 1 }
const past: { view: View; camera: Camera; selected: string; placement: string | null }[] = []
const el = (id: string) => canvas.querySelector<HTMLElement>('#' + id)!
const filtering = computed(() => !!query.value.trim())
const frame = () => ({
  graph: graph.value,
  scene: scene.value,
  view: view.value,
  selected: selected.value,
  placement: placement.value,
  queryHits: results.value.hits,
  filtering: filtering.value,
})
let items: Items
let layoutHistory = new LayoutHistory({})
export const layoutSteps = signal(layoutHistory.available)
let resume: () => void
// Full-map projections depend only on the index, level and choice of copy.
// Keep a small working set while zooming. Local expansions and traced paths
// depend on mutable navigation state, so always project them afresh.
const levels = new Map<number, ReturnType<typeof project>>()
let indexed: typeof graph.value
function projection(v = view.value, preferred = placement.value) {
  const g = graph.value
  if (g !== indexed) {
    indexed = g
    levels.clear()
  }
  if (!v.all) return project(g, v, preferred)
  const target = preferred && position(preferred)?.target
  if (target && g.positions.some((p) => p.target === target && p.id !== preferred))
    return project(g, v, preferred)
  const result = levels.get(v.level) ?? project(g, v)
  levels.delete(v.level)
  levels.set(v.level, result)
  if (levels.size > 3) levels.delete(levels.keys().next().value!)
  return result
}

// Only use spare cache space and idle time for the next finer level. Never
// force a timeout while the user is busy. Browsers without idle callbacks
// follow the same on-demand path as a direct jump.
let warmTimer: number | undefined
function warmNext() {
  clearTimeout(warmTimer)
  const v = view.value
  const level = v.level + 1
  if (
    !v.all ||
    !window.requestIdleCallback ||
    !graph.value.levels.includes(level) ||
    levels.has(level) ||
    levels.size >= 3 ||
    layoutBase.value ||
    graph.value.positions.length + graph.value.relations.length > 1024
  )
    return
  const source = scene.value
  const idle = (work: () => void, retries = 8): void => {
    window.requestIdleCallback((deadline) => {
      if (source !== scene.value || document.hidden || canvas.onpointermove || settleInk !== undefined) return
      if (deadline.timeRemaining() < 32) {
        if (retries) idle(work, retries - 1)
        return
      }
      work()
    })
  }
  warmTimer = window.setTimeout(
    () =>
      idle(() => {
        if (levels.size >= 3 || levels.has(level)) return
        const next = { ...v, level }
        const projected = projection(next, null)
        // Routing and label placement have indivisible passes. Avoid doing
        // speculative work on dense projections that can exceed an idle period.
        if (projected.lines.length + projected.shown.length > 768) return
        const finish = renderer.prepare(next, projected)
        if (finish) idle(finish)
      }),
    180,
  )
}

function render(refit = true, projected = projection(), details: Panel | null = null) {
  view.value = { ...view.value }
  scene.value = projected
  panel.value = details
  backAvailable.value = past.length > 0
  placement.value = activePosition.value?.id ?? null
  if (refit) fit()
  else transform()
  warmNext()
}

// These panels describe a fixed set of original edges. Crossing a scale
// boundary changes their strokes, not the user's choice of relations.
function edgeGroup() {
  const current = panel.value
  return current?.kind === 'summary' || current?.kind === 'trunk' ? current : null
}

function showDetails(data: Panel | null = null) {
  panel.value = data
  detailsOpen.value = true
  if (narrow()) libraryOpen.value = false
}

let settleInk: number | undefined
function updateInk() {
  if (renderer.showing(scene.value)) renderer.updateInk(camera.k)
  settleInk = undefined
}
function transform(wheeling = false) {
  const { x, y, k } = camera
  el('world').style.transform = `translate(${x}px,${y}px) scale(${k})`
  // Repainting the entire SVG at every wheel tick stalls compositing.
  // Scale existing ink during a gesture, correcting widths at rest and
  // immediately on semantic zoom (the world rebases by 4×).
  clearTimeout(settleInk)
  if (wheeling) settleInk = window.setTimeout(updateInk, 90)
  else updateInk()
  canvas.style.backgroundSize = (k < 0.65 ? 40 : 22) * k + 'px ' + (k < 0.65 ? 40 : 22) * k + 'px'
  canvas.style.backgroundPosition = `${x}px ${y}px`
  canvas.classList.toggle('far', k < 0.58)
  canvas.classList.toggle('compact', k >= 1.07)
  // A new projection paints its hints after routing, never on the old scene.
  if (renderer.showing(scene.value)) renderer.drawOutside(camera)
  zoomPercent.value = Math.round(k * 100)
}
function fit() {
  if (!scene.value?.shown.length) return transform()
  const rows = view.value.all ? [...scene.value.shown, ...scene.value.regions] : scene.value.shown
  const bounds = (dim: number) => {
    const lo = Math.min(...rows.map((p) => p.center[dim] - p.size[dim] / 2))
    const hi = Math.max(...rows.map((p) => p.center[dim] + p.size[dim] / 2))
    return { mid: (lo + hi) / 2, span: hi - lo }
  }
  const w = canvas.clientWidth,
    h = canvas.clientHeight
  const x = bounds(0),
    y = bounds(1)
  const k = Math.max(0.08, Math.min(1.12, (w - 66) / x.span, (h - 172) / y.span))
  camera = { x: w / 2 - k * x.mid, y: h / 2 - k * y.mid, k }
  transform()
}
function inViewport(row: Row, at: typeof camera, width = canvas.clientWidth, height = canvas.clientHeight) {
  const [x, y] = row.center,
    [w, h] = row.size
  return (
    Math.abs(at.x + x * at.k - width / 2) < (width + w * at.k) / 2 &&
    Math.abs(at.y + y * at.k - height / 2) < (height + h * at.k) / 2
  )
}
function zoom(k: number, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2, wheeling = false) {
  if (!snapshot || canvas.onpointermove) return
  const next = zoomAt(camera, view.value.level, k, [x, y], graph.value.levels)
  if (next.level !== view.value.level) {
    const candidate = { ...view.value, level: next.level }
    const projected = projection(candidate)
    // A blank or unrelated part of a sparse map shouldn't take over the viewport.
    const readable = projected.shown.some((row) => {
      if (!inViewport(row, next.camera)) return false
      if (next.level < view.value.level) return true
      return row.id && (items[row.id] as Placement).level === next.level
    })
    if (!readable) {
      camera = zoomAt(camera, view.value.level, k, [x, y], []).camera
      return transform(wheeling)
    }
    camera = next.camera
    view.value = candidate
    render(false, projected, edgeGroup())
    return
  }
  camera = next.camera
  transform(wheeling)
}

// Explicit navigation centers a chosen place. Wheel zoom above never snaps
// to the primary placement, nor does it replace the route or refit the map.
function navigate(n: number, pos?: Placement, spatial = false, locate?: string) {
  remember()
  if (locate && pos) {
    selected.value = pos.target
    placement.value = locate
  }
  if (spatial) view.value.all = true
  const x = canvas.clientWidth / 2,
    y = canvas.clientHeight / 2
  const pivot: Point = [(x - camera.x) / camera.k, (y - camera.y) / camera.k]
  const center = pos?.center ?? pivot
  const from = pos?.level ?? view.value.level
  let [cx, cy] = Math.abs(n - from) <= maxVisibleGap ? convert(center, from, n) : [0, 0]
  const k =
    pos && n > pos.level
      ? Math.max(
          0.5,
          Math.min(
            1.12,
            (canvas.clientWidth - 70) / (pos.size[0] * ratio),
            (canvas.clientHeight - 172) / (pos.size[1] * ratio),
          ),
        )
      : 1
  view.value.level = n
  const projected = projection()
  // Jumping over a level can land in the gap between two components.
  // Preserve the chosen area when possible, otherwise use its nearest card.
  const next = { x: x - cx * k, y: y - cy * k, k }
  if (projected.shown.length && !projected.shown.some((row) => inViewport(row, next))) {
    const distance = (r: Row) => Math.hypot(r.center[0] - cx, r.center[1] - cy)
    const closest = projected.shown.reduce((a, b) => (distance(a) < distance(b) ? a : b))
    ;[cx, cy] = closest.center
  }
  camera = { x: x - cx * k, y: y - cy * k, k }
  render(false, projected, spatial ? null : edgeGroup())
}
function remember() {
  past.push(
    structuredClone({ view: view.value, camera, selected: selected.value, placement: placement.value }),
  )
  if (past.length > 32) past.shift()
}
function focus(id: string) {
  selected.value = id
  const location =
    graph.value.positions.find((p) => p.id === placement.value && p.target === id) ?? graph.value.primary(id)
  placement.value = location?.id ?? null
  view.value = {
    root: id,
    level: location?.level ?? view.value?.level ?? 0,
    expanded: new Set([id]),
    all: false,
    path: null,
  }
}
function visit(id: string) {
  const item = items[id]
  if (!item) return
  if (item.type === 'annotation' || item.type === 'placement') {
    visit(item.target)
    if (item.type === 'annotation') showDetails()
    noteFocus.value = id
    return
  }
  if (innerWidth <= 1100) libraryOpen.value = false
  if (pathStart.value && item.type === 'abstraction') {
    const route = pathBetween(graph.value, pathStart.value, id)
    if (!route) return notify({ key: 'noPath' })
    remember()
    focus(pathStart.value)
    view.value.expanded.clear()
    view.value.path = route
    pathStart.value = ''
    selected.value = id
  } else {
    remember()
    focus(item.type === 'relation' ? item.from : id)
    selected.value = id
  }
  if (!narrow() || item.type === 'relation') showDetails()
  render()
}

// Keep a traced route when a new, shorter route appears elsewhere.
function reconcileView() {
  if (!graph.value.links.has(pathStart.value)) pathStart.value = ''
  if (!Object.hasOwn(items, selected.value)) selected.value = view.value.root
  if (placement.value && !Object.hasOwn(items, placement.value)) placement.value = null
  if (view.value.all && !graph.value.levels.includes(view.value.level))
    view.value.level = graph.value.levels[0] ?? 0
  const path = view.value.path
  if (
    path &&
    !path.edges.every((edge, i) =>
      graph.value.links
        .get(path.nodes[i])
        ?.some((link) => link.edge.id === edge && link.other === path.nodes[i + 1]),
    )
  ) {
    view.value.path = null
    view.value.expanded.add(view.value.root)
    notify({ key: 'pathChanged' })
  }
}

function display(data: Snapshot, after?: string) {
  const reset = !snapshot || !sameGeneration(data, snapshot)
  snapshot = data
  checkIndex.value = Map.groupBy(data.checks, (c) => c.id)
  layoutHistory = new LayoutHistory(snapshot.items)
  indexDraft()
  if (reset) {
    past.length = 0
    placement.value = null
    pathStart.value = ''
  } else {
    for (let i = past.length - 1; i >= 0; --i)
      if (!graph.value.links.has(past[i].view.root)) past.splice(i, 1)
  }
  if (after && graph.value.links.has(after)) focus(after)
  else if (reset || !graph.value.links.has(view.value.root)) {
    focus(graph.value.home)
    view.value.all = graph.value.levels.length > 1
    if (view.value.all) view.value.level = graph.value.levels[0]
  } else {
    reconcileView()
    render(false)
    return
  }
  render()
}
function place(center?: Point) {
  const current = currentRow.value
  const spot = center ?? current?.center ?? [0, 0]
  const existing = graph.value.positions.filter((p) => p.level === view.value.level)
  const primary = !graph.value.primary(selected.value)
  placement.value = uid('pos')
  const copy: Placement = {
    type: 'placement',
    target: selected.value,
    center: freeSpace(existing, spot),
    size: cardSize,
    level: view.value.level,
    primary,
  }
  draft([[placement.value, copy]])
}
function removePosition() {
  if (!placement.value) return
  const old = items[placement.value] as Placement
  const changes: PlacementEdits = [[placement.value, null]]
  const next = graph.value.positions.find((p) => p.target === selected.value && p.id !== placement.value)
  if (old.primary && next) changes.push([next.id, { ...position(next.id), primary: true }])
  placement.value = null
  if (view.value.all && !next) focus(selected.value)
  draft(changes)
}
function draft(changes: PlacementEdits, refit = true) {
  layoutHistory.edit(changes, refit)
  indexDraft()
  finishDraft(refit)
}
function layoutStep(direction: 'undo' | 'redo') {
  if (canvas.onpointermove) return
  const result = layoutHistory.step(direction)
  if (!result) return
  indexDraft()
  if (position(result.id)?.target === selected.value) {
    placement.value = result.id
    if (result.level !== undefined) view.value.level = result.level
  }
  finishDraft(result.refit)
}
function indexDraft() {
  layoutSteps.value = layoutHistory.available
  items = layoutHistory.items
  graph.value = index(items)
  edits.value = layoutHistory.operations
  // A clean canvas can follow a remote write. Displaying any new snapshot
  // resets both stacks so redo can never apply a patch to another revision.
  layoutBase.value = edits.value.length ? snapshot : undefined
}
function finishDraft(refit: boolean) {
  reconcileView()
  render(refit)
  resume()
}
function updatePosition(id: string, n: number, size: Point, primary: boolean) {
  const old = position(id)
  if (!Number.isInteger(n) || n < 0 || n > 4294967295) throw new Failure('invalidLevel')
  const center = convert(old.center, old.level, n)
  if (!center.every(Number.isFinite) || convert(center, n, old.level).some((v, i) => v !== old.center[i]))
    throw new Failure('overflow')
  const changes: PlacementEdits = [[id, { ...old, center, primary: old.primary || primary, level: n, size }]]
  const prior = graph.value.primary(old.target)
  if (primary && prior && prior.id !== id) changes.push([prior.id, { ...position(prior.id), primary: false }])
  view.value.level = n
  draft(changes)
}
function select(id: string, row?: string | null) {
  if (pathStart.value && items[id]?.type === 'abstraction') return visit(id)
  selected.value = id
  placement.value = row ?? null
  if (row && (scene.value.groups.get(id)?.length ?? 0) > 1) scene.value = projection(view.value, row)
  placement.value = activePosition.value?.id ?? null
  showDetails()
}
function step(id: string, inside: boolean) {
  const p = position(id)
  navigate(p.level + Number(inside), p, true)
}
function chooseLevel(n: number) {
  const here = scene.value.shown.find((p) => p.id === placement.value && inViewport(p, camera))
  const pos = here?.id ? position(here.id) : undefined
  navigate(n, pos && n === pos.level + 1 ? pos : undefined)
}
function back() {
  const prev = past.pop()
  if (!prev) return
  view.value = prev.view
  camera = prev.camera
  selected.value = prev.selected
  placement.value = prev.placement
  pathStart.value = ''
  reconcileView()
  render(false)
}
function canvasAction(event: MouseEvent) {
  const target = (event.target as Element).closest<HTMLElement>('#world [data-action],#outside [data-action]')
  if (!target || !snapshot) return
  const { action, id = '', side = '', index } = target.dataset
  const row = scene.value.shown[Number(target.closest<HTMLElement>('.node')?.dataset.row)]
  switch (action) {
    case 'select':
    case 'edge':
      return select(id, row?.id)
    case 'drill':
    case 'up':
      return step(id, action === 'drill')
    case 'expand': {
      remember()
      const expanded = view.value.expanded
      if (expanded.has(id)) expanded.delete(id)
      else expanded.add(id)
      selected.value = id
      placement.value = row?.id ?? null
      return render()
    }
    case 'trunk': {
      const edges = renderer.stroke(Number(index)).lines.flatMap((l) => l.members ?? [l.edge])
      return showDetails({ kind: 'trunk', edges })
    }
    case 'summary': {
      const { a, b, members } = renderer.stroke(Number(index)).lines[0]
      return showDetails({ kind: 'summary', edges: members!, ends: [a.target, b.target] })
    }
    case 'outside': {
      const hint = renderer.hints(side)
      if (!hint) return
      const groups = [...Map.groupBy(hint.entries, (e) => e.outside.id).values()].map((entries) => ({
        row: entries[0].outside,
        edges: entries.flatMap((e) => e.line.members ?? [e.line.edge]),
      }))
      return showDetails({ kind: 'outside', groups })
    }
  }
}

export const map = {
  display,
  visit,
  select,
  back,
  fit,
  chooseLevel,
  showDetails,
  updatePosition,
  removePosition,
  place: () => place(),
  layoutStep,
  undoDraft: () => display(snapshot),
  held: () => Boolean(canvas?.onpointermove || layoutBase.value),
  drill: (id: string) => step(id, true),
  locate(id: string) {
    const p = position(id)
    navigate(p.level, p, true, id)
    if (narrow()) detailsOpen.value = false
  },
  local() {
    // Changing mode is not a click on a path endpoint. A group may have
    // been opened over an unrelated selection, so use its own origin.
    const group = edgeGroup()
    const id = group?.ends?.[0] ?? group?.edges[0]?.from ?? selected.value
    pathStart.value = ''
    if (id) visit(id)
  },
  full() {
    remember()
    pathStart.value = ''
    view.value.all = true
    view.value.level = graph.value.levels[0] ?? 0
    render()
  },
  startPath() {
    pathStart.value = selected.value
    view.value = { ...view.value, path: null }
    if (narrow()) detailsOpen.value = false
  },
  clearPath() {
    pathStart.value = ''
    view.value.path = null
    view.value.expanded.add(view.value.root)
    render(!view.value.all)
  },
  scale: (factor?: number) => zoom(factor ? camera.k * factor : 1),
}
export function mountCanvas(element: HTMLElement, onIdle: () => void) {
  canvas = element
  resume = onIdle
  renderer = createRenderer(canvas, inViewport)
  canvas.addEventListener('click', (event) => batch(() => canvasAction(event)))
  effect(() => {
    language.value
    const state = frame()
    if (snapshot) renderer.draw(state, camera)
  })
  const metrics = () => {
    renderer.refreshFont()
    if (snapshot) renderer.draw(frame(), camera)
  }
  document.fonts.addEventListener('loadingdone', metrics)
  const controls = new ResizeObserver(() => {
    if (snapshot) renderer.drawOutside(camera)
  })
  for (const tool of canvas.querySelectorAll('.tools,#trail,#slice')) controls.observe(tool)
  canvas.addEventListener(
    'wheel',
    (e) => {
      if (!snapshot) return
      e.preventDefault()
      const rect = canvas.getBoundingClientRect()
      batch(() => zoom(camera.k * Math.exp(-e.deltaY * 0.002), e.clientX - rect.x, e.clientY - rect.y, true))
    },
    { passive: false },
  )
  canvas.addEventListener('pointerdown', (e) => {
    const hit = e.target as Element
    if (
      !snapshot ||
      e.button !== 0 ||
      !e.isPrimary ||
      canvas.onpointermove ||
      hit.closest('.tools,#trail,#empty,#slice')
    )
      return
    // A wheel event between down and up can replace the pressed SVG/HTML
    // element and suppress its native click. Hold the projection for every
    // canvas action until release, including controls that cannot be dragged.
    const control = hit.closest('#outside,.expand,.drill,.edge,.region button')
    if (!control) {
      if (innerWidth <= 1100) libraryOpen.value = false
      if (narrow()) detailsOpen.value = false
    }
    const node = hit.closest<HTMLElement>('.node')
    const row: Row | undefined = node ? scene.value.shown[Number(node.dataset.row)] : undefined
    const start = row?.center
    let center = start
    const initial = { ...camera }
    let moved = false
    canvas.onpointermove = (event) => {
      if (event.pointerId !== e.pointerId) return
      if (!(event.buttons & 1)) return finish(event)
      if (control) return
      const dx = event.clientX - e.clientX,
        dy = event.clientY - e.clientY
      if (!moved && Math.hypot(dx, dy) < 4) return
      if (!moved) {
        moved = true
        canvas.setPointerCapture(e.pointerId)
        canvas.classList.add('drag')
      }
      if (row && start) {
        center = [Math.round(start[0] + dx / camera.k), Math.round(start[1] + dy / camera.k)]
        renderer.drag(row, [center[0] - start[0], center[1] - start[1]])
      } else {
        camera.x = initial.x + dx
        camera.y = initial.y + dy
        transform()
      }
    }
    function finish(ev: PointerEvent | FocusEvent) {
      if (ev instanceof PointerEvent && ev.pointerId !== e.pointerId) return
      canvas.onpointermove = null
      window.removeEventListener('pointerup', finish)
      window.removeEventListener('pointercancel', finish)
      window.removeEventListener('blur', finish)
      canvas.removeEventListener('pointerleave', finish)
      canvas.removeEventListener('lostpointercapture', finish)
      canvas.classList.remove('drag')
      if (!moved || !row || !center) return resume()
      renderer.drag(row, [0, 0])
      if (ev.type !== 'pointerup') return resume()
      const dropped = center
      batch(() => {
        selected.value = row.target
        placement.value = row.id ?? uid('pos')
        const original = row.id ? (items[row.id] as Placement) : null
        const droppedPlacement: Placement = original
          ? { ...original, center: convert(dropped, view.value.level, original.level) }
          : {
              type: 'placement',
              target: selected.value,
              size: row.size,
              center: dropped,
              level: view.value.level,
              primary: !graph.value.primary(selected.value),
            }
        draft([[placement.value, droppedPlacement]], false)
      })
    }
    window.addEventListener('pointerup', finish)
    window.addEventListener('pointercancel', finish)
    window.addEventListener('blur', finish)
    canvas.addEventListener('pointerleave', finish)
    canvas.addEventListener('lostpointercapture', finish)
  })
  // Opening an inspector should not reset a semantic zoom.
  let viewport: Point = [canvas.clientWidth, canvas.clientHeight]
  new ResizeObserver(() => {
    const w = canvas.clientWidth,
      h = canvas.clientHeight
    if (snapshot) {
      camera.x += (w - viewport[0]) / 2
      camera.y += (h - viewport[1]) / 2
      transform()
    }
    viewport = [w, h]
  }).observe(canvas)
}
